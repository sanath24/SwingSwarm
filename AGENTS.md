# Agent guidance

## Project conventions

- Treat [`docs/SPEC.md`](docs/SPEC.md) as the active product/technical source of truth. Update it alongside changes to behavior, safeguards, architecture, metrics, or data flow.
- Keep model output advisory. Never add broker order submission, Fidelity credentials, automatic code application, or uncovered/short strategies without an explicit scope change and a documented safety review.
- Keep risk sizing, approval gates, persistence, and KPI calculations deterministic and testable outside Streamlit.
- Do not commit `.env`, API keys, local SQLite databases, or generated credentials.
- Add tests for every behavior change. Use mocked providers/data clients; the unit suite must not need network access, a broker account, or paid API calls.

## Testing requirements

- Python version: 3.11 or newer.
- Install development dependencies with `python -m pip install -e ".[dev]"`.
- Run the full unit suite from the project root with `python -m pytest`.
- Pytest uses branch-aware coverage over `swing_swarm` and fails when statement coverage drops below **90%**. Do not lower the threshold or omit production modules merely to make CI pass; add meaningful tests or explain a justified exclusion in the spec.
- Tests should cover normal behavior, boundary conditions, invalid inputs, external-service errors, and approval/risk rejection paths.
- Stub network/model integrations at their adapter boundary. Keep any optional live-provider smoke check manual and separate from unit tests.
- Review the terminal coverage report; do not claim the threshold is met unless the command exits successfully.

## Spec maintenance checklist

For each implementation change, check whether it changes the weekly workflow, supported instruments/strategies, account permission assumptions, risk semantics, KPIs, provider configuration, telemetry, persistence, or current limitations. If so, revise [`docs/SPEC.md`](docs/SPEC.md) in the same change.
