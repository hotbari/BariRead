"""저장소 어댑터 단위 테스트. Supabase Storage는 HTTP를 모킹한다."""

import json
import uuid
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.storage import StorageObjectNotFound, create_storage, document_object_key
from app.storage.local import LocalStorage
from app.storage.supabase import SupabaseStorage
from tests.fake_supabase import BUCKET, SERVICE_ROLE_KEY, SUPABASE_URL, FakeSupabaseStorage
from tests.tokens import SECRET

USER_ID = uuid.UUID("00000000-0000-0000-0000-00000000000a")
DOCUMENT_ID = uuid.UUID("00000000-0000-0000-0000-0000000000d1")
KEY = document_object_key(USER_ID, DOCUMENT_ID)
DATA = b"%PDF-1.7\n" + bytes(range(256)) * 600  # 여러 조각으로 읽히는 크기


def test_object_key_is_per_user() -> None:
    assert KEY == f"{USER_ID}/{DOCUMENT_ID}.pdf"


def test_local_storage_round_trip(tmp_path: Path) -> None:
    storage = LocalStorage(tmp_path)
    storage.save(KEY, DATA, "application/pdf")
    assert (tmp_path / str(USER_ID) / f"{DOCUMENT_ID}.pdf").read_bytes() == DATA
    # 임시 파일이 남지 않는다.
    assert [p.name for p in (tmp_path / str(USER_ID)).iterdir()] == [f"{DOCUMENT_ID}.pdf"]
    assert b"".join(storage.open(KEY)) == DATA

    storage.delete(KEY)
    assert not (tmp_path / KEY).exists()
    with pytest.raises(StorageObjectNotFound):
        storage.open(KEY)
    storage.delete(KEY)  # 없는 객체 삭제는 에러가 아니다


@pytest.mark.parametrize("key", ["../outside.pdf", "/etc/passwd"])
def test_local_storage_rejects_keys_outside_root(tmp_path: Path, key: str) -> None:
    storage = LocalStorage(tmp_path / "root")
    with pytest.raises(ValueError):
        storage.save(key, DATA, "application/pdf")


def test_supabase_storage_round_trip() -> None:
    fake = FakeSupabaseStorage()
    storage = fake.client()

    storage.save(KEY, DATA, "application/pdf")
    upload = fake.requests[-1]
    assert upload.method == "POST"
    assert str(upload.url) == f"{SUPABASE_URL}/storage/v1/object/{BUCKET}/{KEY}"
    assert upload.headers["apikey"] == SERVICE_ROLE_KEY
    assert upload.headers["authorization"] == f"Bearer {SERVICE_ROLE_KEY}"
    assert upload.headers["content-type"] == "application/pdf"
    assert fake.objects[KEY] == (DATA, "application/pdf")

    assert b"".join(storage.open(KEY)) == DATA
    assert fake.requests[-1].method == "GET"

    storage.delete(KEY)
    delete = fake.requests[-1]
    assert (delete.method, delete.url.path) == ("DELETE", f"/storage/v1/object/{BUCKET}")
    assert json.loads(delete.content) == {"prefixes": [KEY]}
    assert fake.objects == {}
    storage.delete(KEY)  # 없는 객체 삭제는 에러가 아니다


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(404, json={"statusCode": "404", "error": "not_found"}),
        # 일부 Storage API 버전은 없는 객체를 400 + 본문 statusCode "404"로 알린다.
        httpx.Response(400, json={"statusCode": "404", "error": "not_found"}),
    ],
)
def test_supabase_storage_missing_object(response: httpx.Response) -> None:
    storage = SupabaseStorage(
        url=SUPABASE_URL,
        service_role_key=SERVICE_ROLE_KEY,
        bucket=BUCKET,
        transport=httpx.MockTransport(lambda request: response),
    )
    with pytest.raises(StorageObjectNotFound):
        storage.open(KEY)


@pytest.mark.parametrize("operation", ["save", "open", "delete"])
def test_supabase_storage_raises_on_server_error(operation: str) -> None:
    fake = FakeSupabaseStorage()
    storage = fake.client()
    fake.fail_next = 500
    with pytest.raises(httpx.HTTPStatusError):
        if operation == "save":
            storage.save(KEY, DATA, "application/pdf")
        elif operation == "open":
            storage.open(KEY)
        else:
            storage.delete(KEY)


def test_create_storage_defaults_to_local(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, supabase_jwt_secret=SECRET, storage_dir=str(tmp_path))
    storage = create_storage(settings)
    assert isinstance(storage, LocalStorage)
    assert storage.root == tmp_path.resolve()


def test_create_storage_supabase() -> None:
    settings = Settings(
        _env_file=None,
        supabase_jwt_secret=SECRET,
        storage_backend="supabase",
        supabase_url=SUPABASE_URL + "/",
        supabase_service_role_key=SERVICE_ROLE_KEY,
        supabase_storage_bucket="private-docs",
    )
    storage = create_storage(settings)
    assert isinstance(storage, SupabaseStorage)
    assert storage.bucket == "private-docs"
    assert str(storage.client.base_url) == f"{SUPABASE_URL}/storage/v1/"


@pytest.mark.parametrize(
    "missing", [{"supabase_url": ""}, {"supabase_service_role_key": ""}], ids=["url", "key"]
)
def test_supabase_backend_requires_credentials(missing: dict[str, str]) -> None:
    values = {"supabase_url": SUPABASE_URL, "supabase_service_role_key": SERVICE_ROLE_KEY}
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(
            _env_file=None,
            supabase_jwt_secret=SECRET,
            storage_backend="supabase",
            **(values | missing),
        )


def test_settings_reads_storage_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1024")
    monkeypatch.setenv("STORAGE_BACKEND", "supabase")
    monkeypatch.setenv("SUPABASE_URL", SUPABASE_URL)
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", SERVICE_ROLE_KEY)
    monkeypatch.setenv("SUPABASE_STORAGE_BUCKET", "b")
    settings = Settings(_env_file=None, supabase_jwt_secret=SECRET)
    assert settings.max_upload_bytes == 1024
    assert settings.storage_backend == "supabase"
    assert settings.supabase_storage_bucket == "b"


def test_settings_storage_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("MAX_UPLOAD_BYTES", "STORAGE_BACKEND", "STORAGE_DIR", "SUPABASE_STORAGE_BUCKET"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None, supabase_jwt_secret=SECRET)
    assert settings.max_upload_bytes == 50 * 1024 * 1024
    assert settings.storage_backend == "local"
    assert settings.storage_dir == "storage"
    assert settings.supabase_storage_bucket == "documents"
