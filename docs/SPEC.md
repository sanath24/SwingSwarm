# Swing Swarm — Product and Technical Spec

**Status:** Active draft  
**Last updated:** 2026-11-29  
**Source of truth:** Update this document whenever product scope, safeguards, data flow, or acceptance criteria change. Keep `README.md` focused on setup and operating instructions.

## Purpose

Build a local, human-reviewed weekly research service for U.S. stock swing trades. It should help the user compare research quality and operating cost over time. It must never place trades or apply code changes automatically.

## User and account context

- The user places any trade manually in a Fidelity Roth IRA.
- Alpaca is the intended market data source; it is not the execution broker.
- Maximum planned loss per trade, **X**, is a user-adjustable USD setting.
- Option approval is not assumed. It defaults to `none` until the user verifies their Fidelity approval.
- The user prefers performance/cost tradeoffs and can review proposed code changes weekly.
- The service runs locally and may later be put in a user-managed GitHub repository.

## Weekly workflow

1. On Sunday, use the configured local scheduler to load the current risk cap, watchlist, option approval setting, and model/API cost rates.
2. Fetch daily stock bars for the configured U.S. ticker watchlist from Alpaca.
3. Ask a configured analyst model for a research draft, then ask a configured critic model to inspect it for missing evidence, risk, option permissions, and costs.
4. Save draft, critique, and available token/latency/cost telemetry in a local SQLite database.
5. Store the analyst and critic prompts, responses, model identities, token counts, and latency as inspectable per-run transcripts.
6. The user reviews a run transcript in the UI and marks it `acceptable` or `needs improvement`, optionally adding a category and notes.
7. The user manually decides whether to place any trade in Fidelity, then records trade size, entry/exit, deployed capital, fees, slippage, and optional tax adjustment.
8. A retrospective model uses prior transcripts, human feedback, and telemetry to draft small code, prompt, or skill changes. The user marks proposals applied or declined and applies code manually.

## Model-provider design

- Workflow roles: analyst, critic, retrospective.
- Provider and model ID for each role are configured in the local Settings UI and saved in SQLite; `.env` contains API keys only.
- Roles can use separate LangChain providers and model names. Supported adapters currently: OpenAI, Anthropic, and Google Gemini.
- Credentials come from environment variables; secrets must never be stored in source control or the SQLite journal.
- Calls should report provider, model, input/output token counts when available, latency, and estimated cost when rates are configured.
- Model output is untrusted research text. Deterministic code owns settings, calculations, and permission gates.

## Risk and trading boundaries

- `X` is a maximum planned loss setting, not a promised maximum realized loss. Gaps, fills, liquidity, and execution can exceed planned loss.
- No broker connection, order placement, margin, uncovered options, or short stock is in scope for the initial prototype.
- The only candidate option strategies in the initial allowlist are long calls, long puts, and defined-risk debit spreads, subject to explicitly configured account approval.
- Current prototype does **not** fetch option chains, validate contract liquidity/quotes, or create a verified Fidelity order ticket. Until those capabilities exist, it is not an options recommendation or order-instruction system.
- Current stock scanning is watchlist-based, not a scan of every U.S. listed stock.
- The system must abstain when required data or risk inputs are missing rather than fabricate a trade.
- Fidelity approval and the exact order ticket must be checked by the user before any transaction.

## Performance and operating metrics

Primary trading KPIs:

- Realized P/L after user-entered fees, slippage, and tax adjustments.
- Average realized profit per closed trade.
- Average realized return per closed trade, measured against deployed capital.
- Average weekly realized P/L, including zero-trade weeks between the first and last recorded close.
- **Correction rate**, defined as reviewed research runs marked `needs improvement` divided by all reviewed runs. Lower is better; an unreviewed run is not counted as acceptable. Review coverage is displayed beside the rate so the rate cannot look better merely because fewer runs were reviewed.

Agent/operating telemetry:

- Agent calls and provider/model identity.
- Input/output tokens, latency, and estimated model cost when usage/rates are known.
- Skill usage field reserved for future tool/skill instrumentation.

Roth IRA distribution tax treatment is not inferred from trading P/L. Tax adjustments are manual and separate from broker fees/slippage.

## Data storage and privacy

- Local SQLite stores settings, research run outputs, trade journal entries, and telemetry.
- `.env`, API credentials, local databases, and Python environments must be ignored by Git.
- No trade execution credentials or Fidelity login credentials are requested or stored.

## Current implementation

Implemented: Streamlit dashboard/settings/journal, UI-managed per-role provider/model selection, SQLite persistence, watchlist daily-bar scan, LangGraph analyst/critic workflow, inspectable per-run prompts/responses and telemetry, run feedback with a lower-is-better correction-rate KPI, local Sunday 09:00 scheduler, manual cost-rate settings, basic stock/long-option/debit-spread risk calculators, and saved retrospective proposals with applied/declined tracking.

Not yet implemented: broad-market universe discovery, option-chain collection and contract selection, deterministic validation of a candidate's exact size against `X`, exact Fidelity order ticket instructions, transcript-level tool/skill traces, automatic code/test generation or application of improvements, application packaging/autostart, and provider-specific live tests beyond the tested configuration.

## Acceptance criteria for the next milestones

### Milestone A — dependable prototype

- Core package unit tests meet at least 90% statement coverage and run without live API keys.
- All option paths are disabled unless the user's configured approval explicitly allows them.
- Cost and tax values are never presented as known when not entered/reported.
- Scheduled and manual runs save the same run/telemetry shape.

### Milestone B — actionable research

- Use a documented, licensed U.S. stock universe with freshness and liquidity controls.
- Fetch and timestamp option contracts/quotes from an authorized data source.
- Deterministically calculate quantity and maximum planned loss including estimated costs; reject candidates that exceed `X` or lack a valid stop/debit definition.
- Render a human-readable Fidelity ticket checklist with symbol, contract, expiration, strikes, action, quantity, order type, limit price assumptions, and maximum planned loss, each traceable to data sources and timestamps.
- Validate manually against Fidelity permissions and order preview; never submit orders from the app.

### Milestone C — measured improvement loop

- Store inspectable workflow transcripts and per-agent skill/tool traces without secrets.
- Retrospectives generate small isolated diffs and a validation plan.
- Saved transcripts and user feedback are included in retrospective context; proposal statuses are tracked.
- User applies changes manually; prior and new versions can be compared against a fixed evaluation set before use.
- Report after-cost performance and model/data spend per run and per trade.

## Spec maintenance

When changing the service, update the relevant sections above in the same change. Record implemented/removed capabilities under “Current implementation” and revise acceptance criteria rather than leaving the spec in conflict with code. Link significant decisions from the associated pull request or commit when the repository exists.
