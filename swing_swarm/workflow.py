import time
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from .config import Settings, get_settings
from .market_data import stock_snapshot
from .models import make_chat_model, model_identity


class ResearchState(TypedDict, total=False):
    symbols: list[str]
    risk_cap: float
    market_rows: str
    candidate: str
    review: str
    telemetry: list[dict]
    transcript: list[dict]
    model_config: dict
    input_cost_per_million: float
    output_cost_per_million: float
    option_approval: str
    openai_input_cost_per_million: float
    openai_output_cost_per_million: float
    anthropic_input_cost_per_million: float
    anthropic_output_cost_per_million: float
    google_input_cost_per_million: float
    google_output_cost_per_million: float


def build_weekly_graph(settings: Settings | None = None, data_loader=stock_snapshot):
    cfg = settings or get_settings()

    def scan(state: ResearchState):
        rows = data_loader(state.get("symbols") or cfg.symbols, cfg)
        if rows.empty: return {"market_rows": "No market data returned. Check credentials, subscription, and watchlist."}
        return {"market_rows": rows.head(12).to_json(orient="records")}

    def analyze(state: ResearchState):
        prompt = ("You are a market research assistant, not an execution agent. Analyze this weekly U.S. stock scan. "
                  "Return a concise JSON research draft with candidate symbol or null, rationale, risks, invalidation, "
                  "suggested instrument (shares or, only when enabled by account approval, an allowed options structure), entry idea, exit/invalidation, "
                  "and evidence gaps. Do not claim certainty. Options must be long calls/puts or defined-risk debit spreads. "
                  f"Configured Fidelity options approval: {state.get('option_approval', 'none')}. If none, recommend shares only. "
                  "Respect the maximum planned loss in USD and state when inputs are insufficient. Never place or simulate an order.\n"
                  f"Risk cap USD: {state.get('risk_cap')}\nScan data: {state.get('market_rows')}")
        identity = model_identity(cfg, role="analyst", model_config=state.get("model_config"))
        model = make_chat_model(cfg, role="analyst", identity=identity)
        started = time.perf_counter()
        response = model.invoke(prompt)
        elapsed = (time.perf_counter() - started) * 1000
        usage = getattr(response, "usage_metadata", {}) or {}
        in_rate = float(state.get(f"{identity.provider}_input_cost_per_million", 0) or 0)
        out_rate = float(state.get(f"{identity.provider}_output_cost_per_million", 0) or 0)
        estimated = None if not in_rate or not out_rate or "input_tokens" not in usage or "output_tokens" not in usage else (float(usage["input_tokens"]) * in_rate + float(usage["output_tokens"]) * out_rate) / 1_000_000
        telemetry = [{"agent": "analyst", "provider": identity.provider, "model": identity.model,
                      "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                      "latency_ms": elapsed, "estimated_cost": estimated}]
        answer = str(response.content)
        transcript = list(state.get("transcript", []))
        transcript.append({"agent": "analyst", "provider": identity.provider, "model": identity.model,
                           "prompt": prompt, "response": answer, "input_tokens": usage.get("input_tokens"),
                           "output_tokens": usage.get("output_tokens"), "latency_ms": elapsed})
        return {"candidate": answer, "telemetry": telemetry, "transcript": transcript}

    def critique(state: ResearchState):
        identity = model_identity(cfg, role="critic", model_config=state.get("model_config"))
        model = make_chat_model(cfg, role="critic", identity=identity)
        prompt = ("Audit this draft for factual gaps, option approval assumptions, undefined or excessive loss, "
                  "missing costs, and unsupported confidence. Provide a short review and explicitly say whether it is "
                  "ready for human review or should be rejected. Do not create an order.\n"
                  f"Draft: {state.get('candidate')}\nRisk cap: {state.get('risk_cap')}")
        started = time.perf_counter()
        response = model.invoke(prompt)
        usage = getattr(response, "usage_metadata", {}) or {}
        in_rate = float(state.get(f"{identity.provider}_input_cost_per_million", 0) or 0)
        out_rate = float(state.get(f"{identity.provider}_output_cost_per_million", 0) or 0)
        estimated = None if not in_rate or not out_rate or "input_tokens" not in usage or "output_tokens" not in usage else (float(usage["input_tokens"]) * in_rate + float(usage["output_tokens"]) * out_rate) / 1_000_000
        telemetry = list(state.get("telemetry", []))
        telemetry.append({"agent": "risk_critic", "provider": identity.provider, "model": identity.model,
                          "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                          "latency_ms": (time.perf_counter() - started) * 1000, "estimated_cost": estimated})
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


def run_weekly(risk_cap: float, symbols: list[str] | None = None, settings: Settings | None = None,
               cost_rates: dict | None = None, option_approval: str = "none",
               model_config: dict | None = None):
    cfg = settings or get_settings()
    state = {"risk_cap": risk_cap, "symbols": symbols or cfg.symbols, "telemetry": [],
             "transcript": [], "option_approval": option_approval, "model_config": model_config or {}}
    state.update(cost_rates or {})
    return build_weekly_graph(cfg).invoke(state)
