import sys
from types import ModuleType

import pytest

from swing_swarm.config import Settings
from swing_swarm.models import ModelIdentity, make_chat_model, model_identity


@pytest.mark.parametrize("provider,module_name,class_name", [
    ("openai", "langchain_openai", "ChatOpenAI"),
    ("anthropic", "langchain_anthropic", "ChatAnthropic"),
    ("google", "langchain_google_genai", "ChatGoogleGenerativeAI"),
])
def test_model_factory_routes_each_provider(monkeypatch, provider, module_name, class_name):
    calls = {}

    class FakeChat:
        def __init__(self, **kwargs):
            calls.update(kwargs)

    module = ModuleType(module_name)
    setattr(module, class_name, FakeChat)
    monkeypatch.setitem(sys.modules, module_name, module)
    cfg = Settings(_env_file=None,
                   openai_api_key="openai-secret", anthropic_api_key="anthropic-secret", google_api_key="google-secret")
    identity = ModelIdentity(provider, "model-x")
    assert isinstance(make_chat_model(cfg, temperature=0, identity=identity), FakeChat)
    expected_key = {"openai": "api_key", "anthropic": "api_key", "google": "google_api_key"}[provider]
    assert calls == {"model": "model-x", "temperature": 0, expected_key: {
        "openai": "openai-secret", "anthropic": "anthropic-secret", "google": "google-secret"}[provider]}


def test_role_specific_provider_and_model_are_read_from_ui_config():
    cfg = Settings(_env_file=None)
    role_models = {"analyst": {"provider": "openai", "model": "gpt-test"},
                   "critic": {"provider": "anthropic", "model": "claude-test"}}
    assert model_identity(cfg, role="analyst", model_config=role_models).provider == "openai"
    assert model_identity(cfg, role="analyst", model_config=role_models).model == "gpt-test"
    assert model_identity(cfg, role="critic", model_config=role_models).provider == "anthropic"
    assert model_identity(cfg, role="critic", model_config=role_models).model == "claude-test"
    assert model_identity(cfg, role="retrospective", model_config=role_models).model == "gpt-4.1-mini"


def test_model_factory_rejects_unsupported_provider():
    with pytest.raises(ValueError, match="Unsupported model provider"):
        make_chat_model(Settings(_env_file=None), identity=ModelIdentity("unknown", "x"))
