from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel

from .config import Settings, get_settings

DEFAULT_ROLE_MODELS = {
    "analyst": {"provider": "openai", "model": "gpt-4.1-mini"},
    "critic": {"provider": "openai", "model": "gpt-4.1-mini"},
    "retrospective": {"provider": "openai", "model": "gpt-4.1-mini"},
}


@dataclass(frozen=True)
class ModelIdentity:
    provider: str
    model: str


def model_identity(settings: Settings | None = None, *, role: str = "default",
                   model_config: dict | None = None) -> ModelIdentity:
    _ = settings or get_settings()
    configured = (model_config or {}).get(role, {})
    fallback = DEFAULT_ROLE_MODELS.get(role, DEFAULT_ROLE_MODELS["analyst"])
    return ModelIdentity(configured.get("provider") or fallback["provider"],
                         configured.get("model") or fallback["model"])


def make_chat_model(settings: Settings | None = None, *, temperature: float = 0,
                    role: str = "default", identity: ModelIdentity | None = None) -> BaseChatModel:
    """Create a LangChain chat model without coupling workflow code to a vendor."""
    cfg = settings or get_settings()
    identity = identity or model_identity(cfg, role=role)
    if identity.provider == "openai":
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=identity.model, temperature=temperature, api_key=cfg.openai_api_key or None)
    if identity.provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=identity.model, temperature=temperature, api_key=cfg.anthropic_api_key or None)
    if identity.provider == "google":
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(model=identity.model, temperature=temperature,
                                      google_api_key=cfg.google_api_key or None)
    raise ValueError(f"Unsupported model provider: {identity.provider}")
