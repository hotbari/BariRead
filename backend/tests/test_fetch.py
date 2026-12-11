"""웹 페이지 가져오기(SSRF 방어, robots.txt, 타임아웃·크기·형식 제한)를 실제 로컬 서버로 검증한다.

로컬 테스트 서버는 루프백(127.0.0.1)에 있으므로 기본 설정(allow_private_hosts=False)에서는
차단되어야 한다. 리다이렉트 우회 테스트는 "공인 사이트가 내부 주소로 리다이렉트하는" 상황을 만들기
위해 주소 정책을 127.0.0.1 하나만 허용하도록 바꾸고(public_test_server), 리다이렉트 대상은 실제
정책으로 검사되는지 본다.
"""

import socket
import time
from ipaddress import ip_address

import httpcore
import pytest

from app.extraction import fetch
from app.extraction.fetch import FetchError, SafeFetcher, check_host_name, is_public_address
from tests.local_site import (
    ARTICLE_HTML,
    LocalSite,
    drip,
    redirect_to,
    respond,
    stream_bytes,
)

TIMEOUT = 0.5
MAX_BYTES = 256 * 1024


def fetcher(*, allow_private_hosts: bool = False, timeout: float = TIMEOUT) -> SafeFetcher:
    return SafeFetcher(
        timeout=timeout, max_bytes=MAX_BYTES, allow_private_hosts=allow_private_hosts
    )


def fetch_error(url: str, **kwargs: object) -> FetchError:
    with pytest.raises(FetchError) as info:
        fetcher(**kwargs).fetch_html(url)  # type: ignore[arg-type]
    return info.value


# --- 주소 정책 ---


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "127.255.255.254",
        "10.0.0.1",
        "172.16.5.4",
        "192.168.0.1",
        "169.254.169.254",  # 클라우드 메타데이터
        "100.64.0.1",  # CGNAT
        "0.0.0.0",
        "224.0.0.1",
        "239.255.255.250",
        "240.0.0.1",
        "255.255.255.255",
        "192.0.2.1",  # 문서용
        "::1",
        "::",
        "fe80::1",
        "fc00::1",
        "fd12:3456::1",
        "fec0::1",
        "ff02::1",
        "ff0e::1",
        "::ffff:127.0.0.1",  # IPv4-mapped
        "::ffff:169.254.169.254",
        "::ffff:10.0.0.1",
        "::7f00:1",  # IPv4-compatible(폐기된 표기)
        "2002:7f00:1::",  # 6to4 안의 127.0.0.1
        "64:ff9b::a9fe:a9fe",  # NAT64 안의 169.254.169.254
        "2001:db8::1",
    ],
)
def test_internal_addresses_are_not_public(address: str) -> None:
    assert not is_public_address(ip_address(address))


@pytest.mark.parametrize(
    "address", ["8.8.8.8", "93.184.215.14", "2606:4700:4700::1111", "::ffff:8.8.8.8"]
)
def test_public_addresses(address: str) -> None:
    assert is_public_address(ip_address(address))


@pytest.mark.parametrize(
    "host",
    [
        "localhost",
        "LOCALHOST.",
        "api.localhost",
        "intranet",  # 점 없는 이름
        "2130706433",  # 127.0.0.1의 10진 표기
        "0x7f000001",  # 16진 표기
        "017700000001",  # 8진 표기
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "::1",
        "::ffff:127.0.0.1",
    ],
)
def test_host_name_check_blocks_internal_names(host: str) -> None:
    with pytest.raises(FetchError) as info:
        check_host_name(host)
    assert info.value.code == "URL_BLOCKED"


@pytest.mark.parametrize("host", ["example.com", "news.example.org.", "8.8.8.8"])
def test_host_name_check_allows_public_names(host: str) -> None:
    check_host_name(host)


# --- 기본 설정: 루프백 테스트 서버도 차단된다 ---


@pytest.mark.parametrize(
    "url_template",
    [
        "http://127.0.0.1:{port}/article",
        "http://localhost:{port}/article",
        "http://127.1:{port}/article",  # 점이 있는 축약 표기: DNS 해석 결과로 차단
        "http://2130706433:{port}/article",
        "http://0x7f000001:{port}/article",
        "http://[::1]:{port}/article",
        "http://[::ffff:127.0.0.1]:{port}/article",
        "http://0177.0.0.1:{port}/article",  # 8진 점 표기: 주소 형식 오류로 거부
    ],
)
def test_default_blocks_loopback_without_any_request(site: LocalSite, url_template: str) -> None:
    site.routes["/article"] = respond()
    site.routes["/robots.txt"] = respond("", content_type="text/plain")
    error = fetch_error(url_template.format(port=site.port))
    assert error.code in {"URL_BLOCKED", "FETCH_FAILED"}
    if "0177" not in url_template:
        assert error.code == "URL_BLOCKED"
    # robots.txt를 포함해 어떤 요청도 서버에 닿지 않았다.
    assert site.requests == []


def test_name_resolving_to_private_address_is_blocked(
    site: LocalSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    site.routes["/article"] = respond()
    monkeypatch.setattr(fetch, "resolve_host", lambda host, port: ["127.0.0.1"])
    error = fetch_error(f"http://news.example:{site.port}/article")
    assert error.code == "URL_BLOCKED"
    assert site.requests == []


def test_name_with_any_private_address_is_blocked(
    site: LocalSite, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 공인 주소와 내부 주소를 함께 돌려주는 DNS로 우회하지 못한다.
    monkeypatch.setattr(fetch, "resolve_host", lambda host, port: ["93.184.215.14", "127.0.0.1"])
    connected: list[str] = []
    monkeypatch.setattr(
        httpcore.SyncBackend, "connect_tcp", lambda self, host, *a, **k: connected.append(host)
    )
    error = fetch_error(f"http://news.example:{site.port}/article")
    assert error.code == "URL_BLOCKED"
    assert connected == []


def test_dns_failure_is_fetch_failed() -> None:
    # conftest의 no_external_dns가 외부 이름 해석을 실패시킨다.
    assert fetch_error("https://no-such-host.example/article").code == "FETCH_FAILED"


# --- 검사한 IP로 연결한다(DNS 리바인딩 방어) ---


def test_connects_to_the_checked_ip_without_resolving_again(
    site: LocalSite, monkeypatch: pytest.MonkeyPatch, public_test_server: None
) -> None:
    site.routes["/article"] = respond()
    # 첫 해석은 127.0.0.1(허용), 그 뒤 해석은 내부 주소로 바뀌는 DNS(리바인딩).
    answers = iter([["127.0.0.1"]] + [["10.0.0.1"]] * 10)
    resolved: list[str] = []

    def rebinding_dns(host: str, port: int) -> list[str]:
        resolved.append(host)
        return next(answers)

    monkeypatch.setattr(fetch, "resolve_host", rebinding_dns)
    connected: list[str] = []
    real_connect = httpcore.SyncBackend.connect_tcp

    def record_connect(self, host: str, *args, **kwargs):  # type: ignore[no-untyped-def]
        connected.append(host)
        return real_connect(self, host, *args, **kwargs)

    monkeypatch.setattr(httpcore.SyncBackend, "connect_tcp", record_connect)
    # robots.txt 요청이 첫 해석(127.0.0.1)을 쓰고, 본문 요청은 새 연결이라 다시 해석·검사한다.
    error = fetch_error(f"http://news.example:{site.port}/article")
    assert error.code == "URL_BLOCKED"
    # 실제 소켓 연결은 검사를 통과한 IP 리터럴로만 했다(호스트 이름을 다시 해석하지 않는다).
    assert connected == ["127.0.0.1"]
    assert resolved == ["news.example", "news.example"]
    assert site.paths() == ["/robots.txt"]
    # Host 헤더는 원래 호스트 이름이다.
    assert site.requests[0].headers["Host"] == f"news.example:{site.port}"


# --- 리다이렉트: 홉마다 검사 ---


@pytest.mark.parametrize(
    "location",
    [
        "http://localhost:{port}/article",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/",
        "http://192.168.1.1:{port}/",
        "http://[::1]:{port}/article",
        "http://[::ffff:169.254.169.254]/",
        "http://2130706433:{port}/article",
        "http://intranet/",
        "file:///etc/passwd",
        "ftp://example.com/file",
    ],
)
def test_redirect_to_internal_address_is_blocked(
    site: LocalSite, public_test_server: None, location: str
) -> None:
    site.routes["/start"] = redirect_to(location.format(port=site.port))
    site.routes["/article"] = respond()
    error = fetch_error(site.url("/start"))
    assert error.code == "URL_BLOCKED"
    assert site.paths() == ["/robots.txt", "/start"]


def test_redirect_to_name_resolving_to_private_is_blocked(
    site: LocalSite, monkeypatch: pytest.MonkeyPatch, public_test_server: None
) -> None:
    real_resolve = fetch.resolve_host

    def dns(host: str, port: int) -> list[str]:
        return ["169.254.169.254"] if host == "metadata.example" else real_resolve(host, port)

    monkeypatch.setattr(fetch, "resolve_host", dns)
    site.routes["/start"] = redirect_to("http://metadata.example/latest/meta-data/", status=307)
    assert fetch_error(site.url("/start")).code == "URL_BLOCKED"
    assert site.paths() == ["/robots.txt", "/start"]


def test_redirects_are_followed_up_to_the_limit(site: LocalSite) -> None:
    for hop in range(fetch.MAX_REDIRECTS):
        site.routes[f"/r{hop}"] = redirect_to(f"/r{hop + 1}", status=301)
    site.routes[f"/r{fetch.MAX_REDIRECTS}"] = respond()
    page = fetcher(allow_private_hosts=True).fetch_html(site.url("/r0"))
    assert page.url == site.url(f"/r{fetch.MAX_REDIRECTS}")

    site.routes["/loop"] = redirect_to("/loop")
    assert fetch_error(site.url("/loop"), allow_private_hosts=True).code == "TOO_MANY_REDIRECTS"


# --- robots.txt ---


def test_robots_disallow_for_this_user_agent(site: LocalSite) -> None:
    site.routes["/robots.txt"] = respond(
        "User-agent: BariRead\nDisallow: /private/\n", content_type="text/plain"
    )
    site.routes["/private/article"] = respond()
    site.routes["/article"] = respond()

    error = fetch_error(site.url("/private/article"), allow_private_hosts=True)
    assert error.code == "ROBOTS_DISALLOWED"
    assert site.paths() == ["/robots.txt"]

    page = fetcher(allow_private_hosts=True).fetch_html(site.url("/article"))
    assert page.body == ARTICLE_HTML.encode()


def test_robots_disallow_all(site: LocalSite) -> None:
    site.routes["/robots.txt"] = respond("User-agent: *\nDisallow: /\n", content_type="text/plain")
    site.routes["/article"] = respond()
    assert fetch_error(site.url("/article"), allow_private_hosts=True).code == "ROBOTS_DISALLOWED"
    assert "/article" not in site.paths()


def test_robots_rules_for_other_agents_do_not_apply(site: LocalSite) -> None:
    site.routes["/robots.txt"] = respond(
        "User-agent: OtherBot\nDisallow: /\n\nUser-agent: *\nAllow: /\n", content_type="text/plain"
    )
    site.routes["/article"] = respond()
    fetcher(allow_private_hosts=True).fetch_html(site.url("/article"))
    assert site.paths() == ["/robots.txt", "/article"]
    assert site.requests[1].headers["User-Agent"] == fetch.USER_AGENT


def test_missing_robots_allows_everything(site: LocalSite) -> None:
    site.routes["/article"] = respond()  # /robots.txt는 404
    fetcher(allow_private_hosts=True).fetch_html(site.url("/article"))
    assert site.paths() == ["/robots.txt", "/article"]


def test_unavailable_robots_disallows(site: LocalSite) -> None:
    site.routes["/robots.txt"] = respond("oops", status=503, content_type="text/plain")
    site.routes["/article"] = respond()
    assert fetch_error(site.url("/article"), allow_private_hosts=True).code == "ROBOTS_DISALLOWED"
    assert "/article" not in site.paths()


def test_robots_checked_for_redirect_target(site: LocalSite) -> None:
    # 같은 출처면 robots.txt는 한 번만 읽고, 리다이렉트 대상 경로에도 규칙을 적용한다.
    site.routes["/robots.txt"] = respond(
        "User-agent: *\nDisallow: /private/\n", content_type="text/plain"
    )
    site.routes["/start"] = redirect_to("/private/article")
    site.routes["/private/article"] = respond()
    assert fetch_error(site.url("/start"), allow_private_hosts=True).code == "ROBOTS_DISALLOWED"
    assert site.paths() == ["/robots.txt", "/start"]


# --- 응답 상태·형식·크기·시간 ---


@pytest.mark.parametrize("status", [401, 403, 404, 410, 500, 503])
def test_error_status_is_fetch_http_error(site: LocalSite, status: int) -> None:
    site.routes["/article"] = respond("no", status=status)
    error = fetch_error(site.url("/article"), allow_private_hosts=True)
    assert error.code == "FETCH_HTTP_ERROR"
    assert error.status == status
    assert f"HTTP {status}" in error.message


@pytest.mark.parametrize(
    ("content_type", "headers"),
    [
        ("application/pdf", {}),
        ("application/json", {}),
        ("image/png", {}),
        (None, {}),
        ("text/html", {"Content-Encoding": "gzip"}),
    ],
)
def test_only_uncompressed_html_is_accepted(
    site: LocalSite, content_type: str | None, headers: dict[str, str]
) -> None:
    site.routes["/article"] = respond(b"%PDF-1.7", content_type=content_type, headers=headers)
    error = fetch_error(site.url("/article"), allow_private_hosts=True)
    assert error.code == "UNSUPPORTED_CONTENT_TYPE"


def test_xhtml_is_accepted(site: LocalSite) -> None:
    site.routes["/article"] = respond(content_type="application/xhtml+xml")
    fetcher(allow_private_hosts=True).fetch_html(site.url("/article"))


@pytest.mark.parametrize("declare_length", [True, False])
def test_response_larger_than_limit_is_stopped(site: LocalSite, declare_length: bool) -> None:
    site.routes["/big"] = stream_bytes(MAX_BYTES * 20, declare_length=declare_length)
    error = fetch_error(site.url("/big"), allow_private_hosts=True)
    assert error.code == "RESPONSE_TOO_LARGE"


def test_response_at_limit_is_accepted(site: LocalSite) -> None:
    site.routes["/exact"] = stream_bytes(MAX_BYTES, declare_length=False)
    page = fetcher(allow_private_hosts=True).fetch_html(site.url("/exact"))
    assert len(page.body) == MAX_BYTES


def test_slow_headers_time_out(site: LocalSite) -> None:
    site.routes["/slow"] = lambda request: (site.stop.wait(3), respond()(request))
    started = time.monotonic()
    error = fetch_error(site.url("/slow"), allow_private_hosts=True)
    assert error.code == "FETCH_TIMEOUT"
    assert time.monotonic() - started < 2


def test_dripping_body_hits_total_deadline(site: LocalSite) -> None:
    # 바이트가 읽기 타임아웃보다 자주 오더라도 응답 하나의 전체 시간 상한에 걸린다.
    site.routes["/drip"] = drip(site.stop, interval=TIMEOUT / 5)
    started = time.monotonic()
    error = fetch_error(site.url("/drip"), allow_private_hosts=True)
    assert error.code == "FETCH_TIMEOUT"
    assert time.monotonic() - started < 3 * TIMEOUT


def test_connection_refused_is_fetch_failed() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    # Windows는 닫힌 포트에도 SYN을 몇 번 다시 보내므로(약 2초) 타임아웃을 넉넉히 둔다.
    error = fetch_error(f"http://127.0.0.1:{port}/", allow_private_hosts=True, timeout=10)
    assert error.code == "FETCH_FAILED"


def test_allow_private_hosts_fetches_local_article(site: LocalSite) -> None:
    site.routes["/article"] = respond()
    page = fetcher(allow_private_hosts=True).fetch_html(site.url("/article"))
    assert page.url == site.url("/article")
    assert page.charset == "utf-8"
    assert page.body == ARTICLE_HTML.encode()
