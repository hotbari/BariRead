"""원본 파일 저장소 어댑터.

객체 키는 `{user_id}/{document_id}.pdf`처럼 사용자 id로 시작해 사용자별로 나뉜다
(document_object_key).
구현은 로컬 디스크(LocalStorage, 기본)와 Supabase Storage(SupabaseStorage) 두 가지이며
STORAGE_BACKEND로 고른다.
"""

import uuid
from collections.abc import Iterator
from typing import Protocol

from app.config import Settings


class StorageObjectNotFound(Exception):
    """요청한 키의 객체가 저장소에 없다."""


class Storage(Protocol):
    def save(self, key: str, data: bytes, content_type: str) -> None:
        """키에 객체를 쓴다. 같은 키가 있으면 덮어쓴다."""
        ...

    def open(self, key: str) -> Iterator[bytes]:
        """객체를 조각으로 읽는 이터레이터. 없으면 호출 시점에 StorageObjectNotFound를 던진다."""
        ...

    def delete(self, key: str) -> None:
        """객체를 지운다. 없어도 에러가 아니다."""
        ...


def document_object_key(user_id: uuid.UUID, document_id: uuid.UUID) -> str:
    return f"{user_id}/{document_id}.pdf"


def create_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "supabase":
        from app.storage.supabase import SupabaseStorage

        return SupabaseStorage(
            url=settings.supabase_url,
            service_role_key=settings.supabase_service_role_key.get_secret_value(),
            bucket=settings.supabase_storage_bucket,
        )
    from app.storage.local import LocalStorage

    return LocalStorage(settings.storage_dir)
