from pathlib import Path
from types import SimpleNamespace

from swing_swarm.config import Settings
from swing_swarm.store import Store


def test_scheduler_run_once_persists_result_and_agent_telemetry(monkeypatch, tmp_path: Path):
    import swing_swarm.scheduler as scheduler

    cfg = Settings(_env_file=None, db_path=tmp_path / "runs.sqlite3")
    monkeypatch.setattr(scheduler, "get_settings", lambda: cfg)
    monkeypatch.setattr(scheduler, "prices_for_roles", lambda config: {})
    monkeypatch.setattr(scheduler, "run_weekly", lambda *args, **kwargs: {"candidate": "draft", "review": "critique", "telemetry": [
        {"agent": "analyst", "provider": "test", "model": "m", "input_tokens": 1, "output_tokens": 2,
         "latency_ms": 3, "estimated_cost": 0.01}]})
    scheduler.run_once()
    store = Store(cfg.db_path)
    assert "draft" in store.runs()[0]["result"]
    assert store.telemetry()[0]["agent"] == "analyst"


def test_scheduler_run_once_saves_failure(monkeypatch, tmp_path: Path):
    import swing_swarm.scheduler as scheduler

    cfg = Settings(_env_file=None, db_path=tmp_path / "failed.sqlite3")
    monkeypatch.setattr(scheduler, "get_settings", lambda: cfg)
    monkeypatch.setattr(scheduler, "prices_for_roles", lambda config: {})
    monkeypatch.setattr(scheduler, "run_weekly", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("provider failed")))
    scheduler.run_once()
    assert "FAILED" in Store(cfg.db_path).runs()[0]["result"]


def test_scheduler_main_registers_local_sunday_job(monkeypatch):
    import swing_swarm.scheduler as scheduler

    observed = {}

    class FakeScheduler:
        def __init__(self, timezone):
            observed["timezone"] = timezone

        def add_job(self, function, trigger, **kwargs):
            observed.update({"function": function, "trigger": trigger, **kwargs})

        def start(self):
            observed["started"] = True

    monkeypatch.setattr(scheduler, "BlockingScheduler", FakeScheduler)
    scheduler.main()
    assert observed["trigger"] == "cron"
    assert observed["day_of_week"] == "sun"
    assert observed["hour"] == 9 and observed["minute"] == 0
    assert observed["started"]
