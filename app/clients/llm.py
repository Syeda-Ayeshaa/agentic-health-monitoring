from langchain_google_genai import ChatGoogleGenerativeAI

from app.settings import Settings


def create_llm(settings: Settings) -> ChatGoogleGenerativeAI:
    """Create the shared Gemini LangChain model without invoking the provider."""
    return ChatGoogleGenerativeAI(
        google_api_key=settings.gemini_api_key.get_secret_value(),
        model=settings.llm_model,
        max_output_tokens=settings.llm_max_completion_tokens,
        timeout=settings.llm_timeout_seconds,
        thinking_level=settings.llm_reasoning_effort,
    )
