from langchain_nvidia_ai_endpoints import ChatNVIDIA, Model, register_model

from app.settings import Settings

# The hosted model is newer than the integration's bundled catalog. Register its
# documented capabilities locally so construction never needs a model-list HTTP call.
register_model(
    Model(
        id="mistralai/mistral-large-4-1t-a52b",
        model_type="vlm",
        client="ChatNVIDIA",
        endpoint="https://integrate.api.nvidia.com/v1/chat/completions",
        supports_tools=True,
        supports_structured_output=True,
    )
)


def create_llm(settings: Settings) -> ChatNVIDIA:
    """Create the shared LangChain model without invoking the provider.

    OPENAI_API_KEY is retained as the existing configuration name, but its value
    is sent only to NVIDIA. ChatNVIDIA manages its own request transports.
    """
    return ChatNVIDIA(
        api_key=settings.openai_api_key.get_secret_value(),
        base_url="https://integrate.api.nvidia.com/v1",
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        top_p=settings.llm_top_p,
        max_completion_tokens=settings.llm_max_completion_tokens,
        timeout=settings.llm_timeout_seconds,
        usage_telemetry_enabled=False,
        model_kwargs={
            "frequency_penalty": 0,
            "presence_penalty": 0,
            "reasoning_effort": settings.llm_reasoning_effort,
        },
    )
