"""Automatic public list-price estimates for configured model IDs."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

from .models import DEFAULT_ROLE_MODELS

PRICE_CATALOG_URL = "https://raw.githubusercontent.com/BerriAI/litellm/main/model_prices_and_context_window.json"
CACHE_PATH = Path(".cache/model_pricing.json")
CACHE_TTL = timedelta(hours=24)
_PROVIDER_NAMES = {"openai": {"openai"}, "anthropic": {"anthropic"}, "google": {"gemini"}}


def _read_cache(path: Path):
    try:
        cached = json.loads(path.read_text(encoding="utf-8"))
        return cached if isinstance(cached.get("models"), dict) else None
    except (OSError, ValueError, TypeError):
        return None


def load_price_catalog(cache_path: Path | str = CACHE_PATH, *, now: datetime | None = None,
                       fetcher=urlopen) -> tuple[dict, str | None, bool]:
    """Refresh a local copy daily; fall back to cached data if offline. Bool indicates stale data."""
    path = Path(cache_path)
    cached = _read_cache(path)
    now = now or datetime.now(timezone.utc)
    if cached:
        try:
            fetched_at = datetime.fromisoformat(cached["fetched_at"])
            if fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            if now - fetched_at < CACHE_TTL:
                return cached["models"], cached["fetched_at"], False
        except (KeyError, ValueError, TypeError):
            pass
    try:
        request = Request(PRICE_CATALOG_URL, headers={"User-Agent": "SwingSwarm/0.1"})
        with fetcher(request, timeout=15) as response:
            models = json.loads(response.read())
        if not isinstance(models, dict):
            raise ValueError("Pricing catalog response was not a model map")
        fetched_at = now.isoformat()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = path.with_suffix(path.suffix + ".tmp")
        temp_path.write_text(json.dumps({"fetched_at": fetched_at, "models": models}), encoding="utf-8")
        temp_path.replace(path)
        return models, fetched_at, False
    except Exception:
        if cached:
            return cached["models"], cached.get("fetched_at"), True
        return {}, None, True


def model_price(provider: str, model: str, cache_path: Path | str = CACHE_PATH,
                *, fetcher=urlopen, now: datetime | None = None) -> dict:
    """Return catalog rates per million tokens, or explicit unknowns for an unpriced model."""
    catalog, updated_at, stale = load_price_catalog(cache_path, now=now, fetcher=fetcher)
    expected = _PROVIDER_NAMES.get(provider, {provider})
    model_lower = model.strip().lower()
    candidates = []
    for key, entry in catalog.items():
        if not isinstance(entry, dict):
            continue
        key_lower = key.lower()
        if key_lower not in {model_lower, *(f"{prefix}/{model_lower}" for prefix in expected)}:
            continue
        if entry.get("litellm_provider") not in expected:
            continue
        candidates.append(entry)
    entry = candidates[0] if candidates else {}
    input_rate = entry.get("input_cost_per_token")
    output_rate = entry.get("output_cost_per_token")
    known = input_rate is not None and output_rate is not None
    return {"provider": provider, "model": model,
            "input_cost_per_million": float(input_rate) * 1_000_000 if known else None,
            "output_cost_per_million": float(output_rate) * 1_000_000 if known else None,
            "source": PRICE_CATALOG_URL if known else None, "updated_at": updated_at,
            "stale": stale, "known": known}


def prices_for_roles(model_config: dict | None = None, cache_path: Path | str = CACHE_PATH,
                     *, fetcher=urlopen, now: datetime | None = None) -> dict[str, dict]:
    config = model_config or DEFAULT_ROLE_MODELS
    return {role: model_price(config[role]["provider"], config[role]["model"], cache_path,
                              fetcher=fetcher, now=now)
            for role in ("analyst", "critic", "retrospective")}


def estimate_cost(usage: dict, price: dict) -> float | None:
    if not price.get("known") or usage.get("input_tokens") is None or usage.get("output_tokens") is None:
        return None
    return (float(usage["input_tokens"]) * price["input_cost_per_million"] +
            float(usage["output_tokens"]) * price["output_cost_per_million"]) / 1_000_000
