import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class Store:
    def __init__(self, path: Path | str):
        self.path = str(path)
        self.initialize()

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def initialize(self):
        with self.connect() as con:
            con.executescript("""
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs (
              id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, result TEXT NOT NULL,
              telemetry TEXT NOT NULL DEFAULT '{}', transcript TEXT NOT NULL DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS trades (
              id INTEGER PRIMARY KEY, opened_at TEXT NOT NULL, closed_at TEXT,
              symbol TEXT NOT NULL, instrument TEXT NOT NULL, strategy TEXT NOT NULL,
              direction TEXT NOT NULL, quantity REAL NOT NULL, entry REAL NOT NULL,
              exit REAL, deployed REAL NOT NULL, fees REAL NOT NULL DEFAULT 0,
              slippage REAL NOT NULL DEFAULT 0, tax_adjustment REAL NOT NULL DEFAULT 0,
              notes TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS telemetry (
              id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, run_id INTEGER,
              agent TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL,
              input_tokens INTEGER, output_tokens INTEGER, latency_ms REAL,
              estimated_cost REAL, skill_usage TEXT NOT NULL DEFAULT '[]',
              pricing_source TEXT, pricing_updated_at TEXT, pricing_stale INTEGER
            );
            CREATE TABLE IF NOT EXISTS run_feedback (
              id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL UNIQUE, rating TEXT NOT NULL,
              category TEXT NOT NULL DEFAULT '', notes TEXT NOT NULL DEFAULT '',
              created_at TEXT NOT NULL,
              CHECK (rating IN ('acceptable', 'needs_improvement'))
            );
            CREATE TABLE IF NOT EXISTS improvement_proposals (
              id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, proposal TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'proposed',
              CHECK (status IN ('proposed', 'applied', 'declined'))
            );
            """)
            columns = {row["name"] for row in con.execute("PRAGMA table_info(runs)")}
            if "transcript" not in columns:
                con.execute("ALTER TABLE runs ADD COLUMN transcript TEXT NOT NULL DEFAULT '[]'")
            telemetry_columns = {row["name"] for row in con.execute("PRAGMA table_info(telemetry)")}
            if "pricing_source" not in telemetry_columns:
                con.execute("ALTER TABLE telemetry ADD COLUMN pricing_source TEXT")
            if "pricing_updated_at" not in telemetry_columns:
                con.execute("ALTER TABLE telemetry ADD COLUMN pricing_updated_at TEXT")
            if "pricing_stale" not in telemetry_columns:
                con.execute("ALTER TABLE telemetry ADD COLUMN pricing_stale INTEGER")

    def get_setting(self, key: str, default: Any = None):
        with self.connect() as con:
            row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value: Any):
        with self.connect() as con:
            con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, json.dumps(value)))

    def add_trade(self, trade: dict[str, Any]):
        fields = ["opened_at", "closed_at", "symbol", "instrument", "strategy", "direction", "quantity", "entry", "exit", "deployed", "fees", "slippage", "tax_adjustment", "notes"]
        values = [trade.get(k) for k in fields]
        if not values[0]: values[0] = datetime.now(timezone.utc).isoformat()
        for field, default in {"fees": 0, "slippage": 0, "tax_adjustment": 0, "notes": ""}.items():
            if values[fields.index(field)] is None:
                values[fields.index(field)] = default
        with self.connect() as con:
            con.execute(f"INSERT INTO trades({','.join(fields)}) VALUES({','.join('?' for _ in fields)})", values)

    def trades(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM trades ORDER BY opened_at DESC")]

    def add_run(self, result: str, telemetry: dict[str, Any] | None = None,
                transcript: list[dict[str, Any]] | None = None):
        with self.connect() as con:
            cur = con.execute("INSERT INTO runs(created_at,result,telemetry,transcript) VALUES(?,?,?,?)",
                              (datetime.now(timezone.utc).isoformat(), result, json.dumps(telemetry or {}),
                               json.dumps(transcript or [])))
            return cur.lastrowid

    def runs(self):
        with self.connect() as con:
            runs = [dict(row) for row in con.execute("SELECT * FROM runs ORDER BY id DESC")]
            feedback = {row["run_id"]: dict(row) for row in con.execute("SELECT * FROM run_feedback")}
        for run in runs:
            run["telemetry"] = json.loads(run["telemetry"] or "{}")
            run["transcript"] = json.loads(run.get("transcript") or "[]")
            run["feedback"] = feedback.get(run["id"])
        return runs

    def save_feedback(self, run_id: int, rating: str, category: str = "", notes: str = ""):
        if rating not in {"acceptable", "needs_improvement"}:
            raise ValueError("rating must be 'acceptable' or 'needs_improvement'")
        with self.connect() as con:
            con.execute("""INSERT INTO run_feedback(run_id,rating,category,notes,created_at)
                VALUES(?,?,?,?,?) ON CONFLICT(run_id) DO UPDATE SET rating=excluded.rating,
                category=excluded.category, notes=excluded.notes, created_at=excluded.created_at""",
                (run_id, rating, category, notes, datetime.now(timezone.utc).isoformat()))

    def feedback_for_run(self, run_id: int):
        with self.connect() as con:
            row = con.execute("SELECT * FROM run_feedback WHERE run_id=?", (run_id,)).fetchone()
        return dict(row) if row else None

    def feedback(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute("""SELECT f.*, r.created_at AS run_created_at
                FROM run_feedback f JOIN runs r ON r.id=f.run_id ORDER BY f.created_at""")]

    def add_improvement_proposal(self, proposal: str):
        with self.connect() as con:
            cur = con.execute("INSERT INTO improvement_proposals(created_at,proposal) VALUES(?,?)",
                              (datetime.now(timezone.utc).isoformat(), proposal))
            return cur.lastrowid

    def improvement_proposals(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM improvement_proposals ORDER BY id DESC")]

    def set_improvement_status(self, proposal_id: int, status: str):
        if status not in {"proposed", "applied", "declined"}:
            raise ValueError("status must be proposed, applied, or declined")
        with self.connect() as con:
            cur = con.execute("UPDATE improvement_proposals SET status=? WHERE id=?", (status, proposal_id))
            if not cur.rowcount:
                raise ValueError(f"No improvement proposal with id {proposal_id}")

    def add_telemetry(self, **item):
        fields = ["created_at", "run_id", "agent", "provider", "model", "input_tokens", "output_tokens", "latency_ms", "estimated_cost", "skill_usage", "pricing_source", "pricing_updated_at", "pricing_stale"]
        item.setdefault("created_at", datetime.now(timezone.utc).isoformat())
        item["skill_usage"] = json.dumps(item.get("skill_usage", []))
        with self.connect() as con:
            con.execute(f"INSERT INTO telemetry({','.join(fields)}) VALUES({','.join('?' for _ in fields)})", [item.get(k) for k in fields])

    def telemetry(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute("SELECT * FROM telemetry ORDER BY id DESC")]
