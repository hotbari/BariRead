"""backend/openapi.json(web과의 API 계약)이 앱의 실제 OpenAPI 스키마와 같은지 확인한다."""

import json

from app.main import create_app
from scripts.export_openapi import SNAPSHOT_FILE

UPDATE_HINT = "API가 바뀌었다. `uv run python scripts/export_openapi.py`로 openapi.json을 갱신한다."


def test_openapi_snapshot_matches_app() -> None:
    snapshot = json.loads(SNAPSHOT_FILE.read_text(encoding="utf-8"))
    assert create_app().openapi() == snapshot, UPDATE_HINT
