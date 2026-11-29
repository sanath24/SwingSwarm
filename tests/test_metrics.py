import pytest

from swing_swarm.metrics import feedback_metrics, feedback_trend, telemetry_metrics, trade_metrics


def test_trade_metrics_include_costs_tax_and_option_multiplier():
    trades = [
        {"exit": 55, "entry": 50, "quantity": 2, "instrument": "stock", "direction": "long",
         "fees": 1, "slippage": 2, "tax_adjustment": 1, "deployed": 100, "closed_at": "2026-11-01"},
        {"exit": 2.5, "entry": 1.5, "quantity": 1, "instrument": "option", "direction": "long",
         "fees": 1, "slippage": 0, "tax_adjustment": 0, "deployed": 150, "closed_at": "2026-11-08"},
        {"exit": None, "entry": 100, "quantity": 1, "instrument": "stock", "deployed": 100},
    ]
    metrics = trade_metrics(trades)
    assert metrics["closed_trades"] == 2
    assert metrics["net_profit_after_costs_and_tax"] == 105
    assert metrics["average_profit_per_trade"] == 52.5
    assert metrics["average_return_per_trade_pct"] == 36
    assert metrics["average_weekly_profit"] == 52.5


def test_trade_metrics_empty_and_zero_deployed():
    assert trade_metrics([])["closed_trades"] == 0
    result = trade_metrics([{"exit": 12, "entry": 10, "quantity": 1, "deployed": 0, "closed_at": None}])
    assert result["average_return_per_trade_pct"] == 0
    assert result["average_weekly_profit"] == 0


def test_telemetry_reports_unknown_cost_and_aggregates_known_values():
    assert telemetry_metrics([])["estimated_model_cost"] is None
    result = telemetry_metrics([
        {"estimated_cost": 0.01, "pricing_source": "catalog", "input_tokens": 10, "output_tokens": 5, "latency_ms": 100, "pricing_stale": True},
        {"estimated_cost": None, "input_tokens": 2, "output_tokens": 3, "latency_ms": 300},
    ])
    assert result["estimated_model_cost"] is None
    assert result["known_cost_subtotal"] == 0.01
    assert result["unpriced_calls"] == 1
    assert result["stale_pricing_calls"] == 1
    assert result["input_tokens"] == 12
    assert result["output_tokens"] == 8
    assert result["average_latency_ms"] == 200
    fully_priced = telemetry_metrics([{"estimated_cost": 0.01, "pricing_source": "catalog"}])
    assert fully_priced["estimated_model_cost"] == 0.01


def test_feedback_correction_rate_is_lower_when_fewer_runs_need_changes():
    assert feedback_metrics([])["correction_rate_pct"] is None
    records = [
        {"rating": "needs_improvement", "run_created_at": "2026-11-02T00:00:00+00:00"},
        {"rating": "acceptable", "run_created_at": "2026-11-03T00:00:00+00:00"},
        {"rating": "acceptable", "run_created_at": "2026-11-10T00:00:00+00:00"},
    ]
    metrics = feedback_metrics(records)
    assert metrics["reviewed_runs"] == 3
    assert metrics["needs_improvement_runs"] == 1
    assert metrics["correction_rate_pct"] == pytest.approx(100 / 3)
    coverage = feedback_metrics(records, total_runs=5)
    assert coverage["unreviewed_runs"] == 2
    assert coverage["review_coverage_pct"] == 60
    trend = feedback_trend(records)
    assert list(trend["reviewed_runs"]) == [2, 1]
    assert list(trend["correction_rate_pct"]) == [50.0, 0.0]
