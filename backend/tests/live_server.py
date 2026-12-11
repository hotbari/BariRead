"""앱을 실제 HTTP 서버(uvicorn)로 띄운다.

TestClient는 응답 뒤의 백그라운드 작업까지 끝나야 돌아오므로, 등록 요청이 처리를 기다리지 않고
돌아오는지와 요청 본문을 받는 도중의 동작은 실제 서버로 확인한다.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import uvicorn
from fastapi import FastAPI


@contextmanager
def live_server(app: FastAPI) -> Iterator[str]:
    """app을 127.0.0.1의 빈 포트에서 띄우고 기본 URL을 돌려준다."""
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn이 시작되지 않았다")
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
