"""문서 API를 실제 Postgres와 임시 로컬 저장소에서 검증한다."""

import hashlib
import json
import socket
import uuid
from collections.abc import Iterator
from urllib.parse import urlsplit

import anyio
import psycopg
import pytest

from app.api.documents import MULTIPART_OVERHEAD_BYTES
from tests.conftest import TEST_MAX_UPLOAD_BYTES, Api
from tests.fake_supabase import FakeSupabaseStorage
from tests.live_server import live_server
from tests.tokens import user_headers

DOCUMENTS = "/api/v1/documents"
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"


def pdf_bytes(marker: str) -> bytes:
    """내용이 서로 다른(해시가 다른) 작은 PDF."""
    return PDF + marker.encode()


def upload(
    api: Api,
    headers: dict[str, str],
    data: bytes = PDF,
    filename: str = "paper.pdf",
    **fields: str,
):
    return api.client.post(
        DOCUMENTS,
        headers=headers,
        files={"file": (filename, data, "application/pdf")},
        data=fields,
    )


def register_url(api: Api, headers: dict[str, str], url: str, **fields: str):
    return api.client.post(DOCUMENTS, headers=headers, json={"url": url, **fields})


def document_row(api: Api, document_id: str) -> dict | None:
    with psycopg.connect(api.dsn) as conn:
        cur = conn.execute(
            "SELECT user_id, file_path, content_hash, source_url, status, document_type "
            "FROM documents WHERE id = %s",
            (document_id,),
        )
        row = cur.fetchone()
        if row is None:
            return None
        return dict(zip([c.name for c in cur.description], row, strict=True))


def count_documents(api: Api, user_id: uuid.UUID) -> int:
    with psycopg.connect(api.dsn) as conn:
        return conn.execute(
            "SELECT count(*) FROM documents WHERE user_id = %s", (user_id,)
        ).fetchone()[0]


def stored_files(api: Api) -> list[str]:
    if not api.storage_dir.exists():
        return []
    return sorted(
        p.relative_to(api.storage_dir).as_posix() for p in api.storage_dir.rglob("*") if p.is_file()
    )


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def bob() -> uuid.UUID:
    return uuid.uuid4()


# --- 등록: PDF ---


def test_upload_pdf_registers_document_and_stores_file_per_user(api: Api, alice: uuid.UUID) -> None:
    response = upload(api, user_headers(alice), title="  Attention  ", author="Vaswani")
    assert response.status_code == 201
    body = response.json()
    assert body["title"] == "Attention"
    assert body["author"] == "Vaswani"
    assert body["document_type"] == "PDF"
    assert body["status"] == "UPLOADED"
    assert body["source_url"] is None
    assert set(body) == {
        "id",
        "title",
        "author",
        "source_url",
        "document_type",
        "source_language",
        "status",
        "created_at",
        "failure_code",
        "failure_message",
        "published_date",
    }

    key = f"{alice}/{body['id']}.pdf"
    row = document_row(api, body["id"])
    assert row["user_id"] == alice
    assert row["file_path"] == key
    assert row["content_hash"] == hashlib.sha256(PDF).hexdigest()
    assert stored_files(api) == [key]
    assert (api.storage_dir / key).read_bytes() == PDF


def test_upload_title_defaults_to_filename(api: Api, alice: uuid.UUID) -> None:
    response = upload(api, user_headers(alice), filename="Deep Learning.PDF", title="  ")
    assert response.status_code == 201
    assert response.json()["title"] == "Deep Learning"
    assert response.json()["author"] is None


def test_pdf_is_detected_by_signature_not_extension(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    response = upload(api, headers, data=PDF, filename="notes.txt")
    assert response.status_code == 201

    for data, filename in [
        (b"PK\x03\x04 zip pretending to be pdf", "fake.pdf"),
        (b"hello %PDF-1.7", "late-signature.pdf"),
        (b"", "empty.pdf"),
    ]:
        response = upload(api, headers, data=data, filename=filename)
        assert response.status_code == 415, filename
        assert response.json()["detail"] == "PDF 파일이 아니다"
    assert count_documents(api, alice) == 1
    assert len(stored_files(api)) == 1


def test_upload_size_limit(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    at_limit = PDF + b"0" * (TEST_MAX_UPLOAD_BYTES - len(PDF))
    assert upload(api, headers, data=at_limit).status_code == 201

    response = upload(api, headers, data=at_limit + b"1")
    assert response.status_code == 413
    assert str(TEST_MAX_UPLOAD_BYTES) in response.json()["detail"]
    assert count_documents(api, alice) == 1
    assert len(stored_files(api)) == 1


BOUNDARY = "test-boundary"
UPLOAD_HEAD = (
    f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="file"; filename="big.pdf"\r\n'
    "Content-Type: application/pdf\r\n\r\n%PDF-1.7\n"
).encode()
CHUNK = 8 * 1024


def big_upload_chunks(total: int) -> Iterator[bytes]:
    """파일 파트 하나로 된 multipart 본문(total바이트 남짓)을 CHUNK씩 나눠 준다."""
    yield UPLOAD_HEAD
    sent = len(UPLOAD_HEAD)
    while sent < total:
        yield b"0" * CHUNK
        sent += CHUNK


def post_streaming(
    api: Api, headers: dict[str, str], chunks: Iterator[bytes], content_length: int | None
) -> tuple[int, dict, int]:
    """앱을 ASGI로 직접 불러 업로드를 조각으로 보낸다.

    (응답 상태, 응답 본문, 앱이 받아 간 요청 본문 바이트 수)를 돌려준다.
    """
    request_headers = [(k.lower().encode(), v.encode()) for k, v in headers.items()]
    request_headers.append((b"content-type", f"multipart/form-data; boundary={BOUNDARY}".encode()))
    if content_length is not None:
        request_headers.append((b"content-length", str(content_length).encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": DOCUMENTS,
        "raw_path": DOCUMENTS.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": request_headers,
        "client": ("127.0.0.1", 50000),
        "server": ("testserver", 80),
    }
    pulled = 0
    response: dict = {"body": b""}

    async def receive() -> dict:
        nonlocal pulled
        chunk = next(chunks, None)
        if chunk is None:
            return {"type": "http.request", "body": b"", "more_body": False}
        pulled += len(chunk)
        return {"type": "http.request", "body": chunk, "more_body": True}

    async def send(message: dict) -> None:
        if message["type"] == "http.response.start":
            response["status"] = message["status"]
        elif message["type"] == "http.response.body":
            response["body"] += message.get("body", b"")

    anyio.run(api.app, scope, receive, send)
    return response["status"], json.loads(response["body"]), pulled


BIG_UPLOAD_BYTES = 4 * 1024 * 1024


def test_upload_without_content_length_is_cut_off_while_streaming(
    api: Api, alice: uuid.UUID
) -> None:
    # chunked 전송(Content-Length 없음): 한도를 넘는 순간 413으로 멈추고 나머지 본문은 받지 않는다.
    status, body, pulled = post_streaming(
        api, user_headers(alice), big_upload_chunks(BIG_UPLOAD_BYTES), content_length=None
    )
    assert status == 413
    assert str(TEST_MAX_UPLOAD_BYTES) in body["detail"]
    assert pulled <= TEST_MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD_BYTES + CHUNK
    assert count_documents(api, alice) == 0
    assert stored_files(api) == []


def test_upload_with_large_content_length_is_rejected_before_reading(
    api: Api, alice: uuid.UUID
) -> None:
    status, body, pulled = post_streaming(
        api,
        user_headers(alice),
        big_upload_chunks(BIG_UPLOAD_BYTES),
        content_length=BIG_UPLOAD_BYTES,
    )
    assert (status, pulled) == (413, 0)
    assert str(TEST_MAX_UPLOAD_BYTES) in body["detail"]


def test_upload_content_length_check_on_real_server(api: Api, alice: uuid.UUID) -> None:
    # 실제 서버에 헤더만 보내도(본문을 보내지 않아도) 413이 바로 온다.
    authorization = user_headers(alice)["Authorization"]
    with live_server(api.app) as base:
        address = urlsplit(base)
        head = (
            f"POST {DOCUMENTS} HTTP/1.1\r\nHost: {address.netloc}\r\n"
            f"Authorization: {authorization}\r\n"
            f"Content-Type: multipart/form-data; boundary={BOUNDARY}\r\n"
            f"Content-Length: {100 * 1024 * 1024}\r\n\r\n"
        )
        with socket.create_connection((address.hostname, address.port), timeout=5) as sock:
            sock.sendall(head.encode())
            response = sock.recv(65536)
    assert response.startswith(b"HTTP/1.1 413")


def test_upload_without_file_is_422(api: Api, alice: uuid.UUID) -> None:
    response = api.client.post(
        DOCUMENTS, headers=user_headers(alice), files={"other": ("a.pdf", PDF)}
    )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "file"]


def test_upload_rejects_too_long_title(api: Api, alice: uuid.UUID) -> None:
    response = upload(api, user_headers(alice), title="t" * 501)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "title"]


@pytest.mark.parametrize("field", ["title", "author"])
def test_upload_rejects_nul_in_fields(api: Api, alice: uuid.UUID, field: str) -> None:
    response = upload(api, user_headers(alice), **{field: "a\x00b"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    assert count_documents(api, alice) == 0


def test_upload_filename_with_nul_is_cleaned(api: Api, alice: uuid.UUID) -> None:
    # httpx는 파일 이름의 NUL을 %00으로 바꾸므로 multipart 본문을 직접 만든다.
    head = UPLOAD_HEAD.replace(b'filename="big.pdf"', b'filename="bad\x00name.pdf"')
    body = head.removesuffix(b"%PDF-1.7\n") + PDF + f"\r\n--{BOUNDARY}--\r\n".encode()
    response = api.client.post(
        DOCUMENTS,
        headers=user_headers(alice) | {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}"},
        content=body,
    )
    assert response.status_code == 201
    assert response.json()["title"] == "badname"


def test_unsupported_content_type_is_415(api: Api, alice: uuid.UUID) -> None:
    response = api.client.post(
        DOCUMENTS,
        headers=user_headers(alice) | {"Content-Type": "application/pdf"},
        content=PDF,
    )
    assert response.status_code == 415


def test_registration_requires_auth(api: Api) -> None:
    assert api.client.post(DOCUMENTS, json={"url": "https://example.com"}).status_code == 401
    response = api.client.post(DOCUMENTS, files={"file": ("a.pdf", PDF)})
    assert response.status_code == 401
    assert stored_files(api) == []


# --- 등록: 중복 감지 ---


def test_same_file_by_same_user_is_409_with_existing_id(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    first = upload(api, headers, filename="a.pdf").json()

    response = upload(api, headers, filename="renamed.pdf", title="other title")
    assert response.status_code == 409
    assert response.json() == {"detail": "이미 등록한 문서다", "document_id": first["id"]}
    assert count_documents(api, alice) == 1
    assert stored_files(api) == [f"{alice}/{first['id']}.pdf"]

    # 내용이 다르면 다른 문서다.
    assert upload(api, headers, data=pdf_bytes("other")).status_code == 201


def test_same_file_by_other_user_is_allowed(api: Api, alice: uuid.UUID, bob: uuid.UUID) -> None:
    a = upload(api, user_headers(alice))
    b = upload(api, user_headers(bob))
    assert (a.status_code, b.status_code) == (201, 201)
    assert stored_files(api) == sorted(
        [f"{alice}/{a.json()['id']}.pdf", f"{bob}/{b.json()['id']}.pdf"]
    )


def test_same_url_by_same_user_is_409_after_normalization(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    first = register_url(api, headers, "https://example.com/post?id=1")
    assert first.status_code == 201

    for variant in [
        "https://example.com/post?id=1",
        "HTTPS://Example.COM:443/post?id=1#section-2",
        "  https://example.com/post?id=1  ",
    ]:
        response = register_url(api, headers, variant)
        assert response.status_code == 409, variant
        assert response.json()["document_id"] == first.json()["id"]
    assert count_documents(api, alice) == 1

    # 경로·쿼리가 다르면 다른 문서다.
    assert register_url(api, headers, "https://example.com/post?id=2").status_code == 201
    assert register_url(api, headers, "https://example.com/Post?id=1").status_code == 201


def test_same_url_by_other_user_is_allowed(api: Api, alice: uuid.UUID, bob: uuid.UUID) -> None:
    url = "https://example.com/shared"
    assert register_url(api, user_headers(alice), url).status_code == 201
    assert register_url(api, user_headers(bob), url).status_code == 201


def test_deleted_document_can_be_registered_again(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    pdf = upload(api, headers).json()
    web = register_url(api, headers, "https://example.com/a").json()
    for document in (pdf, web):
        assert (
            api.client.delete(f"{DOCUMENTS}/{document['id']}", headers=headers).status_code == 204
        )
    assert upload(api, headers).status_code == 201
    assert register_url(api, headers, "https://example.com/a").status_code == 201


def test_unique_index_blocks_concurrent_duplicate(api: Api, alice: uuid.UUID) -> None:
    # 중복 조회를 통과한 동시 요청이 있어도 UNIQUE 부분 인덱스가 두 번째 INSERT를 막는다.
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        conn.execute("INSERT INTO users (id, email) VALUES (%s, '')", (alice,))
        insert = (
            "INSERT INTO documents (user_id, title, document_type, content_hash, source_url) "
            "VALUES (%s, 't', %s, %s, %s)"
        )
        conn.execute(insert, (alice, "PDF", "h" * 64, None))
        conn.execute(insert, (alice, "WEB", None, "https://example.com/"))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(insert, (alice, "PDF", "h" * 64, None))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(insert, (alice, "WEB", None, "https://example.com/"))


# --- 등록: URL ---


def test_register_url_stores_normalized_url_without_fetching(api: Api, alice: uuid.UUID) -> None:
    response = register_url(
        api, user_headers(alice), "HTTP://Example.com:80#top", title="Blog", author="Kim"
    )
    assert response.status_code == 201
    body = response.json()
    assert body["source_url"] == "http://example.com/"
    assert body["document_type"] == "WEB"
    assert body["status"] == "UPLOADED"
    assert (body["title"], body["author"]) == ("Blog", "Kim")
    row = document_row(api, body["id"])
    assert (row["file_path"], row["content_hash"]) == (None, None)
    assert stored_files(api) == []


def test_register_url_title_defaults_to_url(api: Api, alice: uuid.UUID) -> None:
    response = register_url(api, user_headers(alice), "https://example.com:8443/a?b=c")
    assert response.json()["title"] == "https://example.com:8443/a?b=c"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/file.pdf",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,hi",
        "example.com/no-scheme",
        "https://",
        "https://user:pass@example.com/",
        "https://example.com:99999/",
        "https://example.com/" + "a" * 2048,
        "https://example.com/a\x00b",
        "https://exa\x00mple.com/",
    ],
)
def test_register_url_rejects_invalid_urls(api: Api, alice: uuid.UUID, url: str) -> None:
    response = register_url(api, user_headers(alice), url)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "url"]
    assert count_documents(api, alice) == 0


@pytest.mark.parametrize("field", ["title", "author"])
def test_register_url_rejects_nul_in_fields(api: Api, alice: uuid.UUID, field: str) -> None:
    response = register_url(api, user_headers(alice), "https://example.com/nul", **{field: "\x00"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", field]
    assert count_documents(api, alice) == 0


def test_register_url_requires_url_field(api: Api, alice: uuid.UUID) -> None:
    response = api.client.post(DOCUMENTS, headers=user_headers(alice), json={"title": "x"})
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "url"]


# --- 목록·상세·수정·삭제 ---


def test_list_returns_only_own_documents_newest_first(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    ids = [
        upload(api, user_headers(alice), data=pdf_bytes("1")).json()["id"],
        register_url(api, user_headers(alice), "https://example.com/2").json()["id"],
        upload(api, user_headers(alice), data=pdf_bytes("3")).json()["id"],
    ]
    upload(api, user_headers(bob), data=pdf_bytes("bob"))

    response = api.client.get(DOCUMENTS, headers=user_headers(alice))
    assert response.status_code == 200
    assert [d["id"] for d in response.json()] == ids[::-1]

    assert api.client.get(DOCUMENTS, headers=user_headers(uuid.uuid4())).json() == []


def test_get_document(api: Api, alice: uuid.UUID) -> None:
    created = upload(api, user_headers(alice)).json()
    response = api.client.get(f"{DOCUMENTS}/{created['id']}", headers=user_headers(alice))
    assert response.status_code == 200
    # 시그니처만 있는 가짜 PDF라 등록 뒤 백그라운드 처리가 FAILED(PDF_INVALID)로 끝난다.
    body = response.json()
    assert body == created | {
        "status": "FAILED",
        "failure_code": "PDF_INVALID",
        "failure_message": body["failure_message"],
    }


def test_patch_updates_only_sent_fields(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc = upload(api, headers, title="Old", author="Someone").json()
    url = f"{DOCUMENTS}/{doc['id']}"

    response = api.client.patch(url, headers=headers, json={"title": " New title "})
    assert response.status_code == 200
    assert (response.json()["title"], response.json()["author"]) == ("New title", "Someone")

    response = api.client.patch(url, headers=headers, json={"author": None})
    assert (response.json()["title"], response.json()["author"]) == ("New title", None)

    response = api.client.patch(url, headers=headers, json={"author": "Lee"})
    assert response.json()["author"] == "Lee"
    assert api.client.get(url, headers=headers).json()["author"] == "Lee"


@pytest.mark.parametrize(
    "body",
    [
        {"title": None},
        {"title": ""},
        {"title": "   "},
        {"author": ""},
        {"title": "a\x00b"},
        {"author": "\x00"},
    ],
)
def test_patch_rejects_empty_title_or_author(api: Api, alice: uuid.UUID, body: dict) -> None:
    headers = user_headers(alice)
    doc = upload(api, headers, title="Keep").json()
    response = api.client.patch(f"{DOCUMENTS}/{doc['id']}", headers=headers, json=body)
    assert response.status_code == 422
    assert api.client.get(f"{DOCUMENTS}/{doc['id']}", headers=headers).json()["title"] == "Keep"


def test_delete_removes_row_children_and_file(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc = upload(api, headers).json()
    insert_segments(api, doc["id"], 2)
    api.client.post("/api/v1/reading-sessions", headers=headers, json={"document_id": doc["id"]})
    assert stored_files(api) == [f"{alice}/{doc['id']}.pdf"]

    response = api.client.delete(f"{DOCUMENTS}/{doc['id']}", headers=headers)
    assert response.status_code == 204
    assert response.content == b""
    assert document_row(api, doc["id"]) is None
    assert stored_files(api) == []
    with psycopg.connect(api.dsn) as conn:
        for table in ("document_segments", "reading_sessions"):
            count = conn.execute(
                f"SELECT count(*) FROM {table} WHERE document_id = %s", (doc["id"],)
            ).fetchone()[0]
            assert count == 0, table
    assert api.client.get(f"{DOCUMENTS}/{doc['id']}", headers=headers).status_code == 404


def test_delete_keeps_row_when_file_delete_fails(api: Api, alice: uuid.UUID) -> None:
    # 파일을 지우지 못하면 행도 남겨 다시 삭제를 요청할 수 있게 한다.
    fake = FakeSupabaseStorage()
    api.app.state.storage = fake.client()
    headers = user_headers(alice)
    doc = upload(api, headers).json()

    fake.fail_next = 500
    with pytest.raises(Exception, match="500"):
        api.client.delete(f"{DOCUMENTS}/{doc['id']}", headers=headers)
    assert document_row(api, doc["id"]) is not None
    assert list(fake.objects) == [f"{alice}/{doc['id']}.pdf"]

    assert api.client.delete(f"{DOCUMENTS}/{doc['id']}", headers=headers).status_code == 204
    assert fake.objects == {}


def test_failed_file_save_leaves_no_row(api: Api, alice: uuid.UUID) -> None:
    fake = FakeSupabaseStorage()
    api.app.state.storage = fake.client()
    fake.fail_next = 500
    with pytest.raises(Exception, match="500"):
        upload(api, user_headers(alice))
    assert count_documents(api, alice) == 0
    # 실패한 업로드는 중복으로 잡히지 않는다.
    assert upload(api, user_headers(alice)).status_code == 201


def test_supabase_storage_backend_stores_file_per_user(api: Api, alice: uuid.UUID) -> None:
    fake = FakeSupabaseStorage()
    api.app.state.storage = fake.client()
    headers = user_headers(alice)

    doc = upload(api, headers).json()
    key = f"{alice}/{doc['id']}.pdf"
    assert fake.objects == {key: (PDF, "application/pdf")}
    assert document_row(api, doc["id"])["file_path"] == key

    response = api.client.get(f"{DOCUMENTS}/{doc['id']}/file", headers=headers)
    assert response.status_code == 200
    assert response.content == PDF

    assert api.client.delete(f"{DOCUMENTS}/{doc['id']}", headers=headers).status_code == 204
    assert fake.objects == {}
    assert stored_files(api) == []


# --- 세그먼트 ---


def insert_segments(api: Api, document_id: str, count: int) -> None:
    # 세그먼트를 만드는 쪽(extract)이 아직 없으므로 직접 넣는다. 순서를 섞어 넣어 정렬을 확인한다.
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        for index in reversed(range(count)):
            conn.execute(
                "INSERT INTO document_segments (document_id, segment_index, page_number, "
                "original_text, start_offset, end_offset) VALUES (%s, %s, %s, %s, %s, %s)",
                (document_id, index, index // 2 + 1, f"text {index}", index * 10, index * 10 + 9),
            )


def test_segments_in_order_with_pagination(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc = upload(api, headers).json()
    insert_segments(api, doc["id"], 5)
    url = f"{DOCUMENTS}/{doc['id']}/segments"

    response = api.client.get(url, headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 5
    assert [s["segment_index"] for s in body["items"]] == [0, 1, 2, 3, 4]
    first = body["items"][0]
    assert first == {
        "id": first["id"],
        "segment_index": 0,
        "page_number": 1,
        "original_text": "text 0",
        "translation": None,
        "start_offset": 0,
        "end_offset": 9,
        "bold": False,
        "italic": False,
    }

    page = api.client.get(url, headers=headers, params={"limit": 2, "offset": 2}).json()
    assert [s["segment_index"] for s in page["items"]] == [2, 3]
    assert page["total"] == 5
    page = api.client.get(url, headers=headers, params={"limit": 2, "offset": 4}).json()
    assert [s["segment_index"] for s in page["items"]] == [4]
    page = api.client.get(url, headers=headers, params={"offset": 10}).json()
    assert page == {"items": [], "total": 5}


@pytest.mark.parametrize(
    "params", [{"limit": 0}, {"limit": 501}, {"offset": -1}, {"limit": "many"}]
)
def test_segments_rejects_bad_pagination(api: Api, alice: uuid.UUID, params: dict) -> None:
    doc = upload(api, user_headers(alice)).json()
    response = api.client.get(
        f"{DOCUMENTS}/{doc['id']}/segments", headers=user_headers(alice), params=params
    )
    assert response.status_code == 422


def test_segments_of_other_users_document_are_404(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    doc = upload(api, user_headers(alice)).json()
    insert_segments(api, doc["id"], 3)
    url = f"{DOCUMENTS}/{doc['id']}/segments"
    assert api.client.get(url, headers=user_headers(bob)).status_code == 404
    missing = f"{DOCUMENTS}/{uuid.uuid4()}/segments"
    assert api.client.get(missing, headers=user_headers(alice)).status_code == 404


def test_segments_of_document_without_segments(api: Api, alice: uuid.UUID) -> None:
    doc = register_url(api, user_headers(alice), "https://example.com/empty").json()
    response = api.client.get(f"{DOCUMENTS}/{doc['id']}/segments", headers=user_headers(alice))
    assert response.json() == {"items": [], "total": 0}


# --- 원본 파일 ---


def test_file_streams_original_pdf(api: Api, alice: uuid.UUID) -> None:
    data = PDF + b"x" * 3000  # 저장소가 여러 조각으로 나눠 읽는 크기
    doc = upload(api, user_headers(alice), data=data).json()
    response = api.client.get(f"{DOCUMENTS}/{doc['id']}/file", headers=user_headers(alice))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"] == "inline"
    assert response.content == data


def test_file_of_web_document_is_404(api: Api, alice: uuid.UUID) -> None:
    doc = register_url(api, user_headers(alice), "https://example.com/web").json()
    response = api.client.get(f"{DOCUMENTS}/{doc['id']}/file", headers=user_headers(alice))
    assert response.status_code == 404


def test_file_missing_from_storage_is_404(api: Api, alice: uuid.UUID) -> None:
    doc = upload(api, user_headers(alice)).json()
    (api.storage_dir / f"{alice}/{doc['id']}.pdf").unlink()
    response = api.client.get(f"{DOCUMENTS}/{doc['id']}/file", headers=user_headers(alice))
    assert response.status_code == 404


# --- 다른 사용자의 문서 ---


def other_user_requests(document_id: str) -> list[tuple[str, str, dict]]:
    base = f"{DOCUMENTS}/{document_id}"
    return [
        ("GET", base, {}),
        ("PATCH", base, {"json": {"title": "stolen"}}),
        ("DELETE", base, {}),
        ("GET", f"{base}/segments", {}),
        ("GET", f"{base}/file", {}),
        ("GET", f"{base}/reading-position", {}),
        ("POST", f"{base}/process", {}),
        ("POST", "/api/v1/reading-sessions", {"json": {"document_id": document_id}}),
    ]


def test_other_users_document_is_404_and_untouched(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    created = upload(api, user_headers(alice), title="Mine").json()
    insert_segments(api, created["id"], 1)
    doc = api.client.get(f"{DOCUMENTS}/{created['id']}", headers=user_headers(alice)).json()

    for method, url, kwargs in other_user_requests(doc["id"]):
        response = api.client.request(method, url, headers=user_headers(bob), **kwargs)
        assert response.status_code == 404, (method, url)
        assert response.json() == {"detail": "문서를 찾을 수 없다"}, (method, url)

    assert api.client.get(DOCUMENTS, headers=user_headers(bob)).json() == []
    after = api.client.get(f"{DOCUMENTS}/{doc['id']}", headers=user_headers(alice)).json()
    assert after == doc
    assert stored_files(api) == [f"{alice}/{doc['id']}.pdf"]
    with psycopg.connect(api.dsn) as conn:
        assert conn.execute("SELECT count(*) FROM reading_sessions").fetchone()[0] == 0


def test_unknown_document_is_404(api: Api, alice: uuid.UUID) -> None:
    for method, url, kwargs in other_user_requests(str(uuid.uuid4())):
        response = api.client.request(method, url, headers=user_headers(alice), **kwargs)
        assert response.status_code == 404, (method, url)


def test_invalid_document_id_is_422(api: Api, alice: uuid.UUID) -> None:
    response = api.client.get(f"{DOCUMENTS}/not-a-uuid", headers=user_headers(alice))
    assert response.status_code == 422


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", ""),
        ("GET", "/{id}"),
        ("PATCH", "/{id}"),
        ("DELETE", "/{id}"),
        ("GET", "/{id}/segments"),
        ("GET", "/{id}/file"),
        ("GET", "/{id}/reading-position"),
        ("POST", "/{id}/process"),
    ],
)
def test_document_endpoints_require_auth(api: Api, method: str, path: str) -> None:
    url = DOCUMENTS + path.format(id=uuid.uuid4())
    assert api.client.request(method, url).status_code == 401
