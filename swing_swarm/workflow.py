import json
import math
import re
import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .config import Settings, get_settings
from .market_data import stock_snapshot
from .models import make_chat_model, model_identity
from .pricing import estimate_cost
from .risk import share_position


class ResearchState(TypedDict, total=False):
    symbols: list[str]
    risk_cap: float
    execution_cost_allowance: float
    market_rows: str
    candidate: str
    selected_symbol: str
    review: str
    telemetry: list[dict]
    transcript: list[dict]
    model_config: dict
    option_approval: str
    model_pricing: dict
    candidate_symbols: list[str]
    fallback_symbol: str
    candidate_statuses: dict
    candidate_reasons: dict
    candidate_prices: dict
    candidate_as_of: dict
    position_plan: dict


def build_weekly_graph(settings: Settings | None = None, data_loader=stock_snapshot):
    cfg = settings or get_settings()

    def scan(state: ResearchState):
        rows = data_loader(state.get("symbols"), cfg)
        if rows.empty:
            return {"market_rows": "No usable stock market data was returned. Check Alpaca credentials, data subscription, and eligible-universe coverage.",
                    "candidate_symbols": [], "fallback_symbol": "", "candidate_statuses": {},
                    "candidate_reasons": {}, "candidate_prices": {}, "candidate_as_of": {}}
        rows = rows.head(12).copy()
        symbols = rows["symbol"].astype(str).str.upper().tolist()
        if "screen_status" in rows:
            row_statuses = rows["screen_status"]
        elif "screen_pass" in rows:
            row_statuses = rows["screen_pass"].map({True: "qualified", False: "riskier fallback"})
        else:
            row_statuses = ["qualified"] * len(rows)
        statuses = dict(zip(symbols, row_statuses))
        reasons = dict(zip(symbols, rows["screen_reasons"] if "screen_reasons" in rows else ["screen details unavailable"] * len(rows)))
        prices = dict(zip(symbols, rows["price"])) if "price" in rows else {}
        as_of = dict(zip(symbols, rows["as_of"])) if "as_of" in rows else {}
        return {"market_rows": rows.to_json(orient="records"), "candidate_symbols": symbols,
                "fallback_symbol": symbols[0], "candidate_statuses": statuses,
                "candidate_reasons": reasons, "candidate_prices": prices, "candidate_as_of": as_of}

    def analyze(state: ResearchState):
        allowed_symbols = state.get("candidate_symbols", [])
        if not allowed_symbols:
            return {"candidate": "No candidate: the scan returned no usable market data, so there is no evidence-based symbol to select.",
                    "telemetry": [], "transcript": []}
        prompt = ("You are a market research assistant, not an execution agent. Analyze this weekly U.S. stock screen. "
                  "The scan rotates through Alpaca's active tradable NYSE/NASDAQ/AMEX equities and uses exchange/name "
                  "filters to remove OTC listings and likely ETFs, funds, warrants, preferred securities, and similar "
                  "instruments. It screens for liquid "
                  "trend-continuation setups: price above rising 20/50-day averages, positive but not extreme 20-day "
                  "momentum, and price near its recent high. The list includes the best-ranked passing setups, or "
                  "riskier fallback names if none pass. Review only the supplied candidates; do not "
                  "substitute famous mega-cap names, favor a company for brand familiarity, or invent symbols. "
                  "Choose exactly one candidate from the supplied symbols even if the setup is weak; do not return null "
                  "or abstain just because the screen is unattractive. If using a riskier fallback, label it prominently, "
                  "state every failed screen criterion, and lower your confidence. Do not claim it passed. This is a "
                  "research choice, not a claim that a trade is safe or profitable. These are technical price/volume "
                  "signals, not fundamental valuation and cannot tell whether a stock is fairly priced. "
                  "Return concise JSON with exactly one `candidate_symbol` from the supplied list, `instrument` set to `shares`, "
                  "and numeric `stop_price` below the latest scan price, plus screen status, rationale, risks, invalidation, "
                  "and evidence gaps. Use the latest scan price as the entry reference and give a specific stop based on the setup. "
                  "Options cannot be sized because this scan has no option-chain quotes; do not propose an options order. "
                  "Do not claim certainty. "
                  f"Configured Fidelity options approval: {state.get('option_approval', 'none')}. "
                  "Respect the maximum planned loss in USD; do not increase size or weaken risk limits to force a trade. "
                  "Never place or simulate an order.\n"
                  f"Risk cap USD: {state.get('risk_cap')}\nRound-trip fees/slippage reserve USD: {state.get('execution_cost_allowance', 1.0)}\n"
                  f"Scan data: {state.get('market_rows')}")
        identity = model_identity(cfg, role="analyst", model_config=state.get("model_config"))
        model = make_chat_model(cfg, role="analyst", identity=identity)
        started = time.perf_counter()
        response = model.invoke(prompt)
        elapsed = (time.perf_counter() - started) * 1000
        usage = getattr(response, "usage_metadata", {}) or {}
        model_answer = str(response.content)
        payload = _parse_json_payload(model_answer)
        screen_pass_symbols = [symbol for symbol in allowed_symbols
                               if state.get("candidate_statuses", {}).get(symbol) == "qualified"]
        allowed_choices = screen_pass_symbols or allowed_symbols
        selected_symbol = _resolve_candidate(model_answer, allowed_choices)
        fallback_used = selected_symbol is None
        selected_symbol = selected_symbol or next(symbol for symbol in allowed_symbols
                                                  if symbol in allowed_choices)
        status = state.get("candidate_statuses", {}).get(selected_symbol, "riskier fallback")
        reasons = state.get("candidate_reasons", {}).get(selected_symbol, "screen details unavailable")
        position_plan = _validate_share_plan(payload, selected_symbol, fallback_used,
                                             state.get("candidate_prices", {}).get(selected_symbol),
                                             state.get("candidate_as_of", {}).get(selected_symbol),
                                             float(state.get("risk_cap", 0)),
                                             float(state.get("execution_cost_allowance", 1.0)))
        resolution = (f"\n\nRequired candidate selection: {selected_symbol} ({status}). Screen notes: {reasons}. "
                      + ("The agent did not return a valid listed candidate, so the system assigned the highest-ranked available candidate. Treat this as a forced research fallback; inspect the screen failure reasons and do not assume it is trade-ready."
                         if fallback_used else "Selected by the analyst from the validated scan candidates.")
                      + f"\nDeterministic position validation: {json.dumps(position_plan)}")
        resolved_answer = model_answer + resolution
        price = state.get("model_pricing", {}).get("analyst", {})
        estimated = estimate_cost(usage, price)
        telemetry = [{"agent": "analyst", "provider": identity.provider, "model": identity.model,
                      "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                      "latency_ms": elapsed, "estimated_cost": estimated,
                      "pricing_source": price.get("source"), "pricing_updated_at": price.get("updated_at"),
                      "pricing_stale": price.get("stale", False)}]
        transcript = list(state.get("transcript", []))
        transcript.append({"agent": "analyst", "provider": identity.provider, "model": identity.model,
                           "prompt": prompt, "response": resolved_answer, "model_response": model_answer,
                           "selected_symbol": selected_symbol, "system_fallback": fallback_used,
                           "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                           "latency_ms": elapsed})
        return {"candidate": resolved_answer, "selected_symbol": selected_symbol,
                "position_plan": position_plan,
                "telemetry": telemetry, "transcript": transcript}

    def critique(state: ResearchState):
        if not state.get("candidate_symbols"):
            return {"review": "Skipped: no usable market data was available for this run.",
                    "telemetry": list(state.get("telemetry", [])),
                    "transcript": list(state.get("transcript", []))}
        identity = model_identity(cfg, role="critic", model_config=state.get("model_config"))
        model = make_chat_model(cfg, role="critic", identity=identity)
        prompt = ("Audit this draft for factual gaps, option approval assumptions, undefined or excessive loss, "
                  "missing costs, and unsupported confidence. The assigned research candidate must remain named in "
                  "your review. If it is not trade-ready, label it not trade-ready and explain why; do not erase it "
                  "or replace it with null. Do not create an order.\n"
                  f"Draft: {state.get('candidate')}\nRisk cap: {state.get('risk_cap')}\n"
                  f"Deterministic position validation: {state.get('position_plan')}")
        started = time.perf_counter()
        response = model.invoke(prompt)
        usage = getattr(response, "usage_metadata", {}) or {}
        price = state.get("model_pricing", {}).get("critic", {})
        estimated = estimate_cost(usage, price)
        telemetry = list(state.get("telemetry", []))
        telemetry.append({"agent": "risk_critic", "provider": identity.provider, "model": identity.model,
                          "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                          "latency_ms": (time.perf_counter() - started) * 1000, "estimated_cost": estimated,
                          "pricing_source": price.get("source"), "pricing_updated_at": price.get("updated_at"),
                          "pricing_stale": price.get("stale", False)})
        answer = str(response.content)
        transcript = list(state.get("transcript", []))
        transcript.append({"agent": "risk_critic", "provider": identity.provider, "model": identity.model,
                           "prompt": prompt, "response": answer, "input_tokens": usage.get("input_tokens"),
                           "output_tokens": usage.get("output_tokens"),
                           "latency_ms": (time.perf_counter() - started) * 1000})
        return {"review": answer, "telemetry": telemetry, "transcript": transcript}

    graph = StateGraph(ResearchState)
    graph.add_node("scan", scan)
    graph.add_node("analyze", analyze)
    graph.add_node("critique", critique)
    graph.add_edge(START, "scan")
    graph.add_edge("scan", "analyze")
    graph.add_edge("analyze", "critique")
    graph.add_edge("critique", END)
    return graph.compile()


def _resolve_candidate(response: str, allowed_symbols: list[str]) -> str | None:
    """Accept only an explicit model choice from supplied symbols; otherwise use ranked fallback."""
    try:
        payload = _parse_json_payload(response)
        if isinstance(payload, dict):
            value = payload.get("candidate_symbol", payload.get("symbol"))
            if value is None:
                return None
            symbol = str(value).strip().upper()
            return symbol if symbol in allowed_symbols else None
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    matches = []
    for symbol in allowed_symbols:
        match = re.search(rf"(?<![A-Z0-9]){re.escape(symbol)}(?![A-Z0-9])", response, re.IGNORECASE)
        if match:
            matches.append((match.start(), symbol))
    return min(matches)[1] if matches else None


def _parse_json_payload(response: str) -> dict | None:
    start, end = response.find("{"), response.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(response[start:end + 1])
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    return payload if isinstance(payload, dict) else None


def _validate_share_plan(payload: dict | None, selected_symbol: str, system_fallback: bool,
                         market_price, market_as_of, risk_cap: float, cost_allowance: float) -> dict:
    """Calculate share size deterministically; never trust a model-proposed quantity."""
    if system_fallback or not payload or str(payload.get("candidate_symbol", "")).strip().upper() != selected_symbol:
        return {"status": "not_validated", "reason": "No valid analyst JSON for the selected candidate."}
    if str(payload.get("instrument", "")).lower() != "shares":
        return {"status": "not_validated", "reason": "Only share positions can be sized; no option-chain quote is available."}
    try:
        entry = float(market_price)
        stop = float(payload["stop_price"])
    except (KeyError, TypeError, ValueError):
        return {"status": "not_validated", "reason": "No verified scan price or numeric stop_price is available."}
    if not all(math.isfinite(value) for value in (entry, stop, risk_cap, cost_allowance)) or cost_allowance < 0:
        return {"status": "not_validated", "reason": "Risk inputs must be finite numbers and cost allowance cannot be negative."}
    sizing = share_position(risk_cap, entry, stop, estimated_costs=cost_allowance)
    return {"status": "within_cap" if sizing.allowed else "not_validated",
            "symbol": selected_symbol, "instrument": "shares", "entry_reference_price": entry,
            "stop_price": stop, "quantity_shares": sizing.units,
            "notional_usd": round(sizing.units * entry, 2),
            "planned_stop_loss_with_reserve_usd": round(sizing.max_loss, 2),
            "market_data_as_of": str(market_as_of or "unknown"),
            "risk_cap_usd": risk_cap, "round_trip_cost_allowance_usd": cost_allowance,
            "reason": sizing.reason if sizing.allowed else "No whole-share position fits the cap, or entry/stop prices are invalid."}


def run_weekly(risk_cap: float, symbols: list[str] | None = None, settings: Settings | None = None,
               model_pricing: dict | None = None, option_approval: str = "none",
               model_config: dict | None = None, execution_cost_allowance: float = 1.0):
    cfg = settings or get_settings()
    state = {"risk_cap": risk_cap, "execution_cost_allowance": execution_cost_allowance,
             "symbols": symbols, "telemetry": [],
             "transcript": [], "option_approval": option_approval, "model_config": model_config or {}}
    state["model_pricing"] = model_pricing or {}
    return build_weekly_graph(cfg).invoke(state)
