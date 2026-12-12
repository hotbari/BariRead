from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from pydantic import BaseModel

from app.ai.gate import AIGate
from app.ai.provider import AIProvider
from app.storage import Storage


class ErrorDetail(BaseModel):
    detail: str


# 없는 리소스와 다른 사용자의 리소스를 구분하지 않고 404로 돌려준다.
NOT_FOUND: dict[int | str, dict[str, Any]] = {
    404: {"model": ErrorDetail, "description": "없거나 다른 사용자의 리소스"}
}


def get_storage(request: Request) -> Storage:
    """create_app이 설정대로 만들어 둔 저장소 어댑터."""
    return request.app.state.storage


def get_ai_provider(request: Request) -> AIProvider:
    """create_app이 설정(AI_PROVIDER)대로 만들어 둔 AI 공급자."""
    return request.app.state.ai_provider


def get_ai_gate(request: Request) -> AIGate:
    """create_app이 만든 프로세스 단위 동시 AI 호출 상한."""
    return request.app.state.ai_gate


def get_now() -> datetime:
    """요청 처리 시각(UTC). 복습 일정 계산에 쓴다. 테스트는 dependency_overrides로 고정한다."""
    return datetime.now(UTC)
