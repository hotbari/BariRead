"""전체 번역(PRD 2.4): 사용자가 요청한 문서를 문단(세그먼트) 단위로 번역해 document_segments에 둔다.

- 요청(start)은 문서마다 한 행인 full_translation_jobs를 잠그고 RUNNING으로 잡은 뒤(새 run_id)
  커밋하고, 번역할 세그먼트 id 목록을 돌려준다. 실제 번역(run)은 API가 응답한 뒤
  백그라운드에서 돈다. 번역할 문단이 없으면 작업을 시작하지 않고 바로 COMPLETED로 둔다.
- 이미 DONE인 문단은 번역하지 않는다(캐시). 기본 요청은 대기(NULL) 문단만, retry_failed는 실패
  문단만, segment_ids는 그중 DONE이 아닌 문단만 번역한다. 목표 언어를 바꾸면 이전 번역을 모두
  지우고 대기로 되돌린다(document_segments.translation은 언어 하나만 담는다).
- 이어진 짧은 문단은 app/services/chunking.py가 길이 범위 안에서 묶어 한 번에 번역하고(문단마다
  호출하면 호출마다 반복되는 지시문 때문에 입력 토큰과 일일 한도를 헛되이 쓴다), 문단별 번역을 각
  문단에 따로 저장한다. 묶음의 응답이 입력과 맞지 않으면 그 묶음은 문단마다 따로 번역한다.
- 문단(묶음)마다 app/services/ai.py generate로 동시 호출 자리·일일 한도 안에서 공급자를 부르고,
  결과를 그 문단에 바로 커밋한다. 끝난 문단은 뒤의 실패·중단과 상관없이 남는다.
- 문단 실패(거부, 검증 실패, 일시 오류 등)는 그 문단만 FAILED와 사유 코드로 두고 나머지를 계속한다.
  일시 오류(AI_UNAVAILABLE·AI_TIMEOUT·AI_PROVIDER_ERROR·INTERNAL_ERROR)가 연달아
  MAX_CONSECUTIVE_FAILURES번 나면 공급자 장애로 보고 그 사유로 멈춘다(PAUSED).
- 일일 한도에 걸리면 새 문단을 시작하지 않고 PAUSED(AI_DAILY_LIMIT, resets_at)로 멈춘다. 남은
  문단은 대기(NULL)로 남으므로 한도가 초기화된 뒤 같은 요청으로 이어서 번역한다.
- 실행은 결과를 쓸 때마다 작업 행을 잠그고 자기 run_id가 그대로인지 확인한 뒤 heartbeat_at을
  적는다. heartbeat_at이 FULL_TRANSLATION_STALE_SECONDS보다 오래된 RUNNING(서버 재시작 등으로 멈춘
  작업)은 다시 요청할 수 있고, 그러면 run_id가 바뀌어 이전 실행은 더 쓰지 못하고 끝난다. 차례
  (FULL_TRANSLATION_MAX_JOBS)를 기다리는 작업도 keep_alive로 heartbeat_at을 적으므로, 오래된
  RUNNING은 실행하던 프로세스가 끊긴 작업뿐이다.
"""

import logging
import uuid
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, Engine, func, literal, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ai.context import build_context
from app.ai.errors import AIBusyError, AIError, AIInvalidResponseError, AIRefusedError
from app.ai.gate import AIGate
from app.ai.prompts import (
    PARAGRAPH_TRANSLATION_PROMPT,
    BatchTranslationOutput,
    TranslationOutput,
    build_batch_translation_request,
    build_translation_request,
    check_batch_output,
)
from app.ai.provider import AIProvider
from app.config import Settings
from app.errors import AIDailyLimitError, ConflictError, FieldValueError, NotFoundError
from app.extraction.merge import looks_like_heading
from app.models import Document, DocumentSegment, FullTranslationJob
from app.services.ai import generate
from app.services.chunking import plan_chunks

logger = logging.getLogger(__name__)

# 일시 오류가 이만큼 연달아 나면 남은 문단을 시작하지 않고 멈춘다(장애 중 한도를 헛되이 쓰지 않게).
MAX_CONSECUTIVE_FAILURES = 3
# 문단 하나가 동시 AI 호출 자리(app/ai/gate.py)를 기다리는 최대 시간(초). 넘으면 AI_BUSY로 멈춘다.
SLOT_WAIT_SECONDS = 60
SEGMENT_TOO_LONG = "SEGMENT_TOO_LONG"
INTERNAL_ERROR = "INTERNAL_ERROR"
# 같은 입력으로 다시 해도 같은 결과가 날 문단 고유의 실패. 연속 실패로 세지 않는다.
SEGMENT_SPECIFIC_ERRORS = (AIRefusedError, AIInvalidResponseError)
# 실행이 작업을 잃었을 때(재요청으로 run_id가 바뀜, 문서 삭제)의 내부 중단 사유
LOST = "LOST"


@dataclass(frozen=True)
class Run:
    run_id: uuid.UUID
    user_id: uuid.UUID
    document_id: uuid.UUID
    target_language: str
    # 번역할 세그먼트(segment_index 순)
    segment_ids: list[uuid.UUID]


@dataclass(frozen=True)
class Stop:
    code: str
    resets_at: datetime | None = None


@dataclass(frozen=True)
class SegmentOutcome:
    stop: Stop | None = None
    failure_code: str | None = None
    # 공급자·서버 쪽 일시 오류(연속 실패로 센다)
    transient: bool = False


@dataclass(frozen=True)
class SegmentState:
    segment_id: uuid.UUID
    segment_index: int
    status: str
    failure_code: str | None


@dataclass(frozen=True)
class JobStatus:
    document_id: uuid.UUID
    status: str
    target_language: str | None
    stop_code: str | None
    resets_at: datetime | None
    segments: list[SegmentState]


def _stale_before(stale_seconds: int) -> ColumnElement[datetime]:
    return func.now() - timedelta(seconds=stale_seconds)


def _owned_ready_document(session: Session, user_id: uuid.UUID, document_id: uuid.UUID) -> None:
    status = session.scalar(
        select(Document.status).where(Document.id == document_id, Document.user_id == user_id)
    )
    if status is None:
        raise NotFoundError("문서를 찾을 수 없다")
    if status != "READY":
        raise ConflictError("본문 처리가 끝난(READY) 문서만 번역할 수 있다")


def _lock_job(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, target_language: str
) -> FullTranslationJob:
    """작업 행을 (없으면 만들어) 커밋까지 잠근다. 같은 문서의 동시 요청은 여기서 차례를 기다린다."""
    session.execute(
        insert(FullTranslationJob)
        .values(
            user_id=user_id,
            document_id=document_id,
            target_language=target_language,
            status="PAUSED",
        )
        .on_conflict_do_nothing(constraint="uq_full_translation_jobs_document")
    )
    job = session.scalar(
        select(FullTranslationJob)
        .where(FullTranslationJob.document_id == document_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    assert job is not None
    return job


def _targets(
    session: Session,
    document_id: uuid.UUID,
    *,
    retry_failed: bool,
    segment_ids: list[uuid.UUID] | None,
) -> list[uuid.UUID]:
    query = select(DocumentSegment.id).where(DocumentSegment.document_id == document_id)
    if segment_ids is not None:
        query = query.where(
            DocumentSegment.id.in_(segment_ids),
            DocumentSegment.translation_status.is_distinct_from("DONE"),
        )
    elif retry_failed:
        query = query.where(DocumentSegment.translation_status == "FAILED")
    else:
        query = query.where(DocumentSegment.translation_status.is_(None))
    return list(session.scalars(query.order_by(DocumentSegment.segment_index)))


def start(
    session: Session,
    *,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    target_language: str,
    retry_failed: bool,
    segment_ids: list[uuid.UUID] | None,
    stale_seconds: int,
) -> Run:
    """작업을 RUNNING으로 잡고 커밋한다. 남의 문서는 NotFoundError, READY가 아니거나 이미 진행
    중이면 ConflictError, 이 문서에 없는 segment_ids는 FieldValueError.

    번역할 문단이 없으면 작업을 COMPLETED로 두고 segment_ids가 빈 Run을 돌려준다(run할 것이 없다).
    """
    _owned_ready_document(session, user_id, document_id)
    if segment_ids is not None:
        found = set(
            session.scalars(
                select(DocumentSegment.id).where(
                    DocumentSegment.document_id == document_id,
                    DocumentSegment.id.in_(segment_ids),
                )
            )
        )
        if missing := [str(s) for s in segment_ids if s not in found]:
            raise FieldValueError("segment_ids", "이 문서에 없는 세그먼트가 있다", missing)

    job = _lock_job(session, user_id, document_id, target_language)
    if job.status == "RUNNING" and not session.scalar(
        select(literal(job.heartbeat_at) < _stale_before(stale_seconds))
    ):
        session.rollback()
        raise ConflictError("이 문서의 전체 번역이 이미 진행 중이다")
    if job.target_language != target_language:
        # 세그먼트의 번역은 언어 하나만 담으므로 다른 언어로 바꾸면 처음부터 번역한다.
        session.execute(
            update(DocumentSegment)
            .where(DocumentSegment.document_id == document_id)
            .values(translation=None, translation_status=None, translation_failure_code=None)
        )
        job.target_language = target_language
    targets = _targets(session, document_id, retry_failed=retry_failed, segment_ids=segment_ids)
    # 할 일이 없는 요청을 RUNNING으로 잡으면 차례(FULL_TRANSLATION_MAX_JOBS)를 기다리는 동안 진행
    # 중으로 보이고 재요청도 409가 되므로 바로 끝낸다.
    job.status = "RUNNING" if targets else "COMPLETED"
    job.run_id = uuid.uuid4()
    job.stop_code = None
    job.resets_at = None
    job.heartbeat_at = func.clock_timestamp()
    run = Run(job.run_id, user_id, document_id, target_language, targets)
    session.commit()
    return run


def _lock_own_run(session: Session, run: Run) -> bool:
    """작업 행을 잠그고 아직 이 실행의 것인지 확인한다. 아니면 롤백하고 False."""
    job_id = session.scalar(
        select(FullTranslationJob.id)
        .where(
            FullTranslationJob.document_id == run.document_id,
            FullTranslationJob.run_id == run.run_id,
            FullTranslationJob.status == "RUNNING",
        )
        .with_for_update()
    )
    if job_id is None:
        session.rollback()
        return False
    session.execute(
        update(FullTranslationJob)
        .where(FullTranslationJob.id == job_id)
        .values(heartbeat_at=func.clock_timestamp())
    )
    return True


def keep_alive(engine: Engine, run: Run) -> bool:
    """차례를 기다리는 작업의 heartbeat_at을 적는다. 다시 요청되었거나 문서가 지워졌으면 False."""
    with Session(engine) as session:
        if not _lock_own_run(session, run):
            return False
        session.commit()
        return True


def _save_segment(
    session: Session,
    run: Run,
    segment_id: uuid.UUID,
    *,
    translation: str | None = None,
    failure_code: str | None = None,
    transient: bool = False,
) -> SegmentOutcome:
    if not _lock_own_run(session, run):
        return SegmentOutcome(stop=Stop(LOST))
    values: dict[str, object] = {
        "translation_status": "FAILED" if failure_code else "DONE",
        "translation_failure_code": failure_code,
    }
    if failure_code is None:
        values["translation"] = translation
    # 처리 도중 문서를 재처리해 세그먼트가 바뀌었으면 아무 행도 바뀌지 않는다.
    session.execute(
        update(DocumentSegment)
        .where(DocumentSegment.id == segment_id, DocumentSegment.document_id == run.document_id)
        .values(**values)
    )
    session.commit()
    return SegmentOutcome(failure_code=failure_code, transient=transient)


def _translate(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_id: uuid.UUID,
) -> SegmentOutcome:
    segment = session.scalar(
        select(DocumentSegment).where(
            DocumentSegment.id == segment_id, DocumentSegment.document_id == run.document_id
        )
    )
    if segment is None:
        # 처리 도중 문서를 재처리해 세그먼트가 바뀌었다.
        return SegmentOutcome()
    text, index = segment.original_text, segment.segment_index
    neighbors = {
        neighbor_index: neighbor_text
        for neighbor_index, neighbor_text in session.execute(
            select(DocumentSegment.segment_index, DocumentSegment.original_text).where(
                DocumentSegment.document_id == run.document_id,
                DocumentSegment.segment_index.in_([index - 1, index + 1]),
            )
        )
    }
    # 공급자를 부르는 동안 트랜잭션을 열어 두지 않는다.
    session.rollback()
    if len(text) > settings.ai_paragraph_max_chars:
        return _save_segment(session, run, segment_id, failure_code=SEGMENT_TOO_LONG)
    context = build_context(text, 0, len(text), neighbors.get(index - 1), neighbors.get(index + 1))
    request = build_translation_request(
        PARAGRAPH_TRANSLATION_PROMPT, context, text, run.target_language
    )
    try:
        output = generate(
            session,
            provider,
            gate,
            user_id=run.user_id,
            request=request,
            daily_limit=settings.ai_daily_request_limit,
            no_response_allowance=settings.ai_daily_no_response_allowance,
            wait_seconds=SLOT_WAIT_SECONDS,
            background=True,
        )
    except AIDailyLimitError as exc:
        return SegmentOutcome(stop=Stop("AI_DAILY_LIMIT", exc.resets_at))
    except AIBusyError as exc:
        return SegmentOutcome(stop=Stop(exc.code))
    except SEGMENT_SPECIFIC_ERRORS as exc:
        return _save_segment(session, run, segment_id, failure_code=exc.code)
    except AIError as exc:
        return _save_segment(session, run, segment_id, failure_code=exc.code, transient=True)
    assert isinstance(output, TranslationOutput)
    return _save_segment(session, run, segment_id, translation=output.translation)


def _translate_segment(
    engine: Engine,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_id: uuid.UUID,
) -> SegmentOutcome:
    """문단 하나를 번역해 저장한다. 예외를 밖으로 던지지 않는다(다른 문단은 계속한다)."""
    with Session(engine) as session:
        try:
            return _translate(session, provider, gate, settings, run, segment_id)
        except Exception:
            logger.exception("문서 %s 세그먼트 %s 번역 중 예외", run.document_id, segment_id)
            session.rollback()
            try:
                return _save_segment(
                    session, run, segment_id, failure_code=INTERNAL_ERROR, transient=True
                )
            except Exception:
                logger.exception("세그먼트 %s의 실패 상태를 저장하지 못했다", segment_id)
                session.rollback()
                return SegmentOutcome(failure_code=INTERNAL_ERROR, transient=True)


def _fail_group(
    session: Session, run: Run, segment_ids: list[uuid.UUID], failure_code: str
) -> SegmentOutcome:
    """묶음의 문단을 모두 같은 일시 오류로 실패 처리한다. 연속 실패로는 한 번만 센다."""
    outcome = SegmentOutcome(failure_code=failure_code, transient=True)
    for segment_id in segment_ids:
        saved = _save_segment(session, run, segment_id, failure_code=failure_code, transient=True)
        if saved.stop is not None:
            return saved
    return outcome


def _translate_each(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_ids: list[uuid.UUID],
) -> SegmentOutcome:
    """묶음 번역이 맞지 않을 때 문단마다 따로 번역한다. 중단 사유가 생기면 거기서 멈춘다."""
    outcome = SegmentOutcome()
    for segment_id in segment_ids:
        one = _translate(session, provider, gate, settings, run, segment_id)
        if one.stop is not None:
            return one
        if one.transient:
            outcome = one
    return outcome


def _translate_batch(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_ids: list[uuid.UUID],
) -> SegmentOutcome:
    rows = session.execute(
        select(
            DocumentSegment.id,
            DocumentSegment.segment_index,
            DocumentSegment.original_text,
            DocumentSegment.bold,
        )
        .where(DocumentSegment.document_id == run.document_id, DocumentSegment.id.in_(segment_ids))
        .order_by(DocumentSegment.segment_index)
    ).all()
    if len(rows) != len(segment_ids):
        # 처리 도중 문서를 재처리해 세그먼트가 바뀌었다.
        return SegmentOutcome()
    first, last = rows[0].segment_index, rows[-1].segment_index
    neighbors = {
        neighbor_index: neighbor_text
        for neighbor_index, neighbor_text in session.execute(
            select(DocumentSegment.segment_index, DocumentSegment.original_text).where(
                DocumentSegment.document_id == run.document_id,
                DocumentSegment.segment_index.in_([first - 1, last + 1]),
            )
        )
    }
    # 공급자를 부르는 동안 트랜잭션을 열어 두지 않는다.
    session.rollback()
    request = build_batch_translation_request(
        [row.original_text for row in rows],
        neighbors.get(first - 1),
        neighbors.get(last + 1),
        run.target_language,
        headings=frozenset(
            position
            for position, row in enumerate(rows)
            if row.bold or looks_like_heading(row.original_text)
        ),
    )
    try:
        output = generate(
            session,
            provider,
            gate,
            user_id=run.user_id,
            request=request,
            daily_limit=settings.ai_daily_request_limit,
            no_response_allowance=settings.ai_daily_no_response_allowance,
            wait_seconds=SLOT_WAIT_SECONDS,
            background=True,
            check=lambda out: check_batch_output(out, len(rows)),
        )
    except AIDailyLimitError as exc:
        return SegmentOutcome(stop=Stop("AI_DAILY_LIMIT", exc.resets_at))
    except AIBusyError as exc:
        return SegmentOutcome(stop=Stop(exc.code))
    except SEGMENT_SPECIFIC_ERRORS:
        # 거부되었거나 문단 번호가 맞지 않는 응답: 문단마다 따로 해 어느 문단 탓인지 가른다.
        return _translate_each(session, provider, gate, settings, run, [row.id for row in rows])
    except AIError as exc:
        return _fail_group(session, run, [row.id for row in rows], exc.code)
    assert isinstance(output, BatchTranslationOutput)
    translations = {item.index: item.translation for item in output.translations}
    for number, row in enumerate(rows, start=1):
        saved = _save_segment(session, run, row.id, translation=translations[number])
        if saved.stop is not None:
            return saved
    return SegmentOutcome()


def _translate_group(
    engine: Engine,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_ids: list[uuid.UUID],
) -> SegmentOutcome:
    """이어진 문단 묶음을 한 번에 번역해 저장한다. 예외를 밖으로 던지지 않는다."""
    with Session(engine) as session:
        try:
            return _translate_batch(session, provider, gate, settings, run, segment_ids)
        except Exception:
            logger.exception("문서 %s 세그먼트 묶음 번역 중 예외", run.document_id)
            session.rollback()
            try:
                return _fail_group(session, run, segment_ids, INTERNAL_ERROR)
            except Exception:
                logger.exception("세그먼트 묶음의 실패 상태를 저장하지 못했다")
                session.rollback()
                return SegmentOutcome(failure_code=INTERNAL_ERROR, transient=True)


def _plan_units(engine: Engine, settings: Settings, run: Run) -> list[list[uuid.UUID]]:
    """번역할 세그먼트를 한 번에 번역할 묶음으로 나눈다(묶음 하나가 AI 호출 한 번)."""
    with Session(engine) as session:
        known = {
            segment_id: (index, length)
            for segment_id, index, length in session.execute(
                select(
                    DocumentSegment.id,
                    DocumentSegment.segment_index,
                    func.char_length(DocumentSegment.original_text),
                ).where(
                    DocumentSegment.document_id == run.document_id,
                    DocumentSegment.id.in_(run.segment_ids),
                )
            )
        }
    # 재처리로 사라진 세그먼트는 이어지지 않는 문단으로 두어 혼자 번역 단계로 보낸다.
    items = [
        known.get(segment_id, (-1 - position, 0))
        for position, segment_id in enumerate(run.segment_ids)
    ]
    return [
        [run.segment_ids[position] for position in chunk]
        for chunk in plan_chunks(items, settings.full_translation_chunk_chars)
    ]


def _translate_unit(
    engine: Engine,
    provider: AIProvider,
    gate: AIGate,
    settings: Settings,
    run: Run,
    segment_ids: list[uuid.UUID],
) -> SegmentOutcome:
    if len(segment_ids) == 1:
        return _translate_segment(engine, provider, gate, settings, run, segment_ids[0])
    return _translate_group(engine, provider, gate, settings, run, segment_ids)


def _translate_all(
    engine: Engine, provider: AIProvider, gate: AIGate, settings: Settings, run: Run
) -> Stop | None:
    """세그먼트 묶음을 순서대로, 동시에 최대 FULL_TRANSLATION_CONCURRENCY개씩 번역한다.

    중단 사유가 생기면 새 묶음을 시작하지 않고 이미 시작한 묶음만 마친 뒤 그 사유를 돌려준다.
    """
    concurrency = settings.full_translation_concurrency
    remaining = iter(_plan_units(engine, settings, run))
    stop: Stop | None = None
    failures_in_row = 0
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        running: set[Future[SegmentOutcome]] = set()
        while True:
            while stop is None and len(running) < concurrency:
                unit = next(remaining, None)
                if unit is None:
                    break
                running.add(
                    pool.submit(_translate_unit, engine, provider, gate, settings, run, unit)
                )
            if not running:
                return stop
            done, running = wait(running, return_when=FIRST_COMPLETED)
            for future in done:
                outcome = future.result()
                if outcome.stop is not None:
                    stop = stop or outcome.stop
                elif outcome.transient:
                    failures_in_row += 1
                    if failures_in_row >= MAX_CONSECUTIVE_FAILURES and stop is None:
                        stop = Stop(outcome.failure_code or INTERNAL_ERROR)
                else:
                    failures_in_row = 0


def _finish(session: Session, run: Run, stop: Stop | None) -> None:
    if stop is not None and stop.code == LOST:
        return
    session.execute(
        update(FullTranslationJob)
        .where(
            FullTranslationJob.document_id == run.document_id,
            FullTranslationJob.run_id == run.run_id,
            FullTranslationJob.status == "RUNNING",
        )
        .values(
            status="COMPLETED" if stop is None else "PAUSED",
            stop_code=stop.code if stop else None,
            resets_at=stop.resets_at if stop else None,
            heartbeat_at=func.clock_timestamp(),
        )
    )
    session.commit()


def run(engine: Engine, provider: AIProvider, gate: AIGate, settings: Settings, run: Run) -> None:
    """잡아 둔 작업을 실행한다(백그라운드). 예외를 밖으로 던지지 않는다."""
    with Session(engine) as session:
        try:
            # 차례(FULL_TRANSLATION_MAX_JOBS)를 기다린 시간은 멈춘 작업 판단에 세지 않도록 진행
            # 시각을 다시 적는다. 그 사이 다시 요청되었거나 문서가 지워졌으면 끝낸다.
            if not _lock_own_run(session, run):
                return
            session.commit()
            stop = _translate_all(engine, provider, gate, settings, run)
            _finish(session, run, stop)
        except Exception:
            logger.exception("문서 %s 전체 번역 중 예외", run.document_id)
            session.rollback()
            try:
                _finish(session, run, Stop(INTERNAL_ERROR))
            except Exception:
                # DB에도 쓰지 못하면 RUNNING으로 남고, FULL_TRANSLATION_STALE_SECONDS 뒤 다시
                # 요청할 수 있다.
                logger.exception("문서 %s 전체 번역 상태를 저장하지 못했다", run.document_id)


def get_status(
    session: Session, user_id: uuid.UUID, document_id: uuid.UUID, stale_seconds: int
) -> JobStatus:
    """본인 문서의 전체 번역 진행 상태. 남의 문서·없는 문서는 NotFoundError."""
    exists = session.scalar(
        select(Document.id).where(Document.id == document_id, Document.user_id == user_id)
    )
    if exists is None:
        raise NotFoundError("문서를 찾을 수 없다")
    row = session.execute(
        select(
            FullTranslationJob, FullTranslationJob.heartbeat_at < _stale_before(stale_seconds)
        ).where(FullTranslationJob.document_id == document_id)
    ).one_or_none()
    segments = [
        SegmentState(segment_id, index, status or "PENDING", failure_code)
        for segment_id, index, status, failure_code in session.execute(
            select(
                DocumentSegment.id,
                DocumentSegment.segment_index,
                DocumentSegment.translation_status,
                DocumentSegment.translation_failure_code,
            )
            .where(DocumentSegment.document_id == document_id)
            .order_by(DocumentSegment.segment_index)
        )
    ]
    if row is None:
        return JobStatus(document_id, "NOT_STARTED", None, None, None, segments)
    job, stale = row
    status = "STALLED" if job.status == "RUNNING" and stale else job.status
    return JobStatus(
        document_id, status, job.target_language, job.stop_code, job.resets_at, segments
    )
