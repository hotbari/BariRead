# syntax=docker/dockerfile:1
#
# BariRead API 서버 이미지.
#
# 빌드 컨텍스트는 backend/ 다. 프로젝트는 [build-system]이 없어 uv가 가상 프로젝트로
# 다루므로, 의존성만 .venv에 설치하고 소스는 작업 디렉터리에서 import 한다
# (CI의 `uv run pytest`와 같은 방식).
#
# 워커는 반드시 1개다. 동시 AI 호출 상한, BackgroundTasks 문서 처리, 전체 번역 작업이
# 모두 프로세스 메모리 안에 있다. 자세한 이유는 DEPLOY.md §1.

FROM python:3.12-slim-bookworm AS builder

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# 의존성 레이어를 소스와 분리해 캐시한다.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev


FROM python:3.12-slim-bookworm

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# 원본 파일 저장 위치. fly.toml이 여기에 볼륨을 붙인다.
ENV STORAGE_DIR=/data/storage

RUN useradd --create-home --uid 10001 app

WORKDIR /app

COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app . /app

RUN mkdir -p /data/storage && chown -R app:app /data

USER app

EXPOSE 8000

# /health 는 인증 없이 200을 준다 (app/main.py).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
