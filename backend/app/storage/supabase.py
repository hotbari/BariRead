from collections.abc import Iterator
from urllib.parse import quote

import httpx

from app.storage import StorageObjectNotFound


class SupabaseStorage:
    """Supabase Storage REST API(`{SUPABASE_URL}/storage/v1`)로 비공개 버킷에 저장한다.

    서비스 롤 키로 호출하므로 Storage RLS를 우회한다. 사용자별 분리는 키의 `{user_id}/` 접두사와
    API 계층의 user_id 필터가 맡는다.
    """

    def __init__(
        self,
        *,
        url: str,
        service_role_key: str,
        bucket: str,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.bucket = bucket
        # transport는 테스트에서 HTTP를 모킹할 때만 넘긴다.
        self.client = httpx.Client(
            base_url=f"{url.rstrip('/')}/storage/v1",
            headers={"apikey": service_role_key, "Authorization": f"Bearer {service_role_key}"},
            timeout=httpx.Timeout(30.0),
            transport=transport,
        )

    def _object_path(self, key: str) -> str:
        return f"/object/{quote(self.bucket, safe='')}/{quote(key)}"

    def save(self, key: str, data: bytes, content_type: str) -> None:
        response = self.client.post(
            self._object_path(key),
            content=data,
            headers={"Content-Type": content_type, "x-upsert": "true"},
        )
        response.raise_for_status()

    def open(self, key: str) -> Iterator[bytes]:
        response = self.client.send(
            self.client.build_request("GET", self._object_path(key)), stream=True
        )
        if _is_not_found(response):
            response.close()
            raise StorageObjectNotFound(key)
        if response.is_error:
            response.close()
            response.raise_for_status()
        return self._iter_and_close(response)

    @staticmethod
    def _iter_and_close(response: httpx.Response) -> Iterator[bytes]:
        try:
            yield from response.iter_bytes()
        finally:
            response.close()

    def delete(self, key: str) -> None:
        # 여러 객체 삭제 API. 없는 키는 결과 목록에서 빠질 뿐 에러가 아니다.
        response = self.client.request(
            "DELETE", f"/object/{quote(self.bucket, safe='')}", json={"prefixes": [key]}
        )
        response.raise_for_status()


def _is_not_found(response: httpx.Response) -> bool:
    if response.status_code == 404:
        return True
    # Storage API 버전에 따라 없는 객체를 HTTP 400 + 본문 statusCode "404"로 알린다.
    if response.status_code == 400:
        response.read()
        try:
            body = response.json()
        except ValueError:
            return False
        return isinstance(body, dict) and str(body.get("statusCode")) == "404"
    return False
