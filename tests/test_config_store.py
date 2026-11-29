from pathlib import Path

from swing_swarm.config import Settings
from swing_swarm.store import Store


def test_settings_use_broad_scan_by_default_without_user_watchlist():
    cfg = Settings(_env_file=None)
    assert not hasattr(cfg, "symbols")
    assert cfg.default_risk_cap > 0
    assert cfg.alpaca_paper


def test_store_settings_trade_runs_and_telemetry_round_trip(tmp_path: Path):
    store = Store(tmp_path / "journal.sqlite3")
    assert store.get_setting("missing", 12) == 12
    store.set_setting("risk_cap", 25.5)
    assert store.get_setting("risk_cap") == 25.5

    store.add_trade({"symbol": "AAPL", "instrument": "stock", "strategy": "shares", "direction": "long",
                     "quantity": 2, "entry": 100, "exit": None, "deployed": 200})
    store.add_trade({"opened_at": "2026-11-01T00:00:00+00:00", "closed_at": "2026-11-02",
                     "symbol": "MSFT", "instrument": "stock", "strategy": "shares", "direction": "long",
                     "quantity": 1, "entry": 10, "exit": 11, "deployed": 10})
    assert len(store.trades()) == 2
    assert store.trades()[0]["opened_at"]
    assert store.trades()[1]["closed_at"] == "2026-11-02"

    transcript = [{"agent": "analyst", "prompt": "look", "response": "draft"}]
    run_id = store.add_run("draft", {"step": "scan"}, transcript)
    assert store.runs()[0]["id"] == run_id
    assert store.runs()[0]["transcript"] == transcript
    assert store.runs()[0]["telemetry"] == {"step": "scan"}
    assert store.runs()[0]["feedback"] is None
    store.save_feedback(run_id, "needs_improvement", "risk or sizing", "The loss estimate was unclear.")
    assert store.feedback_for_run(run_id)["rating"] == "needs_improvement"
    assert store.runs()[0]["feedback"]["notes"] == "The loss estimate was unclear."
    store.save_feedback(run_id, "acceptable", "", "Updated review")
    assert store.feedback()[0]["rating"] == "acceptable"
    try:
        store.save_feedback(run_id, "bad-rating")
    except ValueError as error:
        assert "rating must" in str(error)
    else:
        raise AssertionError("invalid feedback rating should be rejected")
    store.add_telemetry(run_id=run_id, agent="analyst", provider="fake", model="fake-1",
                        input_tokens=5, output_tokens=7, latency_ms=3.0, estimated_cost=0.01,
                        pricing_source="catalog", pricing_updated_at="2026-11-29", pricing_stale=True)
    telemetry = store.telemetry()[0]
    assert telemetry["agent"] == "analyst"
    assert telemetry["skill_usage"] == "[]"
    assert telemetry["pricing_source"] == "catalog"
    assert telemetry["pricing_stale"] == 1

    proposal_id = store.add_improvement_proposal("Proposed prompt refinement")
    assert store.improvement_proposals()[0]["status"] == "proposed"
    store.set_improvement_status(proposal_id, "applied")
    assert store.improvement_proposals()[0]["status"] == "applied"
    try:
        store.set_improvement_status(proposal_id, "automatic")
    except ValueError as error:
        assert "status must" in str(error)
    else:
        raise AssertionError("invalid proposal status should be rejected")
    try:
        store.set_improvement_status(999, "declined")
    except ValueError as error:
        assert "No improvement proposal" in str(error)
    else:
        raise AssertionError("missing proposal should be rejected")


def test_store_migrates_legacy_runs_table(tmp_path: Path):
    import sqlite3

    legacy = tmp_path / "legacy.sqlite3"
    con = sqlite3.connect(legacy)
    con.execute("CREATE TABLE runs (id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, result TEXT NOT NULL, telemetry TEXT NOT NULL DEFAULT '{}')")
    con.execute("""CREATE TABLE telemetry (
        id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, run_id INTEGER,
        agent TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
        input_tokens INTEGER, output_tokens INTEGER, latency_ms REAL,
        estimated_cost REAL, skill_usage TEXT NOT NULL DEFAULT '[]')""")
    con.commit()
    con.close()
    store = Store(legacy)
    assert store.add_run("old schema migrated")
    assert store.runs()[0]["transcript"] == []
    store.add_telemetry(agent="analyst", provider="openai", model="m", pricing_stale=False)
    assert store.telemetry()[0]["pricing_stale"] == 0
