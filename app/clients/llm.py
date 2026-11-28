from httpx import AsyncClient
from langchain_openai import ChatOpenAI

from app.settings import Settings


def create_llm(settings: Settings, http: AsyncClient) -> ChatOpenAI:
    return ChatOpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        model=settings.llm_model,
        timeout=30,
        max_retries=2,
        http_async_client=http,
    )
