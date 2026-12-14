"""Supabase 비대칭 서명 키(JWKS) 검증.

테스트 안에서 ES256·RS256 키 쌍을 만들고 루프백 테스트 서버(tests/local_site.py)가 JWKS를 돌려준다.
외부 네트워크(실제 Supabase)는 부르지 않는다.
"""

import base64
import hashlib
import hmac
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from jwt.algorithms import ECAlgorithm, HMACAlgorithm, RSAAlgorithm
from pydantic import ValidationError

from app.config import Settings
from app.jwks import JwksCache, jwks_url
from tests.conftest import Api
from tests.local_site import LocalSite, drip, drip_headers, respond, wait_then
from tests.tokens import SECRET, auth, make_token

JWKS_PATH = "/auth/v1/.well-known/jwks.json"
JSON = "application/json"

EC_KEY = ec.generate_private_key(ec.SECP256R1())
RSA_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
# 같은 kid로 서명했지만 JWKS에 없는 키(서명 오류 확인용)
OTHER_EC_KEY = ec.generate_private_key(ec.SECP256R1())


def public_jwk(private_key: Any, kid: str) -> dict[str, Any]:
    if isinstance(private_key, ec.EllipticCurvePrivateKey):
        jwk = ECAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        alg = "ES256"
    else:
        jwk = RSAAlgorithm.to_jwk(private_key.public_key(), as_dict=True)
        alg = "RS256"
    return {**jwk, "kid": kid, "alg": alg, "use": "sig"}


def jwks_body(*keys: dict[str, Any]) -> str:
    return json.dumps({"keys": list(keys)})


EC_JWK = public_jwk(EC_KEY, "ec-1")
RSA_JWK = public_jwk(RSA_KEY, "rsa-1")


def es256_token(kid: str = "ec-1", key: Any = EC_KEY, **claims: object) -> str:
    return make_token(secret=key, algorithm="ES256", headers={"kid": kid}, **claims)


def rs256_token(kid: str = "rsa-1", **claims: object) -> str:
    return make_token(secret=RSA_KEY, algorithm="RS256", headers={"kid": kid}, **claims)


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def forge_hs256(secret: bytes, kid: str | None = None) -> str:
    """secret을 HMAC 비밀로 써서 서명한 HS256 토큰.

    PyJWT는 PEM 공개 키를 HMAC 비밀로 쓰는 것을 거부하므로 공격자처럼 직접 서명한다.
    """
    now = int(time.time())
    header: dict[str, object] = {"alg": "HS256", "typ": "JWT"}
    if kid is not None:
        header["kid"] = kid
    claims = {
        "sub": str(uuid.uuid4()),
        "aud": "authenticated",
        "iat": now,
        "exp": now + 3600,
    }
    signing_input = f"{b64url(json.dumps(header).encode())}.{b64url(json.dumps(claims).encode())}"
    signature = hmac.new(secret, signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{b64url(signature)}"


def public_pem(private_key: Any) -> bytes:
    return private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def jwks_site(site: LocalSite) -> LocalSite:
    site.routes[JWKS_PATH] = respond(jwks_body(EC_JWK, RSA_JWK), content_type=JSON)
    return site


def fetch_count(site: LocalSite) -> int:
    return site.paths().count(JWKS_PATH)


# --- JwksCache: 캐시 TTL, 재조회 최소 간격, fail closed ---


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def make_cache(jwks_site: LocalSite, clock: FakeClock) -> Callable[..., JwksCache]:
    def make(**overrides: Any) -> JwksCache:
        options: dict[str, Any] = {"ttl": 600, "min_refresh_interval": 30, "clock": clock}
        return JwksCache(jwks_url(jwks_site.url("")), **{**options, **overrides})

    return make


def test_jwks_url_from_supabase_url() -> None:
    assert (
        jwks_url("https://abc.supabase.co/")
        == "https://abc.supabase.co/auth/v1/.well-known/jwks.json"
    )


def test_cache_returns_keys_by_kid(make_cache: Callable[..., JwksCache]) -> None:
    cache = make_cache()
    ec_key = cache.get_key("ec-1")
    rsa_key = cache.get_key("rsa-1")
    assert ec_key is not None and ec_key.algorithm_name == "ES256"
    assert rsa_key is not None and rsa_key.algorithm_name == "RS256"


def test_cache_reuses_keys_until_ttl(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    clock.advance(599)
    assert cache.get_key("ec-1") is not None
    assert cache.get_key("rsa-1") is not None
    assert fetch_count(jwks_site) == 1

    clock.advance(1)  # TTL이 지나면 다시 조회한다.
    assert cache.get_key("ec-1") is not None
    assert fetch_count(jwks_site) == 2


def test_unknown_kid_refetches_once_per_min_interval(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    clock.advance(30)
    # 모르는 kid: 직전 조회에서 최소 간격이 지났으므로 한 번 다시 조회한다.
    assert cache.get_key("unknown-1") is None
    assert fetch_count(jwks_site) == 2
    # 최소 간격 안의 모르는 kid(위조 토큰 폭주)는 조회하지 않는다. 아는 키는 계속 쓴다.
    for i in range(20):
        clock.advance(1)
        assert cache.get_key(f"forged-{i}") is None
    assert cache.get_key("ec-1") is not None
    assert fetch_count(jwks_site) == 2


def test_new_kid_after_key_rotation_is_fetched(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    rotated = public_jwk(OTHER_EC_KEY, "ec-2")
    jwks_site.routes[JWKS_PATH] = respond(jwks_body(rotated), content_type=JSON)

    clock.advance(10)
    assert cache.get_key("ec-2") is None  # 최소 간격 전에는 새 kid를 아직 모른다.
    clock.advance(20)
    assert cache.get_key("ec-2") is not None
    # 새 목록으로 바꾸므로 JWKS에서 빠진 키는 더 이상 쓰지 않는다.
    assert cache.get_key("ec-1") is None


@pytest.mark.parametrize(
    "handler",
    [
        pytest.param(respond("oops", status=500, content_type="text/plain"), id="http-500"),
        pytest.param(respond("not json", content_type=JSON), id="not-json"),
        pytest.param(respond(json.dumps({"no": "keys"}), content_type=JSON), id="no-keys-field"),
        pytest.param(respond(json.dumps({"keys": 1}), content_type=JSON), id="keys-not-list"),
    ],
)
def test_fetch_failure_returns_no_key(
    make_cache: Callable[..., JwksCache],
    jwks_site: LocalSite,
    handler: Any,
    caplog: pytest.LogCaptureFixture,
) -> None:
    jwks_site.routes[JWKS_PATH] = handler
    cache = make_cache()
    with caplog.at_level(logging.WARNING, logger="app.jwks"):
        assert cache.get_key("ec-1") is None
    assert "JWKS 조회 실패" in caplog.text


def test_connection_refused_returns_no_key(caplog: pytest.LogCaptureFixture) -> None:
    with LocalSite() as stopped:
        url = jwks_url(stopped.url(""))
    cache = JwksCache(url, timeout=1)
    with caplog.at_level(logging.WARNING, logger="app.jwks"):
        assert cache.get_key("ec-1") is None
    assert "JWKS 조회 실패" in caplog.text


def test_fetch_times_out(make_cache: Callable[..., JwksCache], jwks_site: LocalSite) -> None:
    release = threading.Event()
    jwks_site.routes[JWKS_PATH] = wait_then(release, respond(jwks_body(EC_JWK)))
    cache = make_cache(timeout=0.2)
    started = time.monotonic()
    try:
        assert cache.get_key("ec-1") is None
    finally:
        release.set()
    assert time.monotonic() - started < 3


def test_failure_after_ttl_does_not_keep_stale_keys(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    jwks_site.routes[JWKS_PATH] = respond("down", status=503, content_type="text/plain")
    clock.advance(600)
    assert cache.get_key("ec-1") is None  # 지난 키로 통과시키지 않는다(fail closed).
    # 실패한 조회도 최소 간격에 센다: 장애 중에 요청마다 조회하지 않는다.
    clock.advance(10)
    assert cache.get_key("ec-1") is None
    assert fetch_count(jwks_site) == 2

    jwks_site.routes[JWKS_PATH] = respond(jwks_body(EC_JWK), content_type=JSON)
    clock.advance(20)
    assert cache.get_key("ec-1") is not None  # 회복되면 다시 받는다.
    assert fetch_count(jwks_site) == 3


def wait_for_fetches(site: LocalSite, count: int) -> None:
    deadline = time.monotonic() + 5
    while fetch_count(site) < count:
        assert time.monotonic() < deadline, f"JWKS 조회가 {count}번 오지 않았다"
        time.sleep(0.01)


def test_fresh_key_does_not_wait_for_refresh(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    release = threading.Event()
    jwks_site.routes[JWKS_PATH] = wait_then(
        release, respond(jwks_body(EC_JWK, RSA_JWK), content_type=JSON)
    )
    clock.advance(30)
    # 위조 kid가 일으킨 재조회가 응답을 기다리는 동안에도 신선한 키는 바로 돌려준다.
    refresh = threading.Thread(target=cache.get_key, args=("forged",))
    refresh.start()
    try:
        wait_for_fetches(jwks_site, 2)
        started = time.monotonic()
        assert cache.get_key("ec-1") is not None
        assert time.monotonic() - started < 0.5
    finally:
        release.set()
        refresh.join(timeout=5)


@pytest.mark.parametrize("slow", [drip, drip_headers], ids=["slow-body", "slow-headers"])
def test_fetch_has_total_deadline(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, slow: Any
) -> None:
    # 바이트를 0.05초마다 보내 단계별 대기 시간은 넘지 않지만, 조회 전체는 timeout 안에 끝나야 한다.
    jwks_site.routes[JWKS_PATH] = slow(jwks_site.stop, 0.05)
    cache = make_cache(timeout=0.5)
    result: list[object] = []
    fetching = threading.Thread(target=lambda: result.append(cache.get_key("ec-1")))
    fetching.start()
    fetching.join(timeout=3)
    assert not fetching.is_alive(), "JWKS 조회가 전체 시간 상한을 넘어 계속되었다"
    assert result == [None]


def test_failed_refetch_for_unknown_kid_keeps_fresh_keys(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite, clock: FakeClock
) -> None:
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    jwks_site.routes[JWKS_PATH] = respond("down", status=503, content_type="text/plain")
    clock.advance(30)
    assert cache.get_key("forged") is None  # 모르는 kid로 재조회했지만 실패
    assert fetch_count(jwks_site) == 2
    # 실패한 재조회가 TTL 안의 키를 지우지 않는다.
    assert cache.get_key("ec-1") is not None
    clock.advance(569)  # 첫 조회에서 599초
    assert cache.get_key("ec-1") is not None
    # TTL이 지나면 다시 조회하고, 실패하면 지난 키를 쓰지 않는다(fail closed).
    clock.advance(1)
    assert cache.get_key("ec-1") is None
    assert fetch_count(jwks_site) == 3


def test_invalid_url_fails_closed(caplog: pytest.LogCaptureFixture) -> None:
    # 설정 검증을 거치지 않은 잘못된 주소도 500이 아니라 키 없음(401)으로 끝난다.
    cache = JwksCache("http://[::1")
    with caplog.at_level(logging.WARNING, logger="app.jwks"):
        assert cache.get_key("ec-1") is None
    assert "JWKS 조회 실패" in caplog.text


def test_unknown_kid_is_truncated_in_log(
    make_cache: Callable[..., JwksCache], caplog: pytest.LogCaptureFixture
) -> None:
    cache = make_cache()
    with caplog.at_level(logging.WARNING, logger="app.jwks"):
        assert cache.get_key("k" * 10_000) is None
    assert "k" * 64 in caplog.text
    assert "k" * 65 not in caplog.text


def test_only_asymmetric_keys_with_kid_are_used(
    make_cache: Callable[..., JwksCache], jwks_site: LocalSite
) -> None:
    symmetric = {**HMACAlgorithm.to_jwk(SECRET.encode(), as_dict=True), "kid": "oct-1"}
    no_kid = {k: v for k, v in public_jwk(OTHER_EC_KEY, "x").items() if k != "kid"}
    broken = {"kty": "EC", "crv": "P-256", "kid": "broken-1", "x": "AA", "y": "AA"}
    jwks_site.routes[JWKS_PATH] = respond(
        jwks_body(symmetric, no_kid, broken, EC_JWK), content_type=JSON
    )
    cache = make_cache()
    assert cache.get_key("ec-1") is not None
    assert cache.get_key("oct-1") is None
    assert cache.get_key("broken-1") is None


# --- 앱: 설정에 따른 알고리즘 선택과 401 ---


@pytest.fixture
def jwks_api(make_api: Callable[..., Api], jwks_site: LocalSite) -> Api:
    """SUPABASE_URL만 설정한(JWKS 검증만 켠) 앱."""
    return make_api(supabase_jwt_secret="", supabase_url=jwks_site.url(""))


@pytest.fixture
def both_api(make_api: Callable[..., Api], jwks_site: LocalSite) -> Api:
    """SUPABASE_JWT_SECRET과 SUPABASE_URL을 모두 설정한 앱."""
    return make_api(supabase_url=jwks_site.url(""))


def assert_unauthorized(response: Any) -> None:
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("make", [es256_token, rs256_token], ids=["ES256", "RS256"])
def test_asymmetric_token_is_accepted(jwks_api: Api, make: Callable[..., str]) -> None:
    user_id = uuid.uuid4()
    response = jwks_api.client.get(
        "/api/v1/me", headers=auth(make(sub=str(user_id), email="jwks@example.com"))
    )
    assert response.status_code == 200
    assert response.json() == {"id": str(user_id), "email": "jwks@example.com"}


def test_both_configured_accepts_hs256_and_asymmetric(both_api: Api) -> None:
    for token in (make_token(), es256_token(), rs256_token()):
        assert both_api.client.get("/api/v1/me", headers=auth(token)).status_code == 200


def test_secret_only_rejects_asymmetric_token(api: Api, jwks_site: LocalSite) -> None:
    # 기본 api는 SUPABASE_JWT_SECRET만 설정했다. 비대칭 토큰은 받지 않고 JWKS도 조회하지 않는다.
    assert_unauthorized(api.client.get("/api/v1/me", headers=auth(es256_token())))
    assert fetch_count(jwks_site) == 0


def test_jwks_only_rejects_hs256_token(jwks_api: Api) -> None:
    # SUPABASE_JWT_SECRET이 없으면 HS256은 설정되지 않은 방식이다(비밀이 맞아도 거부).
    assert_unauthorized(jwks_api.client.get("/api/v1/me", headers=auth(make_token())))


ALG_NONE = (
    f"{b64url(json.dumps({'alg': 'none', 'typ': 'JWT', 'kid': 'ec-1'}).encode())}."
    f"{b64url(json.dumps({'sub': str(uuid.uuid4()), 'aud': 'authenticated'}).encode())}."
)


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(ALG_NONE, id="alg-none"),
        # 알고리즘 혼동: JWKS의 공개 키(PEM, JWK JSON)를 HMAC 비밀로 쓴 HS256 토큰
        pytest.param(forge_hs256(public_pem(EC_KEY), kid="ec-1"), id="hs256-with-ec-pem"),
        pytest.param(forge_hs256(public_pem(RSA_KEY), kid="rsa-1"), id="hs256-with-rsa-pem"),
        pytest.param(forge_hs256(json.dumps(EC_JWK).encode(), kid="ec-1"), id="hs256-with-jwk"),
        # 키의 알고리즘과 다른 alg: ec-1(ES256) 키로 RS256 토큰을 검증하게 하는 시도
        pytest.param(
            make_token(secret=RSA_KEY, algorithm="RS256", headers={"kid": "ec-1"}),
            id="rs256-against-ec-kid",
        ),
        pytest.param(
            make_token(secret=EC_KEY, algorithm="ES256", headers={"kid": "rsa-1"}),
            id="es256-against-rsa-kid",
        ),
        # 허용 목록 밖의 비대칭 알고리즘
        pytest.param(
            make_token(secret=RSA_KEY, algorithm="PS256", headers={"kid": "rsa-1"}),
            id="ps256",
        ),
        pytest.param(
            make_token(
                secret=ec.generate_private_key(ec.SECP384R1()),
                algorithm="ES384",
                headers={"kid": "ec-1"},
            ),
            id="es384",
        ),
        pytest.param(es256_token(exp_offset=-60), id="expired"),
        pytest.param(es256_token(aud="anon"), id="wrong-audience"),
        pytest.param(es256_token(aud=None), id="no-audience"),
        pytest.param(es256_token(exp=None), id="no-exp"),
        pytest.param(es256_token(sub=None), id="no-sub"),
        pytest.param(es256_token(sub="not-a-uuid"), id="non-uuid-sub"),
        pytest.param(es256_token(key=OTHER_EC_KEY), id="bad-signature"),
        pytest.param(rs256_token(exp_offset=-60), id="rs256-expired"),
        pytest.param(es256_token(kid="unknown-kid"), id="unknown-kid"),
        pytest.param(make_token(secret=EC_KEY, algorithm="ES256"), id="no-kid"),
        pytest.param("not-a-jwt", id="malformed"),
    ],
)
@pytest.mark.parametrize("config", ["jwks_only", "both"])
def test_jwks_path_rejects_invalid_token(
    request: pytest.FixtureRequest, config: str, token: str
) -> None:
    api: Api = request.getfixturevalue("jwks_api" if config == "jwks_only" else "both_api")
    assert_unauthorized(api.client.get("/api/v1/me", headers=auth(token)))


def test_unknown_kid_flood_fetches_jwks_once(jwks_api: Api, jwks_site: LocalSite) -> None:
    # 첫 요청이 JWKS를 받고, 이어지는 위조 kid는 재조회 최소 간격(30초) 안이라 다시 조회하지 않는다.
    for _ in range(10):
        response = jwks_api.client.get(
            "/api/v1/me", headers=auth(es256_token(kid=str(uuid.uuid4())))
        )
        assert_unauthorized(response)
    assert fetch_count(jwks_site) == 1
    assert jwks_api.client.get("/api/v1/me", headers=auth(es256_token())).status_code == 200


def test_jwks_fetch_failure_fails_closed(
    jwks_api: Api, jwks_site: LocalSite, caplog: pytest.LogCaptureFixture
) -> None:
    jwks_site.routes[JWKS_PATH] = respond("down", status=503, content_type="text/plain")
    with caplog.at_level(logging.WARNING, logger="app.jwks"):
        response = jwks_api.client.get("/api/v1/me", headers=auth(es256_token()))
    assert_unauthorized(response)
    # 응답에는 서버 내부 사정(JWKS 주소·조회 실패)을 드러내지 않고 로그에만 남긴다.
    assert response.json() == {"detail": "Invalid token"}
    assert "JWKS 조회 실패" in caplog.text


def test_settings_require_secret_or_url() -> None:
    with pytest.raises(ValidationError, match="SUPABASE_JWT_SECRET.*SUPABASE_URL"):
        Settings(_env_file=None, supabase_jwt_secret="", supabase_url="")
    # JWKS만 쓰는 프로젝트는 SUPABASE_JWT_SECRET 없이 시작한다.
    settings = Settings(
        _env_file=None, supabase_jwt_secret="", supabase_url="https://abc.supabase.co"
    )
    assert settings.supabase_url == "https://abc.supabase.co"


@pytest.mark.parametrize(
    "url",
    [
        "http://abc.supabase.co",
        "http://10.0.0.1:54321",
        "abc.supabase.co",
        " ",
        "https://",
        "ftp://abc.supabase.co",
        "http://[::1",
    ],
)
def test_settings_reject_invalid_supabase_url(url: str) -> None:
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(_env_file=None, supabase_url=url)


@pytest.mark.parametrize(
    "url",
    [
        "https://abc.supabase.co",
        "https://abc.supabase.co/",
        "http://127.0.0.1:54321",
        "http://localhost:54321",
        "http://[::1]:54321",
    ],
)
def test_settings_accept_https_or_loopback_http(url: str) -> None:
    assert Settings(_env_file=None, supabase_url=url).supabase_url == url
