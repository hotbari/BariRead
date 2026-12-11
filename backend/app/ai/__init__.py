"""AI 공급자 어댑터(PRD 6.1 AI, 6.4 AI 처리 설계).

서비스 계층은 AIProvider 인터페이스만 쓰고, 어떤 공급자를 쓸지는 설정(AI_PROVIDER)이 정한다.
"""

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.fake import FakeProvider
from app.ai.provider import AIProvider
from app.config import Settings


def create_provider(settings: Settings) -> AIProvider:
    """설정의 공급자를 만든다.

    anthropic인데 키가 없으면 첫 호출이 아니라 여기(앱 기동)에서 실패한다.
    """
    if settings.ai_provider == "fake":
        return FakeProvider()
    api_key = settings.anthropic_api_key.get_secret_value()
    if not api_key:
        raise ValueError(
            "AI_PROVIDER=anthropic에는 ANTHROPIC_API_KEY가 필요하다"
            "(키 없이 실행하려면 AI_PROVIDER=fake)"
        )
    return AnthropicProvider(
        api_key=api_key,
        model=settings.ai_model,
        effort=settings.ai_effort,
        timeout_seconds=settings.ai_timeout_seconds,
    )
