from typing import Any

from fastapi import Request
from pydantic import BaseModel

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
