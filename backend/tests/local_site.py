"""루프백(127.0.0.1)에서 도는 테스트용 웹 서버.

테스트는 외부 사이트에 요청하지 않고 이 서버로 웹 문서 처리(가져오기·robots.txt·추출)를 실제로
실행한다. 경로(쿼리 포함)마다 응답을 routes에 등록하고, 받은 요청(경로와 헤더)은 requests에 남는다.
등록하지 않은 경로는 404다.
"""

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType

HTML = "text/html; charset=utf-8"

ARTICLE_TITLE = "Reading in the Original"
ARTICLE_AUTHOR = "Ada Lovelace"
ARTICLE_DATE = "2024-03-15"
ARTICLE_PARAGRAPHS = [
    "Reading a book in its original language is one of the most rewarding ways to learn. "
    "You meet the author's own words, rhythms, and idioms instead of a translator's choices.",
    "Many readers start with short articles. Over time they move on to essays and novels, "
    "keeping a notebook of new words and the sentences in which they appeared.",
    "This practice turns reading into a habit. The habit, repeated every day, slowly builds "
    "the vocabulary that textbooks alone rarely provide.",
]
ARTICLE_HTML = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>{ARTICLE_TITLE} | Local Test Site</title>
<meta name="author" content="{ARTICLE_AUTHOR}">
<meta property="og:title" content="{ARTICLE_TITLE}">
<meta property="article:published_time" content="{ARTICLE_DATE}T09:00:00Z">
</head><body>
<nav><a href="/">Home</a> <a href="/about">About</a></nav>
<article><h1>{ARTICLE_TITLE}</h1>
{"".join(f"<p>{p}</p>" for p in ARTICLE_PARAGRAPHS)}
</article>
<footer>Copyright 2024 Local Test Site. All rights reserved.</footer>
</body></html>"""

Handler = Callable[[BaseHTTPRequestHandler], None]


@dataclass
class Received:
    path: str
    headers: dict[str, str]


def respond(
    body: bytes | str = ARTICLE_HTML,
    *,
    status: int = 200,
    content_type: str | None = HTML,
    headers: dict[str, str] | None = None,
) -> Handler:
    data = body.encode() if isinstance(body, str) else body

    def handle(request: BaseHTTPRequestHandler) -> None:
        request.send_response(status)
        if content_type is not None:
            request.send_header("Content-Type", content_type)
        request.send_header("Content-Length", str(len(data)))
        for name, value in (headers or {}).items():
            request.send_header(name, value)
        request.end_headers()
        request.wfile.write(data)

    return handle


def redirect_to(location: str, status: int = 302) -> Handler:
    return respond(b"", status=status, content_type=None, headers={"Location": location})


def wait_then(event: threading.Event, then: Handler) -> Handler:
    """event가 설정될 때까지(최대 10초) 응답을 미룬다."""

    def handle(request: BaseHTTPRequestHandler) -> None:
        event.wait(timeout=10)
        then(request)

    return handle


def drip(stop: threading.Event, interval: float) -> Handler:
    """헤더를 보낸 뒤 본문을 interval초마다 1바이트씩 끝없이 보낸다(stop이 설정될 때까지)."""

    def handle(request: BaseHTTPRequestHandler) -> None:
        request.send_response(200)
        request.send_header("Content-Type", HTML)
        request.end_headers()
        while not stop.wait(interval):
            request.wfile.write(b" ")
            request.wfile.flush()

    return handle


def drip_headers(stop: threading.Event, interval: float) -> Handler:
    """상태줄과 헤더를 interval초마다 1바이트씩 보낸다(헤더 단계 slowloris)."""

    def handle(request: BaseHTTPRequestHandler) -> None:
        head = b"HTTP/1.0 200 OK\r\nContent-Type: text/html\r\n" + b"X-Pad: " + b"a" * 10_000
        for byte in head:
            if stop.wait(interval):
                return
            request.wfile.write(bytes([byte]))
            request.wfile.flush()

    return handle


def stream_bytes(size: int, *, declare_length: bool) -> Handler:
    """size바이트 HTML을 64KiB씩 보낸다.

    declare_length=False면 Content-Length 없이 보내고 연결을 닫아 끝낸다.
    """

    def handle(request: BaseHTTPRequestHandler) -> None:
        request.send_response(200)
        request.send_header("Content-Type", HTML)
        if declare_length:
            request.send_header("Content-Length", str(size))
        request.end_headers()
        chunk = b"<p>" + b"x" * (64 * 1024 - 7) + b"</p>\n"
        sent = 0
        while sent < size:
            piece = chunk[: size - sent]
            request.wfile.write(piece)
            sent += len(piece)

    return handle


class LocalSite:
    def __init__(self) -> None:
        self.routes: dict[str, Handler] = {}
        self.requests: list[Received] = []
        # 느린 응답(drip 등)을 서버 종료 때 끝내기 위한 신호
        self.stop = threading.Event()
        site = self

        class RequestHandler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                site.requests.append(Received(self.path, dict(self.headers)))
                handler = site.routes.get(self.path) or respond(
                    b"not found", status=404, content_type="text/plain"
                )
                try:
                    handler(self)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # 클라이언트가 타임아웃·크기 초과로 먼저 끊었다.

            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), RequestHandler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        self._thread = threading.Thread(target=self.server.serve_forever, args=(0.05,), daemon=True)

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def paths(self) -> list[str]:
        return [received.path for received in self.requests]

    def wait_for_request(self, path: str, timeout: float = 5.0) -> None:
        deadline = time.monotonic() + timeout
        while path not in self.paths():
            if time.monotonic() > deadline:
                raise AssertionError(f"{path} 요청이 오지 않았다: {self.paths()}")
            time.sleep(0.01)

    def __enter__(self) -> "LocalSite":
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.stop.set()
        self.server.shutdown()
        self.server.server_close()
