from types import SimpleNamespace

from swing_swarm.config import Settings
from swing_swarm.improvements import propose_improvement


class FakeModel:
    def invoke(self, prompt):
        assert "Never recommend increasing risk" in prompt
        assert "needs_improvement" in prompt
        assert "risk/sizing" in prompt
        return SimpleNamespace(content="reviewable diff", usage_metadata={"input_tokens": 10, "output_tokens": 5})


def test_retrospective_returns_proposal_and_usage(monkeypatch):
    import swing_swarm.improvements as improvements

    cfg = Settings(_env_file=None)
    roles = {"retrospective": {"provider": "google", "model": "gemini-test"}}
    monkeypatch.setattr(improvements, "make_chat_model", lambda settings, role, identity: FakeModel())
    monkeypatch.setattr(improvements, "model_identity", lambda settings, role, model_config=None: SimpleNamespace(provider="google", model="gemini-test"))
    proposal, telemetry = propose_improvement(
        [{"result": "previous run", "transcript": [{"agent": "risk_critic"}],
          "feedback": {"rating": "needs_improvement", "category": "risk/sizing"}}],
        [{"agent": "analyst"}], cfg,
        {"retrospective": {"known": True, "input_cost_per_million": 1,
                           "output_cost_per_million": 2, "source": "catalog", "updated_at": "today"}}, roles)
    assert proposal == "reviewable diff"
    assert telemetry["agent"] == "retrospective"
    assert telemetry["estimated_cost"] == 0.00002
    assert telemetry["latency_ms"] >= 0


def test_retrospective_cost_is_unpriced_without_usage_or_rates(monkeypatch):
    import swing_swarm.improvements as improvements

    monkeypatch.setattr(improvements, "make_chat_model", lambda settings, role, identity: SimpleNamespace(invoke=lambda prompt: SimpleNamespace(content="draft", usage_metadata={})))
    proposal, telemetry = propose_improvement([], [], Settings(_env_file=None))
    assert proposal == "draft"
    assert telemetry["estimated_cost"] is None
