"""앱의 OpenAPI 스키마를 backend/openapi.json에 쓴다(web과의 API 계약 스냅샷).

API를 바꾼 뒤 `uv run python scripts/export_openapi.py`로 갱신해 함께 커밋한다.
tests/test_openapi.py가 이 파일과 앱의 실제 스키마가 다르면 실패한다.
"""

import json
import os
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
SNAPSHOT_FILE = BACKEND_DIR / "openapi.json"


def render_openapi() -> str:
    from app.main import create_app

    return json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    # 스키마는 설정 값과 무관하지만 앱을 만들려면 JWT Secret이 있어야 한다. .env가 없어도 돌게 둔다.
    os.environ.setdefault("SUPABASE_JWT_SECRET", "openapi-export-placeholder-secret-32+")
    # AI 키 없이도 앱을 만들 수 있게 가짜 공급자를 쓴다(스키마는 공급자와 무관하다).
    os.environ["AI_PROVIDER"] = "fake"
    sys.path.insert(0, str(BACKEND_DIR))
    SNAPSHOT_FILE.write_text(render_openapi(), encoding="utf-8", newline="\n")
    print(f"wrote {SNAPSHOT_FILE}")
