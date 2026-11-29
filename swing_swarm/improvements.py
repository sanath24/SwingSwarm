from .config import Settings, get_settings
from .models import make_chat_model, model_identity
from .pricing import estimate_cost
from time import perf_counter


def propose_improvement(previous_runs: list[dict], telemetry: list[dict], settings: Settings | None = None,
                        model_pricing: dict | None = None, model_config: dict | None = None) -> tuple[str, dict]:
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
    price = (model_pricing or {}).get("retrospective", {})
    cost = estimate_cost(usage, price)
    return str(response.content), {"agent": "retrospective", "provider": identity.provider, "model": identity.model,
                                   "input_tokens": usage.get("input_tokens"), "output_tokens": usage.get("output_tokens"),
                                   "latency_ms": (perf_counter() - started) * 1000, "estimated_cost": cost,
                                   "pricing_source": price.get("source"), "pricing_updated_at": price.get("updated_at"),
                                   "pricing_stale": price.get("stale", False)}
