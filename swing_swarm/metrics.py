import pandas as pd


def trade_metrics(trades: list[dict]) -> dict[str, float | int]:
    closed = [t for t in trades if t.get("exit") is not None]
    rows = []
    for t in closed:
        direction = 1 if str(t.get("direction", "long")).lower() == "long" else -1
        multiplier = 100 if t.get("instrument") == "option" else 1
        gross = (float(t["exit"]) - float(t["entry"])) * float(t["quantity"]) * multiplier * direction
        costs = float(t.get("fees") or 0) + float(t.get("slippage") or 0)
        tax = float(t.get("tax_adjustment") or 0)
        rows.append({"net_before_tax": gross - costs, "after_costs_and_tax": gross - costs - tax,
                     "deployed": float(t.get("deployed") or 0)})
    if not rows:
        return {"closed_trades": 0, "net_profit_after_costs_and_tax": 0.0, "average_profit_per_trade": 0.0,
                "average_return_per_trade_pct": 0.0, "average_weekly_profit": 0.0}
    df = pd.DataFrame(rows)
    df["return_pct"] = df.apply(lambda r: (r.after_costs_and_tax / r.deployed * 100) if r.deployed else 0, axis=1)
    df["closed_at"] = [str(t.get("closed_at") or "") for t in closed]
    df["week"] = pd.to_datetime(df["closed_at"], errors="coerce").dt.to_period("W")
    weekly = df.dropna(subset=["week"]).groupby("week")["after_costs_and_tax"].sum()
    if len(weekly):
        full_weeks = pd.period_range(weekly.index.min(), weekly.index.max(), freq="W")
        weekly = weekly.reindex(full_weeks, fill_value=0)
    return {"closed_trades": len(df), "net_profit_after_costs_and_tax": float(df.after_costs_and_tax.sum()),
            "average_profit_per_trade": float(df.after_costs_and_tax.mean()),
            "average_return_per_trade_pct": float(df.return_pct.mean()),
            "average_weekly_profit": float(weekly.mean()) if len(weekly) else 0.0}


def telemetry_metrics(rows: list[dict]) -> dict[str, float | int | None]:
    costs = [float(x["estimated_cost"]) for x in rows
             if x.get("estimated_cost") is not None and x.get("pricing_source")]
    inp = [int(x["input_tokens"]) for x in rows if x.get("input_tokens") is not None]
    out = [int(x["output_tokens"]) for x in rows if x.get("output_tokens") is not None]
    unpriced = len(rows) - len(costs)
    total_cost = sum(costs) if rows and not unpriced else None
    return {"agent_calls": len(rows), "estimated_model_cost": total_cost,
            "known_cost_subtotal": sum(costs) if costs else None, "unpriced_calls": unpriced,
            "stale_pricing_calls": sum(bool(x.get("pricing_stale")) for x in rows),
            "input_tokens": sum(inp), "output_tokens": sum(out),
            "average_latency_ms": sum(float(x["latency_ms"]) for x in rows if x.get("latency_ms") is not None) / max(1, sum(x.get("latency_ms") is not None for x in rows))}


def feedback_metrics(rows: list[dict], total_runs: int | None = None) -> dict[str, float | int | None]:
    reviewed = len(rows)
    needs_improvement = sum(row.get("rating") == "needs_improvement" for row in rows)
    return {"reviewed_runs": reviewed, "needs_improvement_runs": needs_improvement,
            "correction_rate_pct": (needs_improvement / reviewed * 100) if reviewed else None,
            "unreviewed_runs": max(0, total_runs - reviewed) if total_runs is not None else None,
            "review_coverage_pct": (reviewed / total_runs * 100) if total_runs else None}


def feedback_trend(rows: list[dict]) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame(columns=["week", "reviewed_runs", "needs_improvement_runs", "correction_rate_pct"])
    frame = pd.DataFrame(rows)
    dates = frame.get("run_created_at", frame.get("created_at"))
    frame["week"] = pd.to_datetime(dates, errors="coerce", utc=True).dt.tz_localize(None).dt.to_period("W")
    frame["needs_improvement"] = frame["rating"].eq("needs_improvement").astype(int)
    grouped = frame.dropna(subset=["week"]).groupby("week")["needs_improvement"].agg(["count", "sum"]).reset_index()
    grouped = grouped.rename(columns={"count": "reviewed_runs", "sum": "needs_improvement_runs"})
    grouped["correction_rate_pct"] = grouped["needs_improvement_runs"] / grouped["reviewed_runs"] * 100
    grouped["week"] = grouped["week"].astype(str)
    return grouped
