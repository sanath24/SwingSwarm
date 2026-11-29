from .config import Settings, get_settings
from .models import make_chat_model, model_identity
from time import perf_counter


def propose_improvement(previous_runs: list[dict], telemetry: list[dict], settings: Settings | None = None,
                        cost_rates: dict | None = None, model_config: dict | None = None) -> tuple[str, dict]:
    """Generate and measure a review proposal; it is never applied to project files."""
    cfg = settings or get_settings()
    prompt = ("Review these prior research run summaries and agent telemetry. Suggest at most three small, "
              "testable changes to prompts, code, or skills. For every change include expected benefit, risk, "
              "validation needed, and a unified diff sketch. Never claim a change is applied. Never recommend "
              "increasing risk or relaxing human review.\n"
              "Pay special attention to human feedback on prior runs and whether earlier proposals were applied. "
              "Use stored transcripts to identify specific failure patterns. Do not infer success from missing feedback.\n"
              f"Runs: {previous_runs[-8:]}\nTelemetry: {telemetry[-100:]}")
    identity = model_identity(cfg, role="retrospective", model_config=model_config)
    started = perf_counter()
    response = make_chat_model(cfg, role="retrospective", identity=identity).invoke(prompt)
    usage = getattr(response, "usage_metadata", {}) or {}
    rates = cost_rates or {}
    in_rate = float(rates.get(f"{identity.provider}_input_cost_per_million", 0) or 0)
    out_rate = float(rates.get(f"{identity.provider}_output_cost_per_million", 0) or 0)
    cost = None if not in_rate or not out_rate or "input_tokens" not in usage or "output_tokens" not in usage else (
        float(usage["input_tokens"]) * in_rate + float(usage["output_tokens"]) * out_rate) / 1_000_000
    return str(response.content), {"agent": "retrospective", "provider": identity.provider, "model": identity.model,
                                   "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                                   "latency_ms": (perf_counter() - started) * 1000, "estimated_cost": cost}
