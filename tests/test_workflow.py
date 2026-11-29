from types import SimpleNamespace

import pandas as pd
import pytest

from swing_swarm.config import Settings
from swing_swarm.workflow import build_weekly_graph, run_weekly


class FakeModel:
    def __init__(self, role, calls):
        self.role = role
        self.calls = calls

    def invoke(self, prompt):
        self.calls.append((self.role, prompt))
        content = '{"candidate_symbol":"AAPL","rationale":"best available","confidence":"medium"}' if self.role == "analyst" else "critic response"
        return SimpleNamespace(content=content, usage_metadata={"input_tokens": 100, "output_tokens": 20})


def test_weekly_graph_runs_scan_analyst_and_critic_and_tracks_cost(monkeypatch):
    import swing_swarm.workflow as workflow

    calls = []
    monkeypatch.setattr(workflow, "make_chat_model", lambda cfg, role, identity: FakeModel(role, calls))
    monkeypatch.setattr(workflow, "model_identity", lambda cfg, role, model_config=None: SimpleNamespace(
        provider="openai" if role == "analyst" else "anthropic", model=f"{role}-m"))
    settings = Settings(_env_file=None)
    bars = pd.DataFrame([{"symbol": "AAPL", "price": 100, "avg_volume_20d": 1000}])
    graph = build_weekly_graph(settings, data_loader=lambda symbols, cfg: bars)
    result = graph.invoke({"symbols": ["AAPL"], "risk_cap": 25, "option_approval": "none",
                           "model_pricing": {
                               "analyst": {"known": True, "input_cost_per_million": 1,
                                           "output_cost_per_million": 2, "source": "catalog", "updated_at": "today"},
                               "critic": {"known": True, "input_cost_per_million": 3,
                                          "output_cost_per_million": 4, "source": "catalog", "updated_at": "today"}}})
    assert result["selected_symbol"] == "AAPL"
    assert "AAPL" in result["candidate"]
    assert result["review"] == "critic response"
    assert len(result["telemetry"]) == 2
    assert [item["agent"] for item in result["transcript"]] == ["analyst", "risk_critic"]
    assert "Scan data:" in result["transcript"][0]["prompt"]
    assert result["transcript"][1]["response"] == "critic response"
    assert result["telemetry"][0]["provider"] == "openai"
    assert result["telemetry"][0]["estimated_cost"] == pytest.approx(0.00014)
    assert result["telemetry"][1]["estimated_cost"] == pytest.approx(0.00038)
    assert result["telemetry"][0]["pricing_source"] == "catalog"
    assert "trend-continuation" in calls[0][1]
    assert "do not return null" in calls[0][1]
    assert "If none, recommend shares only" in calls[0][1]
    assert "Risk cap USD: 25" in calls[0][1]


def test_weekly_workflow_cannot_select_a_candidate_without_market_data(monkeypatch):
    import swing_swarm.workflow as workflow

    calls = []
    monkeypatch.setattr(workflow, "make_chat_model", lambda cfg, role, identity: FakeModel(role, calls))
    original_graph = workflow.build_weekly_graph
    monkeypatch.setattr(workflow, "build_weekly_graph", lambda cfg: original_graph(cfg, data_loader=lambda symbols, cfg: pd.DataFrame()))
    result = run_weekly(25, settings=Settings(_env_file=None), symbols=["AAPL"])
    empty_graph = build_weekly_graph(Settings(_env_file=None), data_loader=lambda symbols, cfg: pd.DataFrame())
    empty_result = empty_graph.invoke({"risk_cap": 25, "symbols": ["AAPL"]})
    assert calls == []
    assert empty_result["candidate"].startswith("No candidate: the scan returned no usable market data")
    assert empty_result["review"].startswith("Skipped: no usable market data")
    assert result["candidate"].startswith("No candidate: the scan returned no usable market data")


def test_weekly_workflow_assigns_ranked_fallback_when_agent_returns_null(monkeypatch):
    import swing_swarm.workflow as workflow

    class NullModel:
        def invoke(self, prompt):
            return SimpleNamespace(content='{"candidate_symbol": null, "rationale": "none"}',
                                   usage_metadata={"input_tokens": 10, "output_tokens": 4})

    monkeypatch.setattr(workflow, "make_chat_model", lambda cfg, role, identity: NullModel() if role == "analyst" else FakeModel(role, []))
    graph = build_weekly_graph(Settings(_env_file=None), data_loader=lambda symbols, cfg: pd.DataFrame([
        {"symbol": "ABC", "screen_pass": False, "screen_status": "riskier fallback", "screen_reasons": "weak trend"}
    ]))
    result = graph.invoke({"risk_cap": 25, "model_pricing": {}})
    assert result["selected_symbol"] == "ABC"
    assert "forced research fallback" in result["candidate"]
    assert result["transcript"][0]["system_fallback"]
    assert result["review"] == "critic response"


def test_weekly_graph_surfaces_data_loader_errors():
    graph = build_weekly_graph(Settings(_env_file=None), data_loader=lambda symbols, cfg: (_ for _ in ()).throw(RuntimeError("data down")))
    with pytest.raises(RuntimeError, match="data down"):
        graph.invoke({"risk_cap": 5, "symbols": ["AAPL"]})
