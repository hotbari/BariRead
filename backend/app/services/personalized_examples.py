"""개인별 예문(PRD 2.7 "기존에 저장한 단어를 활용한 예문 생성").

요청 하나의 순서:
1. 본인 단어를 찾는다(없거나 남의 것이면 404). 최근 저장한 문맥 MAX_CONTEXTS개를 함께 읽는다.
2. 저장 단어·문맥을 신뢰할 수 없는 입력으로 태그 안에 넣고 길이를 잘라 프롬프트를 만든다
   (app/ai/prompts/personalized.py).
3. 캐시 키(사용자·종류·단어·모델·effort·프롬프트 버전·사용자 메시지의 SHA-256)로 ai_cache를 찾는다.
   사용자 메시지에 단어·문맥·예문 수·글자 수 상한·목표 언어가 모두 들어가므로 이 중 하나라도 바뀌면
   다른 입력이다. 있으면 공급자를 부르지 않고 cache_hit 행만 남긴다(한도에 세지 않는다).
4. 없으면 app/services/ai.py generate로 단어·문장 분석과 같은 동시 호출 상한·일일 한도·사용량 기록·
   검증 실패 재시도 안에서 공급자를 부른다. 예문이 없거나 글자 수 상한을 넘는 예문이 있으면 검증
   실패로 본다. 예문이 설정 수보다 많으면 앞에서부터 설정 수만 쓴다.
5. 결과를 단어(vocabulary_id)에 묶어 ai_cache에 넣는다. 단어를 지우면 캐시도 지워진다.

모든 조회는 인증된 사용자의 user_id로 직접 거른다(RLS에 기대지 않는다, backend/README.md).
"""

import hashlib
import json
import uuid
from dataclasses import dataclass

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.gate import AIGate
from app.ai.prompts import (
    PERSONALIZED_EXAMPLES_PROMPT,
    PersonalizedExamples,
    SavedContext,
    SavedWord,
    build_personalized_request,
)
from app.ai.prompts.personalized import MAX_CONTEXTS
from app.ai.provider import AIProvider
from app.errors import NotFoundError
from app.models import AICache, Vocabulary, VocabularyContext
from app.services.ai import OutputCheck, generate, record_cache_hit


@dataclass(frozen=True)
class Result:
    word: SavedWord
    output: PersonalizedExamples
    contexts_used: int
    cached: bool
    model: str


def _saved_word(session: Session, user_id: uuid.UUID, vocabulary_id: uuid.UUID) -> SavedWord:
    word = session.scalar(
        select(Vocabulary).where(Vocabulary.id == vocabulary_id, Vocabulary.user_id == user_id)
    )
    if word is None:
        raise NotFoundError("단어를 찾을 수 없다")
    contexts = session.execute(
        select(VocabularyContext.original_sentence, VocabularyContext.contextual_meaning)
        .where(VocabularyContext.vocabulary_id == word.id)
        .order_by(VocabularyContext.created_at.desc(), VocabularyContext.id)
        .limit(MAX_CONTEXTS)
    ).all()
    return SavedWord(
        term=word.term,
        lemma=word.lemma,
        part_of_speech=word.part_of_speech,
        definition=word.definition,
        contexts=[SavedContext(*row) for row in contexts],
    )


def cache_key(
    user_id: uuid.UUID, vocabulary_id: uuid.UUID, model: str, effort: str, user_message: str
) -> str:
    spec = PERSONALIZED_EXAMPLES_PROMPT
    payload = {
        "user_id": str(user_id),
        "kind": spec.kind,
        "vocabulary_id": str(vocabulary_id),
        "model": model,
        "effort": effort,
        "prompt_version": spec.version,
        "user_message": user_message,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def _limits_check(max_chars: int) -> OutputCheck:
    def check(output: BaseModel) -> str | None:
        assert isinstance(output, PersonalizedExamples)
        if not output.examples:
            return "예문이 없다"
        if any(
            len(example.sentence) > max_chars or len(example.translation) > max_chars
            for example in output.examples
        ):
            return f"예문이 글자 수 상한({max_chars})을 넘는다"
        return None

    return check


def generate_examples(
    session: Session,
    provider: AIProvider,
    gate: AIGate,
    *,
    user_id: uuid.UUID,
    vocabulary_id: uuid.UUID,
    target_language: str,
    count: int,
    max_chars: int,
    effort: str,
    daily_limit: int,
    no_response_allowance: int,
) -> Result:
    spec = PERSONALIZED_EXAMPLES_PROMPT
    word = _saved_word(session, user_id, vocabulary_id)
    request = build_personalized_request(word, count, max_chars, target_language)
    key = cache_key(user_id, vocabulary_id, provider.model, effort, request.user)

    cached = session.scalar(
        select(AICache.result).where(AICache.user_id == user_id, AICache.cache_key == key)
    )
    if cached is not None:
        record_cache_hit(session, user_id, spec.kind, provider.model)
        output = PersonalizedExamples.model_validate(cached)
        return Result(word, output, len(word.contexts), True, provider.model)

    generated = generate(
        session,
        provider,
        gate,
        user_id=user_id,
        request=request,
        daily_limit=daily_limit,
        no_response_allowance=no_response_allowance,
        check=_limits_check(max_chars),
    )
    assert isinstance(generated, PersonalizedExamples)
    output = PersonalizedExamples(examples=generated.examples[:count])
    # 같은 입력의 동시 요청이 먼저 넣었으면 그 결과를 둔다. 그사이 단어가 지워졌으면 FK 위반이
    # 나므로 결과만 돌려주고 캐시하지 않는다.
    statement = (
        insert(AICache)
        .values(
            user_id=user_id,
            vocabulary_id=vocabulary_id,
            kind=spec.kind,
            cache_key=key,
            model=provider.model,
            prompt_version=spec.version,
            result=output.model_dump(mode="json"),
        )
        .on_conflict_do_nothing(constraint="uq_ai_cache_user_key")
    )
    try:
        session.execute(statement)
        session.commit()
    except IntegrityError:
        session.rollback()
    return Result(word, output, len(word.contexts), False, provider.model)
