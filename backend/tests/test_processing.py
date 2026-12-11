"""문서 처리(본문 추출)와 상태 전이를 실제 Postgres, 실제 PDF, 로컬 웹 서버로 검증한다.

TestClient는 응답을 돌려준 뒤 백그라운드 작업까지 마치고 돌아온다. 그래서 등록 응답의 status는
UPLOADED이고, 이어서 조회하면 처리가 끝난 상태(READY 또는 FAILED)다. 처리가 응답을 막지 않는지와
PROCESSING 상태는 실제 서버(tests/live_server.py)로 확인한다.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable

import httpx
import psycopg
import pytest
from sqlalchemy.orm import Session

from app.config import Settings
from app.extraction import SegmentDraft, SegmentedText
from app.main import create_app
from app.services import processing
from tests import pdfs
from tests.conftest import Api
from tests.live_server import live_server
from tests.local_site import (
    ARTICLE_AUTHOR,
    ARTICLE_DATE,
    ARTICLE_HTML,
    ARTICLE_PARAGRAPHS,
    ARTICLE_TITLE,
    LocalSite,
    redirect_to,
    respond,
    wait_then,
)
from tests.test_documents import DOCUMENTS, register_url, stored_files, upload
from tests.tokens import SECRET, user_headers


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


def get_document(api: Api, headers: dict[str, str], document_id: str) -> dict:
    response = api.client.get(f"{DOCUMENTS}/{document_id}", headers=headers)
    assert response.status_code == 200
    return response.json()


def get_segments(api: Api, headers: dict[str, str], document_id: str) -> list[dict]:
    response = api.client.get(
        f"{DOCUMENTS}/{document_id}/segments", headers=headers, params={"limit": 500}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == len(body["items"])
    return body["items"]


def stored_contents(api: Api, document_id: str) -> list[str]:
    with psycopg.connect(api.dsn) as conn:
        rows = conn.execute(
            "SELECT content FROM document_contents WHERE document_id = %s", (document_id,)
        ).fetchall()
    return [row[0] for row in rows]


def assert_offsets_match_content(api: Api, document_id: str, segments: list[dict]) -> None:
    [content] = stored_contents(api, document_id)
    for segment in segments:
        assert content[segment["start_offset"] : segment["end_offset"]] == segment["original_text"]


def run_sql(api: Api, sql: str, params: tuple) -> None:
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        conn.execute(sql, params)


def reprocess(api: Api, headers: dict[str, str], document_id: str) -> httpx.Response:
    return api.client.post(f"{DOCUMENTS}/{document_id}/process", headers=headers)


@pytest.fixture
def web_api(make_api: Callable[..., Api]) -> Api:
    """로컬 테스트 서버(루프백)를 가져올 수 있게 FETCH_ALLOW_PRIVATE_HOSTS를 켠 앱."""
    return make_api(fetch_allow_private_hosts=True, fetch_timeout_seconds=0.5)


# --- c1: PDF ---


def test_pdf_is_extracted_into_page_segments(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    data = pdfs.text_pdf()
    created = upload(api, headers, data=data, filename="paper.pdf")
    assert created.status_code == 201
    assert created.json()["status"] == "UPLOADED"
    assert created.json()["title"] == "paper"
    doc_id = created.json()["id"]

    doc = get_document(api, headers, doc_id)
    assert doc["status"] == "READY"
    assert (doc["failure_code"], doc["failure_message"]) == (None, None)
    # 제목·작성자를 지정하지 않았으므로 PDF 메타데이터로 채운다.
    assert (doc["title"], doc["author"]) == (pdfs.SAMPLE_TITLE, pdfs.SAMPLE_AUTHOR)
    assert doc["source_language"] is None
    assert doc["published_date"] is None

    segments = get_segments(api, headers, doc_id)
    assert [(s["segment_index"], s["page_number"], s["original_text"]) for s in segments] == [
        (0, 1, pdfs.SAMPLE_PAGES[0][0]),
        (1, 1, pdfs.SAMPLE_PAGES[0][1]),
        (2, 2, pdfs.SAMPLE_PAGES[1][0]),
    ]
    assert all(s["translation"] is None for s in segments)
    assert_offsets_match_content(api, doc_id, segments)
    assert (api.storage_dir / f"{alice}/{doc_id}.pdf").read_bytes() == data


def test_user_given_title_and_author_are_not_overwritten(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf(), title="My copy", author="Me").json()["id"]
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["title"], doc["author"]) == ("READY", "My copy", "Me")


def test_pdf_without_metadata_keeps_filename_title(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    data = pdfs.text_pdf(title="", author="")
    doc_id = upload(api, headers, data=data, filename="notes.pdf").json()["id"]
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["title"], doc["author"]) == ("READY", "notes", None)


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (pdfs.encrypted_pdf(), "PDF_ENCRYPTED"),
        (pdfs.image_only_pdf(), "PDF_NO_TEXT"),
        (pdfs.corrupted_pdf(), "PDF_INVALID"),
        (pdfs.empty_page_tree_pdf(), "PDF_INVALID"),
    ],
    ids=["encrypted", "image-only", "corrupted", "no-pages"],
)
def test_unreadable_pdf_fails_with_reason_and_keeps_file(
    api: Api, alice: uuid.UUID, data: bytes, code: str
) -> None:
    headers = user_headers(alice)
    created = upload(api, headers, data=data, filename="scan.pdf").json()
    assert created["status"] == "UPLOADED"

    doc = get_document(api, headers, created["id"])
    assert doc["status"] == "FAILED"
    assert doc["failure_code"] == code
    assert doc["failure_message"]
    assert doc["title"] == "scan"
    assert get_segments(api, headers, created["id"]) == []
    assert stored_contents(api, created["id"]) == []
    # 실패해도 원본 파일은 지우지 않는다(PRD 2.2).
    assert stored_files(api) == [f"{alice}/{created['id']}.pdf"]
    file = api.client.get(f"{DOCUMENTS}/{created['id']}/file", headers=headers)
    assert (file.status_code, file.content) == (200, data)


def test_missing_original_file_fails(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    (api.storage_dir / f"{alice}/{doc_id}.pdf").unlink()
    assert reprocess(api, headers, doc_id).status_code == 202
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "FILE_MISSING")


# --- c2: 웹 아티클 ---


def test_web_article_is_fetched_and_extracted(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    url = site.url("/article")
    created = register_url(web_api, headers, url).json()
    assert (created["status"], created["title"]) == ("UPLOADED", url)

    doc = get_document(web_api, headers, created["id"])
    assert doc["status"] == "READY"
    assert (doc["title"], doc["author"]) == (ARTICLE_TITLE, ARTICLE_AUTHOR)
    assert doc["published_date"] == ARTICLE_DATE

    segments = get_segments(web_api, headers, created["id"])
    assert [s["original_text"] for s in segments][-3:] == ARTICLE_PARAGRAPHS
    assert [s["segment_index"] for s in segments] == list(range(len(segments)))
    assert all(s["page_number"] is None for s in segments)
    assert_offsets_match_content(web_api, created["id"], segments)

    # robots.txt를 먼저 확인하고 이 서비스의 User-Agent로 요청했다.
    assert site.paths() == ["/robots.txt", "/article"]
    assert all(r.headers["User-Agent"].startswith("BariRead/") for r in site.requests)


def test_web_user_given_title_is_kept(web_api: Api, site: LocalSite, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article"), title="Saved").json()["id"]
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["title"], doc["author"]) == ("READY", "Saved", ARTICLE_AUTHOR)


def test_default_settings_block_local_server(api: Api, site: LocalSite, alice: uuid.UUID) -> None:
    # FETCH_ALLOW_PRIVATE_HOSTS를 켜지 않은 기본 설정: 루프백 주소는 가져오지 않는다.
    assert api.settings.fetch_allow_private_hosts is False
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    doc_id = register_url(api, headers, site.url("/article")).json()["id"]
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "URL_BLOCKED")
    assert site.requests == []


@pytest.mark.parametrize(
    "location",
    ["http://169.254.169.254/latest/meta-data/", "http://localhost:{port}/article"],
)
def test_redirect_to_internal_address_fails(
    api: Api, site: LocalSite, alice: uuid.UUID, public_test_server: None, location: str
) -> None:
    headers = user_headers(alice)
    site.routes["/start"] = redirect_to(location.format(port=site.port))
    site.routes["/article"] = respond()
    doc_id = register_url(api, headers, site.url("/start")).json()["id"]
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "URL_BLOCKED")
    assert site.paths() == ["/robots.txt", "/start"]


def test_robots_disallow_fails_with_access_policy_reason(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    headers = user_headers(alice)
    site.routes["/robots.txt"] = respond(
        "User-agent: BariRead\nDisallow: /\n", content_type="text/plain"
    )
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "ROBOTS_DISALLOWED")
    assert "robots.txt" in doc["failure_message"]
    assert site.paths() == ["/robots.txt"]


@pytest.mark.parametrize(
    ("route", "code"),
    [
        (lambda site: wait_then(site.stop, respond()), "FETCH_TIMEOUT"),
        (lambda site: respond("forbidden", status=403), "FETCH_HTTP_ERROR"),
        (lambda site: respond("gone", status=404), "FETCH_HTTP_ERROR"),
        (lambda site: respond("down", status=503), "FETCH_HTTP_ERROR"),
        (
            lambda site: respond(b"%PDF-1.7", content_type="application/pdf"),
            "UNSUPPORTED_CONTENT_TYPE",
        ),
        (lambda site: respond("<html><body></body></html>"), "WEB_NO_CONTENT"),
    ],
    ids=["timeout", "403", "404", "503", "pdf", "no-article"],
)
def test_unfetchable_article_fails_with_reason(
    web_api: Api, site: LocalSite, alice: uuid.UUID, route: Callable, code: str
) -> None:
    headers = user_headers(alice)
    site.routes["/article"] = route(site)
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", code)
    assert doc["failure_message"]
    assert get_segments(web_api, headers, doc_id) == []


def test_allow_private_hosts_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    def settings(**overrides: object) -> Settings:
        return Settings(_env_file=None, supabase_jwt_secret=SECRET, **overrides)  # type: ignore[arg-type]

    with caplog.at_level(logging.WARNING, logger="app.main"):
        create_app(settings())
        assert caplog.records == []
        create_app(settings(fetch_allow_private_hosts=True))
    assert len(caplog.records) == 1
    assert "FETCH_ALLOW_PRIVATE_HOSTS" in caplog.records[0].getMessage()


# --- c3: 비동기 처리와 상태 전이 ---


def test_registration_returns_before_processing_finishes(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    release = threading.Event()
    site.routes["/article"] = wait_then(release, respond())
    with (
        live_server(web_api.app) as base,
        httpx.Client(base_url=base, headers=user_headers(alice), timeout=5) as client,
    ):
        # 테스트 서버가 본문 응답을 붙잡고 있는 동안 등록 응답이 먼저 온다.
        created = client.post(DOCUMENTS, json={"url": site.url("/article")})
        assert created.status_code == 201
        assert created.json()["status"] == "UPLOADED"
        doc_url = f"{DOCUMENTS}/{created.json()['id']}"

        site.wait_for_request("/article")
        assert client.get(doc_url).json()["status"] == "PROCESSING"
        # 처리 중에는 재처리 요청이 409다.
        conflict = client.post(f"{doc_url}/process")
        assert conflict.status_code == 409
        assert conflict.json() == {"detail": "이미 처리 중인 문서다"}

        release.set()
        deadline = time.monotonic() + 10
        while (doc := client.get(doc_url).json())["status"] == "PROCESSING":
            assert time.monotonic() < deadline, "처리가 끝나지 않았다"
            time.sleep(0.02)
        assert doc["status"] == "READY"
        assert doc["title"] == ARTICLE_TITLE


def test_reprocess_replaces_segments(web_api: Api, site: LocalSite, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    before = get_segments(web_api, headers, doc_id)
    assert get_document(web_api, headers, doc_id)["status"] == "READY"

    new_paragraph = "A new closing paragraph replaces the old one after the article was edited."
    site.routes["/article"] = respond(ARTICLE_HTML.replace(ARTICLE_PARAGRAPHS[-1], new_paragraph))
    response = reprocess(web_api, headers, doc_id)
    assert response.status_code == 202
    assert response.json()["status"] == "PROCESSING"

    assert get_document(web_api, headers, doc_id)["status"] == "READY"
    after = get_segments(web_api, headers, doc_id)
    assert after[-1]["original_text"] == new_paragraph
    assert len(after) == len(before)
    assert {s["id"] for s in after}.isdisjoint({s["id"] for s in before})
    assert len(stored_contents(web_api, doc_id)) == 1
    assert_offsets_match_content(web_api, doc_id, after)


def test_reprocess_failed_document_after_cause_is_fixed(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    headers = user_headers(alice)
    site.routes["/robots.txt"] = respond("User-agent: *\nDisallow: /\n", content_type="text/plain")
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    assert get_document(web_api, headers, doc_id)["failure_code"] == "ROBOTS_DISALLOWED"

    site.routes["/robots.txt"] = respond("User-agent: *\nAllow: /\n", content_type="text/plain")
    assert reprocess(web_api, headers, doc_id).status_code == 202
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["failure_code"], doc["failure_message"]) == ("READY", None, None)


def test_failed_reprocess_removes_previous_segments(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    assert get_segments(web_api, headers, doc_id)

    site.routes["/article"] = respond("gone", status=404)
    assert reprocess(web_api, headers, doc_id).status_code == 202
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "FETCH_HTTP_ERROR")
    assert get_segments(web_api, headers, doc_id) == []
    assert stored_contents(web_api, doc_id) == []


def test_reprocess_conflict_and_stale_processing(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    run_sql(
        api,
        "UPDATE documents SET status = 'PROCESSING', processing_started_at = now() WHERE id = %s",
        (doc_id,),
    )
    response = reprocess(api, headers, doc_id)
    assert response.status_code == 409
    assert get_document(api, headers, doc_id)["status"] == "PROCESSING"

    # 서버 재시작 등으로 PROCESSING_STALE_SECONDS(기본 900초)보다 오래 멈춘 처리는 다시 처리한다.
    assert api.settings.processing_stale_seconds == 900
    run_sql(
        api,
        "UPDATE documents SET processing_started_at = now() - interval '16 minutes' WHERE id = %s",
        (doc_id,),
    )
    assert reprocess(api, headers, doc_id).status_code == 202
    assert get_document(api, headers, doc_id)["status"] == "READY"


def test_reprocess_unknown_document_is_404(api: Api, alice: uuid.UUID) -> None:
    response = reprocess(api, user_headers(alice), str(uuid.uuid4()))
    assert response.status_code == 404


def test_failed_save_leaves_no_partial_segments(
    api: Api, alice: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    assert len(get_segments(api, headers, doc_id)) == 3

    # 두 번째 세그먼트에서 저장이 실패하게 한다(segment_index 중복 → UNIQUE 위반).
    def broken_segments(paragraphs: list) -> SegmentedText:
        draft = SegmentDraft(0, 1, "new text", 0, 8)
        return SegmentedText(content="new text", segments=[draft, draft])

    monkeypatch.setattr(processing, "segment_paragraphs", broken_segments)
    assert reprocess(api, headers, doc_id).status_code == 202
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "INTERNAL_ERROR")
    # 새 결과 일부가 남거나 옛 결과와 섞이지 않는다.
    assert get_segments(api, headers, doc_id) == []
    assert stored_contents(api, doc_id) == []


def test_unexpected_error_fails_with_internal_error(
    api: Api, alice: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(data: bytes) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr(processing, "extract_pdf", explode)
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "INTERNAL_ERROR")
    assert "boom" not in doc["failure_message"]


def test_superseded_run_does_not_overwrite_newer_claim(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = uuid.UUID(upload(api, headers, data=pdfs.text_pdf()).json()["id"])
    engine, storage = api.app.state.engine, api.app.state.storage
    stale = api.settings.processing_stale_seconds

    with Session(engine) as session:
        first = processing.claim_document(session, doc_id, stale_after_seconds=stale)
        assert first is not None
        assert processing.claim_document(session, doc_id, stale_after_seconds=stale) is None
    # 첫 처리가 멈춘 채 오래 지나 다른 처리가 다시 잡았다.
    run_sql(
        api,
        "UPDATE documents SET processing_started_at = now() - interval '1 hour' WHERE id = %s",
        (doc_id,),
    )
    with Session(engine) as session:
        second = processing.claim_document(session, doc_id, stale_after_seconds=stale)
    assert second is not None

    # 뒤늦게 끝난 첫 처리의 결과는 버린다.
    processing.run_claimed(engine, storage, api.settings, first)
    assert get_document(api, headers, str(doc_id))["status"] == "PROCESSING"
    processing.run_claimed(engine, storage, api.settings, second)
    assert get_document(api, headers, str(doc_id))["status"] == "READY"


def test_registration_job_skips_document_already_processed(api: Api, alice: uuid.UUID) -> None:
    # 등록 직후 작업이 늦게 돌더라도, 재처리가 먼저 끝낸 문서를 다시 처리하지 않는다.
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    before = get_segments(api, headers, doc_id)
    processing.process_document(
        api.app.state.engine, api.app.state.storage, api.settings, uuid.UUID(doc_id)
    )
    assert get_segments(api, headers, doc_id) == before


def test_processing_deleted_document_is_ignored(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = uuid.UUID(upload(api, headers, data=pdfs.text_pdf()).json()["id"])
    engine = api.app.state.engine
    with Session(engine) as session:
        claim = processing.claim_document(
            session, doc_id, stale_after_seconds=api.settings.processing_stale_seconds
        )
    assert claim is not None
    assert api.client.delete(f"{DOCUMENTS}/{doc_id}", headers=headers).status_code == 204
    processing.run_claimed(engine, api.app.state.storage, api.settings, claim)
    assert stored_contents(api, str(doc_id)) == []
