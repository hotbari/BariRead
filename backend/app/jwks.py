"""Supabase 비대칭 서명 키(JWKS) 조회와 메모리 캐시.

키 목록은 성공한 조회 뒤 CACHE_TTL_SECONDS 동안 쓴다. 캐시에 신선한(TTL 안의) 키가 있으면 락 없이
바로 돌려주므로 다른 요청의 재조회를 기다리지 않는다. 모르는 kid가 오거나 TTL이 지나면 다시
조회하되, 직전 조회 시도(성공·실패 모두)에서 REFRESH_MIN_INTERVAL_SECONDS가 지나지 않았으면
조회하지 않는다. 위조 토큰(임의의 kid)이 몰려도 JWKS 조회는 이 간격에 한 번을 넘지 않는다.
조회 한 번(연결부터 본문 끝까지)은 FETCH_TIMEOUT_SECONDS 안에 끝나야 한다. 조회가 실패하면 TTL
안의 키는 그대로 쓰고, TTL이 지난 키는 쓰지 않는다(fail closed).
"""

import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpcore
import httpx
from jwt import PyJWK
from jwt.exceptions import PyJWTError

from app.extraction.fetch import _DeadlineStream

logger = logging.getLogger(__name__)

# JWKS 경로로 검증하는 알고리즘. 이 밖의 알고리즘(HS256, none 등)은 이 경로에서 받지 않는다.
ASYMMETRIC_ALGORITHMS = ("ES256", "RS256")
CACHE_TTL_SECONDS = 600.0
REFRESH_MIN_INTERVAL_SECONDS = 30.0
FETCH_TIMEOUT_SECONDS = 5.0
# 경고 로그에 남기는 kid의 최대 길이. 위조 토큰으로 로그 양을 키우지 못하게 자른다.
LOGGED_KID_MAX_CHARS = 64


def jwks_url(supabase_url: str) -> str:
    return supabase_url.rstrip("/") + "/auth/v1/.well-known/jwks.json"


class JwksCache:
    def __init__(
        self,
        url: str,
        *,
        ttl: float = CACHE_TTL_SECONDS,
        min_refresh_interval: float = REFRESH_MIN_INTERVAL_SECONDS,
        timeout: float = FETCH_TIMEOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.url = url
        self.ttl = ttl
        self.min_refresh_interval = min_refresh_interval
        self.timeout = timeout
        self.clock = clock
        # (조회 시각, kid별 키). 통째로 바꾸므로 락 없이 읽어도 두 값이 어긋나지 않는다.
        self._snapshot: tuple[float, dict[str, PyJWK]] | None = None
        self._attempted_at: float | None = None
        # 동시에 들어온 요청이 같은 조회를 여러 번 하지 않도록 조회와 캐시 갱신을
        # 한 번에 하나씩 한다.
        self._lock = threading.Lock()

    def get_key(self, kid: str) -> PyJWK | None:
        """kid의 공개 키. 키가 없거나 조회할 수 없으면 None."""
        # 빠른 경로: 신선한 캐시에 있으면 다른 요청의 재조회(락)를 기다리지 않는다.
        key = self._fresh_key(kid, self.clock())
        if key is not None:
            return key
        with self._lock:
            now = self.clock()
            # 락을 기다리는 동안 다른 요청이 새로 받아 왔을 수 있다.
            key = self._fresh_key(kid, now)
            if key is None and (
                self._attempted_at is None or now - self._attempted_at >= self.min_refresh_interval
            ):
                self._refresh(now)
                key = self._fresh_key(kid, now)
            if key is None:
                logger.warning(
                    "토큰의 kid에 맞는 JWKS 공개 키가 없다: %r", kid[:LOGGED_KID_MAX_CHARS]
                )
            return key

    def _fresh_key(self, kid: str, now: float) -> PyJWK | None:
        snapshot = self._snapshot
        if snapshot is None or now - snapshot[0] >= self.ttl:
            return None
        return snapshot[1].get(kid)

    def _refresh(self, now: float) -> None:
        self._attempted_at = now
        try:
            entries = self._fetch()["keys"]
            keys = {}
            for entry in entries:
                key = _usable_key(entry)
                if key is not None:
                    keys[entry["kid"]] = key
        except (
            httpx.InvalidURL,
            httpcore.TimeoutException,
            httpcore.NetworkError,
            httpcore.ProtocolError,
            httpcore.UnsupportedProtocol,
            ValueError,
            KeyError,
            TypeError,
        ) as exc:
            # 캐시는 그대로 둔다. TTL 안의 키는 계속 쓰고, TTL이 지난 키는 _fresh_key가 버린다.
            # 다음 조회는 재조회 최소 간격 뒤다.
            logger.warning("JWKS 조회 실패(%s): %r", self.url, exc)
            return
        self._snapshot = (now, keys)
        if not keys:
            logger.warning("JWKS에 ES256·RS256 공개 키가 없다(%s)", self.url)

    def _fetch(self) -> Any:
        """JWKS를 GET으로 받아 JSON으로 돌려준다. 리다이렉트는 따라가지 않는다.

        연결·TLS·상태줄·헤더·본문 전체가 timeout초 안에 끝나야 한다(조금씩 흘려 보내는 응답 포함).
        """
        deadline = time.monotonic() + self.timeout
        url = httpx.URL(self.url)
        timeouts = {name: self.timeout for name in ("connect", "read", "write", "pool")}
        with httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(), network_backend=_DeadlineBackend(deadline)
        ) as pool:
            response = pool.request(
                "GET",
                httpcore.URL(
                    scheme=url.raw_scheme, host=url.raw_host, port=url.port, target=url.raw_path
                ),
                headers=[(b"Host", url.netloc), (b"Accept", b"application/json")],
                extensions={"timeout": timeouts},
            )
        if not 200 <= response.status < 300:
            raise ValueError(f"HTTP {response.status}")
        return json.loads(response.content)


class _DeadlineBackend(httpcore.NetworkBackend):
    """만든 연결의 연결·읽기·쓰기 대기를 모두 deadline(time.monotonic 기준) 안으로 줄인다."""

    def __init__(self, deadline: float) -> None:
        self._backend = httpcore.SyncBackend()
        self._deadline = deadline

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.NetworkStream:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise httpcore.ConnectTimeout("JWKS 조회 시간 상한을 넘었다")
        stream = self._backend.connect_tcp(
            host,
            port,
            timeout=remaining if timeout is None else min(timeout, remaining),
            local_address=local_address,
            socket_options=socket_options,
        )
        return _DeadlineStream(stream, self._deadline)

    def connect_unix_socket(self, *args: Any, **kwargs: Any) -> httpcore.NetworkStream:
        raise httpcore.UnsupportedProtocol("유닉스 소켓으로는 JWKS를 조회하지 않는다")

    def sleep(self, seconds: float) -> None:
        self._backend.sleep(seconds)


def _usable_key(entry: object) -> PyJWK | None:
    """kid가 있는 ES256·RS256 공개 키만 받는다. 대칭 키(oct)나 다른 알고리즘은 버린다."""
    if not isinstance(entry, dict) or not isinstance(entry.get("kid"), str):
        return None
    try:
        key = PyJWK(entry)
    except (PyJWTError, ValueError, KeyError, TypeError):
        return None
    if key.algorithm_name not in ASYMMETRIC_ALGORITHMS:
        return None
    return key
