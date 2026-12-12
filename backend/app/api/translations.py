import uuid
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, status
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.ai.gate import AIGate
from app.ai.provider import AIProvider
from app.api.ai import ANALYSIS_RESPONSES
from app.api.common import NOT_FOUND, ErrorDetail, get_ai_gate, get_ai_provider
from app.auth import CurrentUser, get_current_user
from app.config import Settings, get_settings
from app.db import get_session
from app.schemas import (
    FullTranslationRequest,
    FullTranslationStatus,
    SegmentTranslationState,
    TranslationPage,
    TranslationRead,
    TranslationRequest,
    TranslationResult,
)
from app.services import full_translation
from app.services import translation as service
from app.services.ai import Selection

router = APIRouter(prefix="/translations", tags=["translations"])

FULL_TRANSLATION_RESPONSES: dict[int | str, dict[str, Any]] = {
    **NOT_FOUND,
    409: {
        "model": ErrorDetail,
        "description": "본문 처리가 끝나지 않은(READY가 아닌) 문서이거나 이 문서의 전체 번역이 "
        "이미 진행 중(RUNNING)",
    },
    422: {
        "description": "요청 값 검증 실패(retry_failed와 segment_ids를 함께 보냄, 이 문서에 없는 "
        "segment_ids 등, detail 배열)",
        "content": {
            "application/json": {"schema": {"$ref": "#/components/schemas/HTTPValidationError"}}
        },
    },
}


@router.post("", responses=ANALYSIS_RESPONSES)
def translate_selection(
    body: TranslationRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    provider: Annotated[AIProvider, Depends(get_ai_provider)],
    gate: Annotated[AIGate, Depends(get_ai_gate)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> TranslationResult:
    """선택한 텍스트를 문맥(앞뒤 문장)과 함께 번역하고 저장한다(PRD 2.4, 6.4 번역 요청).

    원문(source_text)과 번역문(translated_text)을 함께 돌려준다. 같은 입력의 번역은 저장된 것을
    돌려주고(cached: true) AI를 부르지 않으며 일일 한도에도 세지 않는다.
    """
    if len(body.selected_text) > settings.ai_translation_max_chars:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"선택 텍스트가 너무 길다(최대 {settings.ai_translation_max_chars}자)",
        )
    result = service.translate_selection(
        session,
        provider,
        gate,
        user_id=user.id,
        selection=Selection(
            document_id=body.document_id,
            segment_id=body.segment_id,
            selected_text=body.selected_text,
            start_offset=body.start_offset,
            end_offset=body.end_offset,
            target_language=body.target_language,
        ),
        effort=settings.ai_effort,
        daily_limit=settings.ai_daily_request_limit,
        no_response_allowance=settings.ai_daily_no_response_allowance,
    )
    read = TranslationRead.model_validate(result.translation)
    return TranslationResult(**read.model_dump(), cached=result.cached)


@router.get("", responses=NOT_FOUND)
def list_translations(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    document_id: Annotated[
        uuid.UUID | None, Query(description="이 문서의 번역만. 남의 문서·없는 문서는 404")
    ] = None,
    segment_id: Annotated[uuid.UUID | None, Query(description="이 세그먼트의 번역만")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TranslationPage:
    """본인의 선택 영역 번역을 최근 것부터 limit개씩 돌려준다."""
    items, total = service.list_translations(
        session,
        user.id,
        document_id=document_id,
        segment_id=segment_id,
        limit=limit,
        offset=offset,
    )
    return TranslationPage(items=[TranslationRead.model_validate(t) for t in items], total=total)


def _status_read(job: full_translation.JobStatus) -> FullTranslationStatus:
    segments = [
        SegmentTranslationState(
            segment_id=s.segment_id,
            segment_index=s.segment_index,
            status=s.status,
            failure_code=s.failure_code,
        )
        for s in job.segments
    ]
    counts = {name: sum(1 for s in segments if s.status == name) for name in ("DONE", "FAILED")}
    pending = [s.segment_index for s in segments if s.status == "PENDING"]
    return FullTranslationStatus(
        document_id=job.document_id,
        status=job.status,
        target_language=job.target_language,
        stop_code=job.stop_code,
        resets_at=job.resets_at,
        total=len(segments),
        done=counts["DONE"],
        failed=counts["FAILED"],
        pending=len(pending),
        next_segment_index=pending[0] if pending else None,
        segments=segments,
    )


async def _run_job(
    limiter: anyio.CapacityLimiter,
    engine: Engine,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: full_translation.Run,
) -> None:
    # 전체 번역 전용 한도(FULL_TRANSLATION_MAX_JOBS)의 자리를 잡은 뒤 스레드에서 돌린다. 차례를
    # 기다리는 동안에는 스레드도 DB 커넥션도 쥐지 않되, 멈춘 작업(STALLED)으로 보이지 않게
    # FULL_TRANSLATION_STALE_SECONDS의 3분의 1마다 진행 시각을 적는다. 그 사이 다시 요청되었거나
    # 문서가 지워졌으면 그만 기다린다.
    turn = object()
    while True:
        with anyio.move_on_after(settings.full_translation_stale_seconds / 3):
            await limiter.acquire_on_behalf_of(turn)
            break
        if not await anyio.to_thread.run_sync(full_translation.keep_alive, engine, run):
            return
    try:
        # 자리는 위에서 잡았으므로 스레드는 작업마다 따로 센다(동기 엔드포인트의 기본 스레드 풀과
        # 섞이지 않게).
        await anyio.to_thread.run_sync(
            full_translation.run,
            engine,
            provider,
            gate,
            settings,
            run,
            limiter=anyio.CapacityLimiter(1),
        )
    finally:
        limiter.release_on_behalf_of(turn)


@router.post("/full", status_code=status.HTTP_202_ACCEPTED, responses=FULL_TRANSLATION_RESPONSES)
def start_full_translation(
    body: FullTranslationRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FullTranslationStatus:
    """문서를 문단(세그먼트) 단위로 번역한다(PRD 2.4). 사용자가 요청할 때만 실행한다.

    작업을 RUNNING으로 잡아 진행 상태를 돌려주고, 번역은 응답 뒤 백그라운드에서 한다. 진행은
    GET /translations/full/{document_id}로 본다. 이미 번역된 문단은 건너뛰고, 문단 하나가 실패해도
    나머지를 계속한다. 일일 한도에 걸리면 PAUSED(AI_DAILY_LIMIT)로 멈추며, 한도가 초기화된 뒤 같은
    요청을 다시 보내면 남은 문단부터 이어서 번역한다. 번역할 문단이 없으면 작업을 시작하지 않고
    COMPLETED를 돌려준다.
    """
    run = full_translation.start(
        session,
        user_id=user.id,
        document_id=body.document_id,
        target_language=body.target_language,
        retry_failed=body.retry_failed,
        segment_ids=body.segment_ids,
        stale_seconds=settings.full_translation_stale_seconds,
    )
    response = _status_read(
        full_translation.get_status(
            session, user.id, body.document_id, settings.full_translation_stale_seconds
        )
    )
    # 백그라운드 작업이 이 요청의 DB 커넥션을 쥐고 있지 않게 먼저 돌려준다.
    session.close()
    if not run.segment_ids:
        # 번역할 문단이 없어 작업은 이미 COMPLETED다.
        return response
    state = request.app.state
    background_tasks.add_task(
        _run_job,
        state.translation_limiter,
        state.engine,
        state.ai_provider,
        state.ai_gate,
        settings,
        run,
    )
    return response


@router.get("/full/{document_id}", responses=NOT_FOUND)
def get_full_translation(
    document_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    session: Annotated[Session, Depends(get_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> FullTranslationStatus:
    """본인 문서의 전체 번역 진행 상태(전체·완료·실패·대기 문단 수와 문단별 상태)."""
    return _status_read(
        full_translation.get_status(
            session, user.id, document_id, settings.full_translation_stale_seconds
        )
    )
