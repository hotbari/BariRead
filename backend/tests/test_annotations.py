"""하이라이트·메모(annotations) API를 실제 Postgres로 검증한다."""

import json
import uuid
from collections.abc import Callable
from typing import Any

import psycopg
import pytest

from scripts.export_openapi import SNAPSHOT_FILE
from tests.conftest import Api
from tests.test_ai_api import PARAGRAPHS, make_document, selection
from tests.tokens import user_headers

ANNOTATIONS = "/api/v1/annotations"


@pytest.fixture
def alice() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def bob() -> uuid.UUID:
    return uuid.uuid4()


def create(api: Api, user: uuid.UUID, body: dict[str, Any], status: int | None = None) -> Any:
    response = api.client.post(ANNOTATIONS, headers=user_headers(user), json=body)
    if status is not None:
        assert response.status_code == status, response.text
    return response


def annotation_count(api: Api, document_id: str) -> int:
    with psycopg.connect(api.dsn) as conn:
        row = conn.execute(
            "SELECT count(*) FROM annotations WHERE document_id = %s", (document_id,)
        ).fetchone()
    assert row is not None
    return row[0]


def listed(api: Api, user: uuid.UUID, **params: Any) -> dict[str, Any]:
    response = api.client.get(ANNOTATIONS, headers=user_headers(user), params=params)
    assert response.status_code == 200, response.text
    return response.json()


# --- c1: 저장·조회·수정·삭제, 문서별 목록, 문서 삭제 시 정리, 타인 404 --------------------------


def test_create_stores_highlight_and_note_with_position(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[1], PARAGRAPHS[1], "swollen by morning")
    highlight = create(api, alice, body, 201).json()

    assert highlight["document_id"] == document_id
    assert highlight["segment_id"] == segments[1]
    assert highlight["selected_text"] == "swollen by morning"
    start = PARAGRAPHS[1].index("swollen")
    assert (highlight["start_offset"], highlight["end_offset"]) == (start, start + 18)
    # 색상을 보내지 않으면 YELLOW, 메모가 없으면 HIGHLIGHT
    assert (highlight["color"], highlight["note"]) == ("YELLOW", None)
    assert highlight["annotation_type"] == "HIGHLIGHT"

    noted = create(api, alice, {**body, "color": "BLUE", "note": "홍수 장면"}, 201).json()
    assert (noted["color"], noted["note"], noted["annotation_type"]) == (
        "BLUE",
        "홍수 장면",
        "NOTE",
    )

    fetched = api.client.get(f"{ANNOTATIONS}/{noted['id']}", headers=user_headers(alice))
    assert fetched.status_code == 200
    assert fetched.json() == noted
    # 같은 위치(겹침)도 병합하지 않고 따로 저장한다.
    assert annotation_count(api, document_id) == 2


def test_blank_note_is_stored_as_no_note(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[0], PARAGRAPHS[0], "storm", note="  \n ")
    result = create(api, alice, body, 201).json()
    assert (result["note"], result["annotation_type"]) == (None, "HIGHLIGHT")


def test_list_by_document_is_in_reading_order_and_paged(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    document_id, segments = make_document(api, alice)
    other_id, other_segments = make_document(api, alice)
    # 읽는 순서와 다르게 만든다.
    picks = [(2, "water"), (1, "Farmers"), (0, "dusk"), (1, "river"), (0, "storm")]
    for index, word in picks:
        create(api, alice, selection(document_id, segments[index], PARAGRAPHS[index], word), 201)
    create(api, alice, selection(other_id, other_segments[0], PARAGRAPHS[0], "rained"), 201)
    bob_document, bob_segments = make_document(api, bob)
    create(api, bob, selection(bob_document, bob_segments[0], PARAGRAPHS[0], "storm"), 201)

    page = listed(api, alice, document_id=document_id)
    assert page["total"] == 5
    assert [a["selected_text"] for a in page["items"]] == [
        "storm",
        "dusk",
        "river",
        "Farmers",
        "water",
    ]
    second = listed(api, alice, document_id=document_id, limit=2, offset=2)
    assert (second["total"], [a["selected_text"] for a in second["items"]]) == (
        5,
        ["river", "Farmers"],
    )

    beyond = listed(api, alice, document_id=document_id, offset=10)
    assert beyond == {"items": [], "total": 5}

    # 문서를 지정하지 않으면 본인 전체를 최근 저장순으로
    everything = listed(api, alice)
    assert everything["total"] == 6
    assert everything["items"][0]["selected_text"] == "rained"
    assert {a["document_id"] for a in everything["items"]} == {document_id, other_id}

    bad = api.client.get(ANNOTATIONS, headers=user_headers(alice), params={"limit": 501})
    assert bad.status_code == 422


def test_update_changes_only_sent_fields(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[0], PARAGRAPHS[0], "storm", color="GREEN")
    created = create(api, alice, body, 201).json()
    url = f"{ANNOTATIONS}/{created['id']}"
    headers = user_headers(alice)

    noted = api.client.patch(url, headers=headers, json={"note": "첫 문장"})
    assert noted.status_code == 200
    assert (noted.json()["color"], noted.json()["note"]) == ("GREEN", "첫 문장")
    assert noted.json()["annotation_type"] == "NOTE"

    recolored = api.client.patch(url, headers=headers, json={"color": "PINK"}).json()
    assert (recolored["color"], recolored["note"]) == ("PINK", "첫 문장")

    unchanged = api.client.patch(url, headers=headers, json={}).json()
    assert unchanged == recolored

    cleared = api.client.patch(url, headers=headers, json={"note": None}).json()
    assert (cleared["note"], cleared["annotation_type"]) == (None, "HIGHLIGHT")
    # 위치·선택 원문은 바꾸지 않는다(보내도 무시).
    moved = api.client.patch(url, headers=headers, json={"selected_text": "dusk"}).json()
    assert moved["selected_text"] == "storm"

    for invalid in ({"color": None}, {"color": "RED"}, {"color": "yellow"}, {"note": "a\x00b"}):
        assert api.client.patch(url, headers=headers, json=invalid).status_code == 422
    assert api.client.get(url, headers=headers).json() == moved


def test_delete_removes_one_annotation(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    first = create(api, alice, selection(document_id, segments[0], PARAGRAPHS[0], "storm"), 201)
    create(api, alice, selection(document_id, segments[0], PARAGRAPHS[0], "dusk"), 201)
    url = f"{ANNOTATIONS}/{first.json()['id']}"

    assert api.client.delete(url, headers=user_headers(alice)).status_code == 204
    assert api.client.get(url, headers=user_headers(alice)).status_code == 404
    assert api.client.delete(url, headers=user_headers(alice)).status_code == 404
    assert [a["selected_text"] for a in listed(api, alice, document_id=document_id)["items"]] == [
        "dusk"
    ]


def test_deleting_document_removes_its_annotations(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    kept_id, kept_segments = make_document(api, alice)
    create(api, alice, selection(document_id, segments[0], PARAGRAPHS[0], "storm"), 201)
    create(api, alice, selection(kept_id, kept_segments[0], PARAGRAPHS[0], "storm"), 201)

    response = api.client.delete(f"/api/v1/documents/{document_id}", headers=user_headers(alice))
    assert response.status_code == 204
    assert annotation_count(api, document_id) == 0
    assert [a["document_id"] for a in listed(api, alice)["items"]] == [kept_id]


def test_annotation_survives_segment_replacement(api: Api, alice: uuid.UUID) -> None:
    # 재처리는 세그먼트를 지우고 다시 만든다. 주석은 segment_id만 null이 되고 목록 끝에 남는다.
    document_id, segments = make_document(api, alice)
    lost = create(api, alice, selection(document_id, segments[0], PARAGRAPHS[0], "storm"), 201)
    create(api, alice, selection(document_id, segments[2], PARAGRAPHS[2], "water"), 201)
    with psycopg.connect(api.dsn, autocommit=True) as conn:
        conn.execute("DELETE FROM document_segments WHERE id = %s", (segments[0],))

    items = listed(api, alice, document_id=document_id)["items"]
    assert [a["selected_text"] for a in items] == ["water", "storm"]
    assert items[1]["id"] == lost.json()["id"]
    assert items[1]["segment_id"] is None


def test_other_users_documents_and_annotations_are_404(
    api: Api, alice: uuid.UUID, bob: uuid.UUID
) -> None:
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[0], PARAGRAPHS[0], "storm")
    created = create(api, alice, body, 201).json()
    url = f"{ANNOTATIONS}/{created['id']}"
    bob_headers = user_headers(bob)

    assert api.client.get(url, headers=bob_headers).status_code == 404
    assert api.client.patch(url, headers=bob_headers, json={"color": "PINK"}).status_code == 404
    assert api.client.delete(url, headers=bob_headers).status_code == 404
    assert create(api, bob, body).status_code == 404
    other = api.client.get(ANNOTATIONS, headers=bob_headers, params={"document_id": document_id})
    assert other.status_code == 404
    assert listed(api, bob) == {"items": [], "total": 0}
    # 바뀌거나 지워진 것이 없다.
    assert api.client.get(url, headers=user_headers(alice)).json() == created
    assert annotation_count(api, document_id) == 1

    # 없는 문서·주석과 다른 문서의 세그먼트도 같은 404
    missing = api.client.get(f"{ANNOTATIONS}/{uuid.uuid4()}", headers=user_headers(alice))
    assert missing.status_code == 404
    unknown = {"document_id": str(uuid.uuid4())}
    assert (
        api.client.get(ANNOTATIONS, headers=user_headers(alice), params=unknown).status_code == 404
    )
    other_id, _ = make_document(api, alice)
    assert create(api, alice, {**body, "document_id": other_id}).status_code == 404


def test_requires_authentication(api: Api) -> None:
    for method, path in [
        ("post", ANNOTATIONS),
        ("get", ANNOTATIONS),
        ("get", f"{ANNOTATIONS}/{uuid.uuid4()}"),
        ("patch", f"{ANNOTATIONS}/{uuid.uuid4()}"),
        ("delete", f"{ANNOTATIONS}/{uuid.uuid4()}"),
    ]:
        assert getattr(api.client, method)(path).status_code == 401


def test_openapi_snapshot_fixes_annotation_contract() -> None:
    # web(notes-ui)과의 계약: 경로·메서드·요청·응답 스키마가 스냅샷에 있다.
    snapshot = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    paths = snapshot["paths"]
    schemas = snapshot["components"]["schemas"]

    def body_ref(operation: dict[str, Any]) -> str:
        return operation["requestBody"]["content"]["application/json"]["schema"]["$ref"]

    def schema_ref(operation: dict[str, Any], status: str) -> str:
        return operation["responses"][status]["content"]["application/json"]["schema"]["$ref"]

    collection = paths["/api/v1/annotations"]
    assert body_ref(collection["post"]).endswith("/AnnotationCreate")
    assert schema_ref(collection["post"], "201").endswith("/AnnotationRead")
    assert {"404", "413", "422"} <= set(collection["post"]["responses"])
    assert schema_ref(collection["get"], "200").endswith("/AnnotationPage")
    assert {p["name"] for p in collection["get"]["parameters"]} == {
        "document_id",
        "limit",
        "offset",
    }
    item = paths["/api/v1/annotations/{annotation_id}"]
    assert schema_ref(item["get"], "200").endswith("/AnnotationRead")
    assert body_ref(item["patch"]).endswith("/AnnotationUpdate")
    assert schema_ref(item["patch"], "200").endswith("/AnnotationRead")
    assert {"404", "413", "422"} <= set(item["patch"]["responses"])
    assert {"204", "404"} <= set(item["delete"]["responses"])

    colors = ["YELLOW", "GREEN", "BLUE", "PINK"]
    create_fields = schemas["AnnotationCreate"]["properties"]
    assert set(create_fields) == {
        "document_id",
        "segment_id",
        "selected_text",
        "start_offset",
        "end_offset",
        "color",
        "note",
    }
    assert create_fields["color"] == {
        "type": "string",
        "enum": colors,
        "title": "Color",
        "description": "하이라이트 색상",
        "default": "YELLOW",
    }
    assert set(schemas["AnnotationUpdate"]["properties"]) == {"color", "note"}
    read = schemas["AnnotationRead"]["properties"]
    assert set(read) == {
        "id",
        "document_id",
        "segment_id",
        "annotation_type",
        "selected_text",
        "start_offset",
        "end_offset",
        "color",
        "note",
        "created_at",
    }
    assert read["annotation_type"]["enum"] == ["HIGHLIGHT", "NOTE"]
    assert "코드 포인트" in read["start_offset"]["description"]

    # 단어 메모 수정·문맥 단건 삭제(같은 계약)
    word = paths["/api/v1/vocabulary/{vocabulary_id}"]["patch"]
    assert body_ref(word).endswith("/VocabularyUpdate")
    assert schema_ref(word, "200").endswith("/VocabularyDetail")
    assert {"404", "413", "422"} <= set(word["responses"])
    assert schemas["VocabularyUpdate"]["required"] == ["note"]
    context = paths["/api/v1/vocabulary/{vocabulary_id}/contexts/{context_id}"]
    assert set(context) == {"delete"}
    assert {"204", "404"} <= set(context["delete"]["responses"])


# --- c3: 선택 원문·오프셋 검증(코드 포인트)과 길이 상한 -------------------------------------------

# BMP 밖 글자(🌊, 𝒳)가 있으면 코드 포인트 위치와 JavaScript(UTF-16) 위치가 다르다.
ASTRAL = "Waves 🌊 rose and 𝒳 marked the shore."


def test_offsets_are_code_points(api: Api, alice: uuid.UUID) -> None:
    document_id, [segment_id] = make_document(api, alice, [ASTRAL])
    body = selection(document_id, segment_id, ASTRAL, "marked the shore")
    assert body["start_offset"] == 19
    created = create(api, alice, body, 201).json()
    assert (created["start_offset"], created["end_offset"]) == (19, 35)
    # 이모지 자체도 코드 포인트 하나다.
    emoji = selection(document_id, segment_id, ASTRAL, "🌊")
    assert (emoji["start_offset"], emoji["end_offset"]) == (6, 7)
    create(api, alice, emoji, 201)

    # UTF-16 코드 단위로 센 위치(두 글자가 각각 2단위)는 원문과 맞지 않아 422
    utf16 = {**body, "start_offset": 21, "end_offset": 37}
    response = create(api, alice, utf16)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "selected_text"]
    assert annotation_count(api, document_id) == 2


@pytest.mark.parametrize(
    "change",
    [
        {"selected_text": "Storm"},  # 대소문자가 다름
        {"selected_text": "storm "},  # 위치보다 한 글자 많음
        {"start_offset": 5, "end_offset": 10},  # 위치가 한 칸 어긋남
        {"end_offset": 999},  # 세그먼트 길이를 넘음
        {"start_offset": 9, "end_offset": 9},  # 빈 범위
        {"start_offset": -1},
        {"selected_text": ""},
        {"selected_text": "st\x00rm"},
        {"color": "RED"},
    ],
)
def test_mismatched_or_invalid_selection_is_422(
    api: Api, alice: uuid.UUID, change: dict[str, Any]
) -> None:
    document_id, segments = make_document(api, alice)
    body = {**selection(document_id, segments[0], PARAGRAPHS[0], "storm"), **change}
    assert create(api, alice, body).status_code == 422
    assert annotation_count(api, document_id) == 0


def test_whitespace_only_selection_is_422(api: Api, alice: uuid.UUID) -> None:
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[0], PARAGRAPHS[0], " ")
    assert create(api, alice, body).status_code == 422
    assert annotation_count(api, document_id) == 0


@pytest.mark.parametrize(
    ("word", "note"),
    [
        ("The storm began", None),  # 선택 원문 15자 > 10
        ("storm", "x" * 21),  # 메모 21자 > 20
    ],
)
def test_longer_than_limit_is_413(
    make_api: Callable[..., Api], alice: uuid.UUID, word: str, note: str | None
) -> None:
    api = make_api(annotation_text_max_chars=10, annotation_note_max_chars=20)
    document_id, segments = make_document(api, alice)
    body = selection(document_id, segments[0], PARAGRAPHS[0], word, note=note)
    assert create(api, alice, body).status_code == 413
    assert annotation_count(api, document_id) == 0


def test_limits_accept_boundary_and_apply_to_update(
    make_api: Callable[..., Api], alice: uuid.UUID
) -> None:
    api = make_api(annotation_text_max_chars=10, annotation_note_max_chars=20)
    document_id, segments = make_document(api, alice)
    # 상한은 코드 포인트 수로 센다: 🌊는 한 글자
    astral_id, [astral_segment] = make_document(api, alice, [ASTRAL])
    create(api, alice, selection(astral_id, astral_segment, ASTRAL, "Waves 🌊 ro"), 201)
    body = selection(document_id, segments[0], PARAGRAPHS[0], "The storm ", note="x" * 20)
    created = create(api, alice, body, 201).json()

    url = f"{ANNOTATIONS}/{created['id']}"
    too_long = api.client.patch(url, headers=user_headers(alice), json={"note": "y" * 21})
    assert too_long.status_code == 413
    assert api.client.get(url, headers=user_headers(alice)).json()["note"] == "x" * 20
