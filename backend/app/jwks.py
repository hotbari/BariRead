"""Supabase 비대칭 서명 키(JWKS) 조회와 메모리 캐시.

키 목록은 성공한 조회 뒤 CACHE_TTL_SECONDS 동안 쓴다. 모르는 kid가 오거나 TTL이 지나면 다시
조회하되, 직전 조회 시도(성공·실패 모두)에서 REFRESH_MIN_INTERVAL_SECONDS가 지나지 않았으면
조회하지 않는다. 위조 토큰(임의의 kid)이 몰려도 JWKS 조회는 이 간격에 한 번을 넘지 않는다.
조회가 실패하거나 TTL이 지난 키만 남았으면 키를 돌려주지 않는다(fail closed).
"""

import logging
import threading
import time
from collections.abc import Callable

import httpx
from jwt import PyJWK
from jwt.exceptions import PyJWTError

logger = logging.getLogger(__name__)

# JWKS 경로로 검증하는 알고리즘. 이 밖의 알고리즘(HS256, none 등)은 이 경로에서 받지 않는다.
ASYMMETRIC_ALGORITHMS = ("ES256", "RS256")
CACHE_TTL_SECONDS = 600.0
REFRESH_MIN_INTERVAL_SECONDS = 30.0
FETCH_TIMEOUT_SECONDS = 5.0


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
        self._keys: dict[str, PyJWK] = {}
        self._fetched_at: float | None = None
        self._attempted_at: float | None = None
        # 동시에 들어온 요청이 같은 조회를 여러 번 하지 않도록 조회와 캐시 갱신을
        # 한 번에 하나씩 한다.
        self._lock = threading.Lock()

    def get_key(self, kid: str) -> PyJWK | None:
        """kid의 공개 키. 키가 없거나 조회할 수 없으면 None."""
        with self._lock:
            now = self.clock()
            if not self._is_fresh(now) or kid not in self._keys:
                if self._attempted_at is None or (
                    now - self._attempted_at >= self.min_refresh_interval
                ):
                    self._refresh(now)
            if not self._is_fresh(now):
                return None
            key = self._keys.get(kid)
            if key is None:
                logger.warning("JWKS에 토큰의 kid가 없다: %r", kid)
            return key

    def _is_fresh(self, now: float) -> bool:
        return self._fetched_at is not None and now - self._fetched_at < self.ttl

    def _refresh(self, now: float) -> None:
        self._attempted_at = now
        try:
            response = httpx.get(self.url, timeout=self.timeout)
            response.raise_for_status()
            entries = response.json()["keys"]
            keys = {}
            for entry in entries:
                key = _usable_key(entry)
                if key is not None:
                    keys[entry["kid"]] = key
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            # 지난 키로 통과시키지 않는다. 다음 조회는 재조회 최소 간격 뒤다.
            logger.warning("JWKS 조회 실패(%s): %s", self.url, exc)
            self._keys = {}
            self._fetched_at = None
            return
        self._keys = keys
        self._fetched_at = now
        if not keys:
            logger.warning("JWKS에 ES256·RS256 공개 키가 없다(%s)", self.url)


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
