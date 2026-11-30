# Swing Swarm

A local, human-in-the-loop research and journaling prototype for weekly U.S. stock swing-trade research. It does not connect to Fidelity or place orders. Every recommendation is a draft for you to review and place yourself.

## Start

1. Install Python 3.11+.
2. From this folder, run `py -m venv .venv`, activate it, then `pip install -e .`.
3. Copy `.env.example` to `.env` and add Alpaca credentials. Choose a model provider and add its API key if you want live agent analysis.
4. Run `streamlit run app.py`.

The default risk cap is a configurable placeholder of $25; change it in Settings before using the scan. Keep the account options approval at `none` until you have confirmed the exact approval level with Fidelity. Stock analysis remains available. Option strategies are gated by that setting and by defined-risk checks. The local scheduler runs at 09:00 on Sundays in the computer's local timezone; start it with `python -m swing_swarm.scheduler` and keep the process running.

Run the offline unit suite from this folder with `python -m pytest`. It mocks provider and market-data calls and enforces at least 90% branch-aware coverage of the `swing_swarm` core package; it does not require API credentials.

## Architecture

- `swing_swarm.models`: provider-neutral LangChain chat model factory (OpenAI, Anthropic, Google Gemini); the UI stores separate provider/model assignments for analyst, critic, and retrospective. API keys remain in environment variables.
- `swing_swarm.workflow`: LangGraph weekly workflow with scan, analysis, and critique stages. Model output is a research draft, never an order.
- `swing_swarm.market_data`: rotating Alpaca universe scan and a deterministic liquidity/trend-continuation screen; no manually maintained watchlist.
- `swing_swarm.pricing`: daily refreshed public model-price catalog lookup with a local cache and explicit unknown/stale status.
- `swing_swarm.risk`: deterministic maximum-loss and position-size checks for shares, long options, and debit spreads.
- `swing_swarm.store`: local SQLite settings, journal, runs, and telemetry.
- `swing_swarm.metrics`: realized weekly P/L net of costs entered by the user, return on deployed capital, and agent cost/usage metrics.
- `swing_swarm.improvements`: retrospective prompt to produce a reviewable patch proposal; it never edits project files or applies a patch.

## Trading and tax boundaries

The trade journal records fees, slippage, and any tax adjustment you enter. Roth IRA trade-level tax is not guessed; the dashboard reports trading P/L after entered costs and separately shows entered tax adjustments. Distribution tax treatment is outside the prototype. Confirm option permissions, contract details, settlement rules, and all order details in Fidelity before placing anything.

The initial option allowlist is long calls, long puts, and defined-risk debit spreads. Options are disabled by default (`option_approval=none`); choose only strategies covered by your Fidelity account's actual approval. No uncovered option writing, margin, short stock, or automatic order placement is implemented. The current scan does not yet load option chains or validate contract quotes, so it cannot produce a verified option contract or exact Fidelity order ticket.

For a share candidate, the analyst must provide a numeric stop. The app uses the latest Alpaca close as the entry reference, ignores any model-proposed share quantity, and deterministically computes whole shares from `(risk cap - round-trip cost reserve) / (entry reference - stop)`. The reserve defaults to $1 and is editable in Settings. If the candidate, stop, or reserve does not pass validation, the candidate remains visible but no share size is marked valid. This is planned stop risk under stated prices; gaps, fill variation, account buying power, and actual fees can change the result. The app still does not generate a confirmed Fidelity order ticket.

## Model providers

Choose each agent's provider and model in Settings, and keep only the corresponding API keys in `.env`. The app looks up standard list prices for the selected models from the LiteLLM community model catalog, refreshes the catalog daily, and caches it locally. Agent cost is an estimate: provider discounts, cached tokens, tiered rates, and invoice adjustments may differ. Unknown models are displayed as unpriced; the user never enters token rates. The Run transcripts & feedback page shows each agent's prompt, response, and usage. Mark each run acceptable or needing improvement; the dashboard reports correction rate (lower is better) and review coverage. The Settings page has a live connection smoke test for each role.

## Stock screening approach

The weekly scan loads Alpaca's active, tradable U.S. equity assets on NYSE, NASDAQ, and AMEX, uses exchange and security-name heuristics to filter OTC and likely ETF/fund, warrant, and preferred instruments, then rotates through a sample of up to 250 symbols each ISO week. From the available IEX daily bars it ranks setups using liquidity, moving averages, momentum, volatility, and distance from recent highs, then gives the analyst up to 12 candidates. Preferred setups meet the $5 share price and $5M average daily dollar volume floors, sit above rising 20- and 50-day averages, have positive but no more than 20% 20-day momentum, and are within 8% of their 20-day high.

This is a technical trend-continuation screen. It does not rank by popularity or use a fixed list of famous technology stocks, but it also does not assess company valuation or establish that a stock is mispriced. When usable bars are available, the analyst must select one candidate; if no candidate meets the preferred screen, it selects the highest-ranked fallback and explains the failed criteria with lower confidence. A market-data outage or missing usable bars is the only reason the run cannot name a candidate. The scan is a rotating sample, not every U.S. listing in a single run.

## Current limits

This is a starting codebase, not a validated trading strategy. Alpaca data availability varies by account and subscription. The scan uses a rotating sample of a broad eligible universe and price/volume signals; it does not scan every listed U.S. stock every week or estimate fair value. Validate data freshness and any proposed trade manually. Review and test it with your chosen data/model subscriptions before relying on the scheduled run.
