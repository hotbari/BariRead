"""웹 페이지를 서버에서 안전하게 가져온다(SSRF 방어, robots.txt 준수).

- http·https만 가져온다. 주소에 계정 정보(user:password@)가 있으면 거부한다.
- 호스트 이름 단계: `localhost`·`*.localhost`와 점이 없는 이름(사내 이름, 10진·16진 IP 표기 등)을
  거부하고, IP 리터럴은 바로 주소 검사를 한다.
- 연결 단계: 호스트를 DNS로 해석한 모든 IP가 공인 주소일 때만 연결하며, 검사한 그 IP로 직접 연결한다
  (검사 뒤 다시 해석하지 않으므로 DNS 리바인딩으로 바꿔치기할 수 없다). TLS 인증서 검증과 SNI는 원래
  호스트 이름으로 한다. 리다이렉트는 직접 따라가며 홉마다 새 연결이 같은 검사를 거친다.
- 연결·읽기 타임아웃, 응답 하나의 전체 시간 상한, 응답 크기 상한(스트리밍하며 넘으면 중단),
  허용 Content-Type, 압축하지 않은 응답만 처리한다.
- 가져오기 전에 그 출처(스킴·호스트·포트)의 robots.txt를 확인한다(RFC 9309). 4xx면 제한이
  없는 것으로, 5xx 등으로 확인할 수 없으면 모두 금지된 것으로 본다. 연결 자체가 안 되면
  (차단·DNS 실패·타임아웃) 그 사유로 실패한다.

allow_private_hosts=True(FETCH_ALLOW_PRIVATE_HOSTS)는 로컬 테스트 서버용이며 호스트 이름·IP
검사를 끈다.
"""

import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address, IPv6Network, ip_address
from typing import Any
from urllib.robotparser import RobotFileParser

import httpcore
import httpx

from app.extraction import ExtractionError, FailureCode

# robots.txt에서 이 서비스를 가리키는 이름. `User-agent: BariRead`로 막을 수 있다.
ROBOTS_USER_AGENT = "BariRead"
USER_AGENT = f"{ROBOTS_USER_AGENT}/0.1"
HTML_CONTENT_TYPES = frozenset({"text/html", "application/xhtml+xml"})
MAX_REDIRECTS = 5
REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
# RFC 9309: robots.txt는 적어도 500KiB까지 읽고 나머지는 무시해도 된다.
ROBOTS_MAX_BYTES = 512 * 1024
# IPv4를 IPv6 안에 담는 NAT64 잘 알려진 접두사(RFC 6052)
NAT64_PREFIX = IPv6Network("64:ff9b::/96")


class FetchError(ExtractionError):
    """가져오기 실패. 200이 아닌 응답이면 status에 HTTP 상태 코드가 있다."""

    def __init__(self, code: FailureCode, message: str, *, status: int | None = None) -> None:
        super().__init__(code, message)
        self.status = status


@dataclass
class FetchedPage:
    url: str  # 리다이렉트를 따라간 뒤의 최종 URL
    body: bytes
    charset: str | None  # Content-Type의 charset 매개변수


def resolve_host(host: str, port: int) -> list[str]:
    """호스트를 DNS로 해석한 IP 주소 목록(중복 제거, 해석 순서 유지)."""
    infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def is_public_address(ip: IPv4Address | IPv6Address) -> bool:
    """공인(globally reachable) 유니캐스트 주소인가.

    루프백, 사설(RFC 1918), 링크로컬(169.254/16, 클라우드 메타데이터 포함, fe80::/10),
    유니크로컬(fc00::/7), 사이트로컬(fec0::/10), CGNAT(100.64/10), 멀티캐스트,
    미지정(0.0.0.0, ::), 예약·문서용 대역은 모두 False다.
    IPv6 안에 IPv4를 담는 표기(IPv4-mapped ::ffff:a.b.c.d, 6to4, NAT64)는 안쪽 IPv4로 판단한다.
    """
    if isinstance(ip, IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public_address(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return is_public_address(ip.sixtofour)
        if ip in NAT64_PREFIX:
            return is_public_address(IPv4Address(int(ip) & 0xFFFFFFFF))
        if ip.is_site_local:
            return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def _blocked(detail: str) -> FetchError:
    return FetchError("URL_BLOCKED", f"내부망 주소는 가져올 수 없다({detail})")


def check_host_name(host: str) -> None:
    """연결 전에 호스트 이름만 보고 거를 수 있는 내부 주소를 거부한다."""
    name = host.lower().rstrip(".")
    try:
        ip = ip_address(name)
    except ValueError:
        pass
    else:
        if not is_public_address(ip):
            raise _blocked(name)
        return
    if name == "localhost" or name.endswith(".localhost"):
        raise _blocked(name)
    if "." not in name:
        # 사내 단일 이름과 2130706433(10진)·0x7f000001(16진) 같은 IP 표기
        raise _blocked(name)


class _GuardedBackend(httpcore.NetworkBackend):
    """TCP 연결 직전에 호스트를 해석하고, 검사를 통과한 IP로만 연결한다."""

    def __init__(self, allow_private_hosts: bool) -> None:
        self._backend = httpcore.SyncBackend()
        self._allow_private_hosts = allow_private_hosts

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        try:
            addresses = resolve_host(host.strip("[]"), port)
        except OSError as exc:
            raise FetchError("FETCH_FAILED", f"호스트를 찾을 수 없다({host})") from exc
        if not addresses:
            raise FetchError("FETCH_FAILED", f"호스트를 찾을 수 없다({host})")
        if not self._allow_private_hosts:
            # 해석된 주소 중 하나라도 내부 주소면 거부한다(공인 주소와 섞어 우회하지 못하게).
            for address in addresses:
                if not is_public_address(ip_address(address.split("%", 1)[0])):
                    raise _blocked(f"{host} → {address}")
        error: httpcore.ConnectError | httpcore.ConnectTimeout | None = None
        for address in addresses:
            try:
                return self._backend.connect_tcp(
                    address,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                error = exc
        assert error is not None
        raise error

    def connect_unix_socket(self, *args: Any, **kwargs: Any) -> httpcore.NetworkStream:
        raise FetchError("URL_BLOCKED", "유닉스 소켓으로는 연결하지 않는다")

    def sleep(self, seconds: float) -> None:
        self._backend.sleep(seconds)


def _header(response: httpcore.Response, name: bytes) -> str | None:
    for key, value in response.headers:
        if key.lower() == name:
            return value.decode("latin-1").strip()
    return None


class SafeFetcher:
    def __init__(
        self, *, timeout: float, max_bytes: int, allow_private_hosts: bool = False
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.allow_private_hosts = allow_private_hosts

    def fetch_html(self, url: str) -> FetchedPage:
        """robots.txt를 확인하고 HTML 페이지를 가져온다. 실패하면 FetchError."""
        robots: dict[tuple[str, str, int | None], RobotFileParser | None] = {}
        with httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(),
            network_backend=_GuardedBackend(self.allow_private_hosts),
            retries=0,
        ) as pool:
            return self._get(
                pool, url, max_bytes=self.max_bytes, content_types=HTML_CONTENT_TYPES, robots=robots
            )

    def _check_url(self, raw: str) -> httpx.URL:
        try:
            url = httpx.URL(raw)
        except httpx.InvalidURL as exc:
            raise FetchError("FETCH_FAILED", "주소 형식이 잘못되었다") from exc
        if url.scheme not in ("http", "https"):
            raise FetchError("URL_BLOCKED", "http·https 주소만 가져올 수 있다")
        if not url.host:
            raise FetchError("FETCH_FAILED", "주소에 호스트가 없다")
        if url.userinfo:
            raise FetchError("URL_BLOCKED", "계정 정보가 들어 있는 주소는 가져오지 않는다")
        if not self.allow_private_hosts:
            check_host_name(url.host)
        return url

    def _get(
        self,
        pool: httpcore.ConnectionPool,
        raw_url: str,
        *,
        max_bytes: int,
        content_types: frozenset[str] | None,
        robots: dict | None,
        truncate: bool = False,
    ) -> FetchedPage:
        """GET을 보내고 리다이렉트를 MAX_REDIRECTS번까지 따라간다.

        홉마다 주소와(robots가 있으면) robots.txt를 검사한다.
        """
        current = raw_url
        for _ in range(MAX_REDIRECTS + 1):
            url = self._check_url(current)
            if robots is not None:
                self._check_robots(pool, url, robots)
            deadline = time.monotonic() + self.timeout
            with self._open(pool, url) as response:
                if response.status in REDIRECT_STATUSES:
                    location = _header(response, b"location")
                    if not location:
                        raise FetchError(
                            "FETCH_HTTP_ERROR",
                            f"리다이렉트 응답에 이동할 주소가 없다(HTTP {response.status})",
                            status=response.status,
                        )
                    try:
                        current = str(url.join(location))
                    except httpx.InvalidURL as exc:
                        raise FetchError(
                            "FETCH_FAILED", "리다이렉트 주소 형식이 잘못되었다"
                        ) from exc
                    continue
                if response.status != 200:
                    raise FetchError(
                        "FETCH_HTTP_ERROR",
                        f"웹 페이지를 가져오지 못했다(HTTP {response.status})",
                        status=response.status,
                    )
                charset = self._check_headers(response, content_types, max_bytes, truncate)
                body = self._read_body(response, max_bytes, deadline, truncate)
                return FetchedPage(url=str(url), body=body, charset=charset)
        raise FetchError("TOO_MANY_REDIRECTS", f"리다이렉트가 {MAX_REDIRECTS}번을 넘었다")

    @contextmanager
    def _open(self, pool: httpcore.ConnectionPool, url: httpx.URL) -> Iterator[httpcore.Response]:
        headers = [
            (b"Host", url.netloc),
            (b"User-Agent", USER_AGENT.encode()),
            (b"Accept", b"text/html,application/xhtml+xml;q=0.9,*/*;q=0.1"),
            (b"Accept-Encoding", b"identity"),
        ]
        target = httpcore.URL(
            scheme=url.raw_scheme, host=url.raw_host, port=url.port, target=url.raw_path
        )
        timeouts = {name: self.timeout for name in ("connect", "read", "write", "pool")}
        try:
            with pool.stream(
                "GET", target, headers=headers, extensions={"timeout": timeouts}
            ) as response:
                yield response
        except httpcore.TimeoutException as exc:
            raise FetchError("FETCH_TIMEOUT", "웹 페이지 응답 시간이 초과되었다") from exc
        except (httpcore.NetworkError, httpcore.ProtocolError) as exc:
            raise FetchError("FETCH_FAILED", "웹 페이지에 연결하지 못했다") from exc

    @staticmethod
    def _check_headers(
        response: httpcore.Response,
        content_types: frozenset[str] | None,
        max_bytes: int,
        truncate: bool,
    ) -> str | None:
        content_type = _header(response, b"content-type") or ""
        media_type, _, params = content_type.partition(";")
        if content_types is not None and media_type.strip().lower() not in content_types:
            raise FetchError(
                "UNSUPPORTED_CONTENT_TYPE",
                f"HTML 페이지가 아니다({media_type.strip() or 'Content-Type 없음'})",
            )
        encoding = (_header(response, b"content-encoding") or "identity").lower()
        if encoding != "identity":
            raise FetchError(
                "UNSUPPORTED_CONTENT_TYPE", f"압축된 응답은 처리하지 않는다({encoding})"
            )
        length = _header(response, b"content-length")
        if not truncate and length is not None and length.isdigit() and int(length) > max_bytes:
            raise FetchError("RESPONSE_TOO_LARGE", f"웹 페이지가 너무 크다(최대 {max_bytes}바이트)")
        for param in params.split(";"):
            key, _, value = param.partition("=")
            if key.strip().lower() == "charset" and value.strip():
                return value.strip().strip('"')
        return None

    @staticmethod
    def _read_body(
        response: httpcore.Response, max_bytes: int, deadline: float, truncate: bool
    ) -> bytes:
        body = bytearray()
        for chunk in response.iter_stream():
            body += chunk
            if len(body) > max_bytes:
                if truncate:
                    return bytes(body[:max_bytes])
                raise FetchError(
                    "RESPONSE_TOO_LARGE", f"웹 페이지가 너무 크다(최대 {max_bytes}바이트)"
                )
            if time.monotonic() > deadline:
                raise FetchError("FETCH_TIMEOUT", "웹 페이지 응답 시간이 초과되었다")
        return bytes(body)

    def _check_robots(
        self,
        pool: httpcore.ConnectionPool,
        url: httpx.URL,
        cache: dict[tuple[str, str, int | None], RobotFileParser | None],
    ) -> None:
        origin = (url.scheme, url.host, url.port)
        if origin not in cache:
            robots_url = url.copy_with(raw_path=b"/robots.txt", fragment=None)
            try:
                page = self._get(
                    pool,
                    str(robots_url),
                    max_bytes=ROBOTS_MAX_BYTES,
                    content_types=None,
                    robots=None,
                    truncate=True,
                )
            except FetchError as exc:
                if exc.status is not None and 400 <= exc.status < 500:
                    cache[origin] = None  # robots.txt가 없다: 제한 없음
                elif exc.code in ("URL_BLOCKED", "FETCH_FAILED", "FETCH_TIMEOUT"):
                    # 사이트에 닿지 못했다. 본문도 가져올 수 없으므로 그 사유를 그대로 남긴다.
                    raise
                else:
                    raise FetchError(
                        "ROBOTS_DISALLOWED",
                        "사이트의 robots.txt를 확인할 수 없어 가져오지 않았다",
                    ) from exc
            else:
                parser = RobotFileParser()
                parser.parse(page.body.decode("utf-8", errors="replace").splitlines())
                cache[origin] = parser
        parser = cache[origin]
        if parser is not None and not parser.can_fetch(ROBOTS_USER_AGENT, str(url)):
            raise FetchError(
                "ROBOTS_DISALLOWED", "사이트의 robots.txt가 이 서비스의 수집을 허용하지 않는다"
            )
