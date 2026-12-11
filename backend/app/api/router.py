from typing import Annotated

from fastapi import APIRouter, Depends

from app.auth import CurrentUser, get_current_user

api_router = APIRouter()


@api_router.get("/me")
def read_me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> CurrentUser:
    return user
