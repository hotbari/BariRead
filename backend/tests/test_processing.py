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


def test_failed_reprocess_keeps_last_successful_result(
    web_api: Api, site: LocalSite, alice: uuid.UUID
) -> None:
    # 웹 페이지가 사라져 재처리가 실패해도 이미 추출한 본문을 잃지 않는다.
    headers = user_headers(alice)
    site.routes["/article"] = respond()
    doc_id = register_url(web_api, headers, site.url("/article")).json()["id"]
    before = get_segments(web_api, headers, doc_id)
    content_before = stored_contents(web_api, doc_id)

    site.routes["/article"] = respond("gone", status=404)
    assert reprocess(web_api, headers, doc_id).status_code == 202
    doc = get_document(web_api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "FETCH_HTTP_ERROR")
    assert get_segments(web_api, headers, doc_id) == before
    assert stored_contents(web_api, doc_id) == content_before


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
    before = get_segments(api, headers, doc_id)
    assert reprocess(api, headers, doc_id).status_code == 202
    doc = get_document(api, headers, doc_id)
    assert (doc["status"], doc["failure_code"]) == ("FAILED", "INTERNAL_ERROR")
    # 새 결과 일부가 남거나 옛 결과와 섞이지 않고, 지난 결과가 그대로 있다.
    assert get_segments(api, headers, doc_id) == before
    assert [s["original_text"] for s in before] == [p for page in pdfs.SAMPLE_PAGES for p in page]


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


def test_processing_start_time_is_refreshed_when_job_starts(api: Api, alice: uuid.UUID) -> None:
    # 재처리는 요청에서 잡은 뒤 차례를 기다린다. 기다린 시간으로 멈춘 처리로 오인하지 않도록 실제로
    # 시작할 때 processing_started_at을 다시 적는다.
    headers = user_headers(alice)
    doc_id = uuid.UUID(upload(api, headers, data=pdfs.text_pdf()).json()["id"])
    engine = api.app.state.engine
    with Session(engine) as session:
        claim = processing.claim_document(
            session, doc_id, stale_after_seconds=api.settings.processing_stale_seconds
        )
    assert claim is not None
    with Session(engine) as session:
        started = processing._start(session, claim)
    assert started is not None and started.started_at > claim.started_at
    # 다시 적은 뒤에는 처음 잡은 시각으로는 결과를 저장하지 못한다(다른 처리로 본다).
    processing.run_claimed(engine, api.app.state.storage, api.settings, claim)
    assert get_document(api, headers, str(doc_id))["status"] == "PROCESSING"
    processing.run_claimed(engine, api.app.state.storage, api.settings, started)
    assert get_document(api, headers, str(doc_id))["status"] == "READY"


def test_pending_documents_per_user_are_capped(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(processing_max_pending_per_user=2)
    headers = user_headers(alice)
    first = upload(api, headers, data=pdfs.text_pdf(title="a")).json()["id"]
    second = upload(api, headers, data=pdfs.text_pdf(title="b")).json()["id"]
    done = upload(api, headers, data=pdfs.text_pdf(title="c")).json()["id"]
    # 처리가 끝나지 않은 문서 두 개(서버 재시작 등으로 UPLOADED·PROCESSING에 남은 상황)
    run_sql(api, "UPDATE documents SET status = 'UPLOADED' WHERE id = %s", (first,))
    run_sql(
        api,
        "UPDATE documents SET status = 'PROCESSING', processing_started_at = now() - "
        "interval '1 hour' WHERE id = %s",
        (second,),
    )

    response = register_url(api, headers, "https://example.com/more")
    assert response.status_code == 429
    assert reprocess(api, headers, done).status_code == 429
    # 이미 미완료인 문서를 다시 처리하는 것은 수를 늘리지 않으므로 받는다.
    assert reprocess(api, headers, first).status_code == 202
    assert reprocess(api, headers, second).status_code == 202
    # 처리가 끝나면 다시 등록할 수 있고, 다른 사용자는 영향을 받지 않는다.
    assert register_url(api, headers, "https://example.com/more").status_code == 201
    assert register_url(api, user_headers(uuid.uuid4()), "https://example.com/x").status_code == 201


def test_pending_cap_check_is_serialized_per_user(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    # 세기와 넣기 사이에 같은 사용자의 다른 요청이 끼어들지 못한다(users 행 잠금).
    api = make_api(processing_max_pending_per_user=1)
    headers = user_headers(alice)
    assert api.client.get(DOCUMENTS, headers=headers).status_code == 200  # users 행 생성
    result: dict[str, int] = {}
    with psycopg.connect(api.dsn) as other:
        other.execute("SELECT 1 FROM users WHERE id = %s FOR UPDATE", (alice,))

        def register() -> None:
            result["status"] = register_url(api, headers, "https://example.com/late").status_code

        thread = threading.Thread(target=register)
        thread.start()
        time.sleep(0.3)
        assert thread.is_alive(), "잠금을 기다리지 않고 세었다"
        # 잠금을 쥔 쪽(동시 요청 역할)이 먼저 미완료 문서를 넣고 커밋한다.
        other.execute(
            "INSERT INTO documents (user_id, title, document_type, status) "
            "VALUES (%s, 'first', 'WEB', 'UPLOADED')",
            (alice,),
        )
        other.commit()
    thread.join(timeout=10)
    assert result["status"] == 429


def test_author_changed_by_user_is_not_overwritten(api: Api, alice: uuid.UUID) -> None:
    headers = user_headers(alice)
    doc_id = upload(api, headers, data=pdfs.text_pdf()).json()["id"]
    assert get_document(api, headers, doc_id)["author"] == pdfs.SAMPLE_AUTHOR
    # 사용자가 작성자를 지운 뒤 재처리해도 메타데이터로 다시 채우지 않는다.
    api.client.patch(f"{DOCUMENTS}/{doc_id}", headers=headers, json={"author": None})
    assert reprocess(api, headers, doc_id).status_code == 202
    assert get_document(api, headers, doc_id)["author"] is None


def test_slow_processing_does_not_block_api_or_hold_connections(
    make_api: Callable[..., Api], site: LocalSite, alice: uuid.UUID
) -> None:
    # 느린 글 20개를 등록해도 다른 요청이 막히지 않고, 처리는 PROCESSING_CONCURRENCY개씩만 돈다.
    api = make_api(
        fetch_allow_private_hosts=True,
        fetch_timeout_seconds=10,
        processing_max_pending_per_user=100,
    )
    assert api.settings.processing_concurrency == 4
    release = threading.Event()
    count = 20
    for i in range(count):
        site.routes[f"/slow/{i}"] = wait_then(release, respond())
    headers = user_headers(alice)
    try:
        with live_server(api.app) as base, httpx.Client(base_url=base, timeout=5) as client:
            ids = []
            for i in range(count):
                created = client.post(
                    DOCUMENTS, headers=headers, json={"url": site.url(f"/slow/{i}")}
                )
                assert created.status_code == 201
                ids.append(created.json()["id"])

            deadline = time.monotonic() + 5
            while len([p for p in site.paths() if p.startswith("/slow/")]) < 4:
                assert time.monotonic() < deadline
                time.sleep(0.01)
            time.sleep(0.3)
            assert len([p for p in site.paths() if p.startswith("/slow/")]) == 4

            started = time.monotonic()
            other = client.get(DOCUMENTS, headers=user_headers(uuid.uuid4()))
            assert other.status_code == 200
            assert time.monotonic() - started < 1
            # 요청 세션이 트랜잭션을 연 채(커넥션을 쥔 채) 남지 않는다.
            with psycopg.connect(api.dsn) as conn:
                idle = conn.execute(
                    "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                    "AND state = 'idle in transaction' AND pid <> pg_backend_pid()"
                ).fetchone()[0]
            assert idle == 0

            release.set()
            deadline = time.monotonic() + 15
            for doc_id in ids:
                while client.get(f"{DOCUMENTS}/{doc_id}", headers=headers).json()["status"] in (
                    "UPLOADED",
                    "PROCESSING",
                ):
                    assert time.monotonic() < deadline, "처리가 끝나지 않았다"
                    time.sleep(0.02)
    finally:
        release.set()
    assert {get_document(api, headers, i)["status"] for i in ids} == {"READY"}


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
