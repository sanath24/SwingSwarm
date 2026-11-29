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
- `swing_swarm.market_data`: Alpaca historical stock bars for the configured watchlist.
- `swing_swarm.risk`: deterministic maximum-loss and position-size checks for shares, long options, and debit spreads.
- `swing_swarm.store`: local SQLite settings, journal, runs, and telemetry.
- `swing_swarm.metrics`: realized weekly P/L net of costs entered by the user, return on deployed capital, and agent cost/usage metrics.
- `swing_swarm.improvements`: retrospective prompt to produce a reviewable patch proposal; it never edits project files or applies a patch.

## Trading and tax boundaries

The trade journal records fees, slippage, and any tax adjustment you enter. Roth IRA trade-level tax is not guessed; the dashboard reports trading P/L after entered costs and separately shows entered tax adjustments. Distribution tax treatment is outside the prototype. Confirm option permissions, contract details, settlement rules, and all order details in Fidelity before placing anything.

The initial option allowlist is long calls, long puts, and defined-risk debit spreads. Options are disabled by default (`option_approval=none`); choose only strategies covered by your Fidelity account's actual approval. No uncovered option writing, margin, short stock, or automatic order placement is implemented. The current scan does not yet load option chains or validate contract quotes, so it cannot produce a verified option contract or exact Fidelity order ticket.

## Model providers

Choose each agent's provider and model in Settings, and keep only the corresponding API keys in `.env`. The Run transcripts & feedback page shows each agent's prompt, response, and usage. Mark each run acceptable or needing improvement; the dashboard reports correction rate (lower is better) and review coverage. The Settings page has a live connection smoke test for each role. Calls incur provider charges. Enter current provider rates on Settings for estimated cost telemetry; exact spend may require checking the provider dashboard.

## Current limits

This is a starting codebase, not a validated trading strategy. Alpaca data availability varies by account and subscription. The scan uses a configurable watchlist and simple price/volume summaries; it does not claim to scan every listed U.S. stock. Validate data freshness and any proposed trade manually. Review and test it with your chosen data/model subscriptions before relying on the scheduled run.
