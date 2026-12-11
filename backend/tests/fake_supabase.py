"""Supabase Storage REST API를 흉내 내는 httpx 모킹 transport. 실제 프로젝트에는 접속하지 않는다."""

import json

import httpx

from app.storage.supabase import SupabaseStorage

SUPABASE_URL = "https://project.supabase.test"
SERVICE_ROLE_KEY = "service-role-key"
BUCKET = "documents"
OBJECT_PREFIX = f"/storage/v1/object/{BUCKET}/"


class FakeSupabaseStorage:
    """버킷 하나를 메모리에 두고 업로드·다운로드·삭제 요청에 응답한다."""

    def __init__(self) -> None:
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.requests: list[httpx.Request] = []
        # 다음 요청 하나에 이 상태 코드로 실패한다.
        self.fail_next: int | None = None

    def client(self) -> SupabaseStorage:
        return SupabaseStorage(
            url=SUPABASE_URL,
            service_role_key=SERVICE_ROLE_KEY,
            bucket=BUCKET,
            transport=httpx.MockTransport(self.handle),
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.fail_next is not None:
            status, self.fail_next = self.fail_next, None
            return httpx.Response(status, json={"statusCode": str(status), "error": "failed"})
        if (
            request.headers.get("apikey") != SERVICE_ROLE_KEY
            or request.headers.get("authorization") != f"Bearer {SERVICE_ROLE_KEY}"
        ):
            return httpx.Response(401, json={"statusCode": "401", "error": "Unauthorized"})
        path = request.url.path
        if request.method == "POST" and path.startswith(OBJECT_PREFIX):
            key = path.removeprefix(OBJECT_PREFIX)
            self.objects[key] = (request.content, request.headers["content-type"])
            return httpx.Response(200, json={"Key": f"{BUCKET}/{key}"})
        if request.method == "GET" and path.startswith(OBJECT_PREFIX):
            key = path.removeprefix(OBJECT_PREFIX)
            if key not in self.objects:
                return httpx.Response(404, json={"statusCode": "404", "error": "not_found"})
            data, content_type = self.objects[key]
            return httpx.Response(200, content=data, headers={"content-type": content_type})
        if request.method == "DELETE" and path == f"/storage/v1/object/{BUCKET}":
            prefixes = json.loads(request.content)["prefixes"]
            deleted = [{"name": key} for key in prefixes if self.objects.pop(key, None)]
            return httpx.Response(200, json=deleted)
        return httpx.Response(400, json={"statusCode": "400", "error": "unexpected request"})
