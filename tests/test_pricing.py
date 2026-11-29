import json
from datetime import datetime, timedelta, timezone

from swing_swarm.pricing import estimate_cost, load_price_catalog, model_price, prices_for_roles


class Response:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


def test_model_price_looks_up_provider_specific_prices_and_caches(tmp_path):
    calls = []
    catalog = {
        "gpt-4.1-mini": {"litellm_provider": "openai", "input_cost_per_token": 0.000001,
                         "output_cost_per_token": 0.000004},
        "gemini/gemini-2.5-flash": {"litellm_provider": "gemini", "input_cost_per_token": 0.000002,
                                     "output_cost_per_token": 0.000008},
        "azure/gpt-4.1-mini": {"litellm_provider": "azure", "input_cost_per_token": 0.5,
                               "output_cost_per_token": 0.5},
    }

    def fetcher(*args, **kwargs):
        calls.append(True)
        return Response(catalog)

    path = tmp_path / "prices.json"
    now = datetime(2026, 1, 1, tzinfo=timezone.utc)
    price = model_price("openai", "gpt-4.1-mini", path, fetcher=fetcher, now=now)
    assert price["input_cost_per_million"] == 1
    assert price["output_cost_per_million"] == 4
    assert price["known"] and not price["stale"]
    assert "githubusercontent.com" in price["source"]
    assert model_price("google", "gemini-2.5-flash", path, fetcher=fetcher, now=now)["output_cost_per_million"] == 8
    assert len(calls) == 1


def test_cached_catalog_is_used_when_refresh_fails_and_marked_stale(tmp_path):
    path = tmp_path / "cache.json"
    old = datetime(2025, 1, 1, tzinfo=timezone.utc)
    path.write_text(json.dumps({"fetched_at": old.isoformat(), "models": {"x": {"input_cost_per_token": 1}}}))
    models, fetched_at, stale = load_price_catalog(path, now=old + timedelta(days=2),
                                                  fetcher=lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert models["x"]["input_cost_per_token"] == 1
    assert fetched_at == old.isoformat()
    assert stale


def test_missing_model_price_and_no_cache_are_explicitly_unknown(tmp_path):
    price = model_price("openai", "unlisted", tmp_path / "missing.json",
                        fetcher=lambda *a, **k: Response({"other": {"litellm_provider": "openai"}}))
    assert not price["known"]
    assert price["input_cost_per_million"] is None
    assert price["source"] is None
    assert price["updated_at"] is not None

    models, updated, stale = load_price_catalog(tmp_path / "offline.json",
                                                fetcher=lambda *a, **k: (_ for _ in ()).throw(OSError("offline")))
    assert models == {} and updated is None and stale


def test_role_prices_and_usage_cost_are_automatic_and_model_specific(tmp_path):
    roles = {name: {"provider": "openai", "model": f"model-{name}"}
             for name in ["analyst", "critic", "retrospective"]}
    catalog = {f"model-{role}": {"litellm_provider": "openai", "input_cost_per_token": 1e-6,
                                  "output_cost_per_token": 2e-6} for role in roles}
    prices = prices_for_roles(roles, tmp_path / "cache.json", fetcher=lambda *a, **k: Response(catalog))
    assert all(price["known"] for price in prices.values())
    assert estimate_cost({"input_tokens": 10, "output_tokens": 5}, prices["analyst"]) == 0.00002
    assert estimate_cost({"input_tokens": 10}, prices["analyst"]) is None
    assert estimate_cost({"input_tokens": 10, "output_tokens": 5}, {"known": False}) is None
