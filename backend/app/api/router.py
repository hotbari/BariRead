from typing import Annotated

from fastapi import APIRouter, Depends

from app.api import (
    ai,
    annotations,
    documents,
    reading_sessions,
    stats,
    translations,
    vocabulary,
)
from app.auth import CurrentUser, get_current_user

api_router = APIRouter()
api_router.include_router(documents.router)
api_router.include_router(reading_sessions.router)
api_router.include_router(ai.router)
api_router.include_router(translations.router)
api_router.include_router(vocabulary.router)
api_router.include_router(vocabulary.reviews_router)
api_router.include_router(annotations.router)
api_router.include_router(stats.router)


@api_router.get("/me")
def read_me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    return user
