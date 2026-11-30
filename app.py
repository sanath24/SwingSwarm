from datetime import date

import streamlit as st

from swing_swarm.config import get_settings
from swing_swarm.improvements import propose_improvement
from swing_swarm.metrics import feedback_metrics, feedback_trend, telemetry_metrics, trade_metrics
from swing_swarm.risk import DEFAULT_EXECUTION_COST_ALLOWANCE, option_position, option_strategy_allowed, share_position
from swing_swarm.store import Store
from swing_swarm.workflow import run_weekly
from swing_swarm.models import DEFAULT_ROLE_MODELS, model_identity
from swing_swarm.pricing import prices_for_roles


st.set_page_config(page_title="Swing Swarm", page_icon="📈", layout="wide")
cfg = get_settings()


@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def cached_model_prices(model_config):
    return prices_for_roles(model_config)


db_path = st.session_state.get("db_path", cfg.db_path)
store = Store(db_path)
st.title("Swing Swarm")
st.caption("Local research and journaling. Every trade remains your decision and is placed manually in Fidelity.")

with st.sidebar:
    page = st.radio("Workspace", ["Dashboard", "Weekly research", "Run transcripts & feedback", "Trade journal", "Retrospective", "Settings"])
    st.divider()
    model_config = store.get_setting("model_config", DEFAULT_ROLE_MODELS)
    analyst_model = model_identity(cfg, role="analyst", model_config=model_config)
    critic_model = model_identity(cfg, role="critic", model_config=model_config)
    st.caption(f"Analyst: {analyst_model.provider} / {analyst_model.model}")
    st.caption(f"Critic: {critic_model.provider} / {critic_model.model}")
    st.caption(f"Local database: {db_path}")

if page == "Settings":
    st.header("Risk and account settings")
    risk_default = store.get_setting("risk_cap", cfg.default_risk_cap)
    cost_allowance_default = store.get_setting("execution_cost_allowance", DEFAULT_EXECUTION_COST_ALLOWANCE)
    approval_default = store.get_setting("option_approval", cfg.option_approval)
    with st.form("settings"):
        risk_cap = st.number_input("Maximum planned loss per trade (USD)", min_value=1.0, value=float(risk_default), step=5.0)
        cost_allowance = st.number_input("Round-trip fees and slippage reserve (USD)", min_value=0.0,
                                         value=float(cost_allowance_default), step=0.5,
                                         help="Reserved inside X when share quantity is calculated. This estimate is adjustable; actual fees and slippage can differ.")
        approval = st.selectbox("Fidelity options approval", ["none", "covered_calls", "long_options", "defined_risk_spreads"],
                                index=["none", "covered_calls", "long_options", "defined_risk_spreads"].index(approval_default))
        submitted = st.form_submit_button("Save settings")
        if submitted:
            store.set_setting("risk_cap", risk_cap)
            store.set_setting("execution_cost_allowance", cost_allowance)
            store.set_setting("option_approval", approval)
            st.success("Saved locally.")
    st.info("Leave option approval at none until you confirm your actual Fidelity approval. The scan sizes shares only; option contracts are not validated without option-chain quotes.")
    st.subheader("Model assignments")
    st.caption("Choose a provider and model for each agent here. API keys stay in your local .env file.")
    current_models = store.get_setting("model_config", DEFAULT_ROLE_MODELS)
    with st.form("model_assignments"):
        new_models = {}
        for role, label in [("analyst", "Analyst"), ("critic", "Risk critic"), ("retrospective", "Retrospective")]:
            st.markdown(f"**{label}**")
            provider = st.selectbox(f"{label} provider", ["openai", "anthropic", "google"],
                                    index=["openai", "anthropic", "google"].index(current_models[role]["provider"]),
                                    key=f"{role}_provider")
            model_name = st.text_input(f"{label} model ID", value=current_models[role]["model"], key=f"{role}_model")
            new_models[role] = {"provider": provider, "model": model_name.strip()}
        model_submitted = st.form_submit_button("Save model assignments")
        if model_submitted:
            if any(not entry["model"] for entry in new_models.values()):
                st.error("Enter a model ID for each agent role.")
            else:
                store.set_setting("model_config", new_models)
                st.success("Model assignments saved locally.")
                model_config = new_models
    st.subheader("Automatic model cost estimates")
    st.caption("Standard public list rates are looked up automatically and refreshed daily. Estimates may differ from your invoice due to negotiated discounts, cached tokens, or provider billing adjustments. Unknown models stay unpriced.")
    shown_prices = cached_model_prices(model_config)
    for role, label in [("analyst", "Analyst"), ("critic", "Risk critic"), ("retrospective", "Retrospective")]:
        price = shown_prices[role]
        if price["known"]:
            stale_note = " · stale cached rates" if price["stale"] else ""
            st.write(f"**{label}:** ${price['input_cost_per_million']:.4f} input / ${price['output_cost_per_million']:.4f} output per 1M tokens · retrieved {price['updated_at']}{stale_note}")
        else:
            st.write(f"**{label}:** no public price found for {price['provider']}/{price['model']}")
    test_role = st.selectbox("Model role to test", ["analyst", "critic", "retrospective"])
    if st.button("Test configured model connection"):
        try:
            from time import perf_counter
            from swing_swarm.models import make_chat_model
            started = perf_counter()
            identity = model_identity(cfg, role=test_role, model_config=model_config)
            response = make_chat_model(cfg, role=test_role, identity=identity).invoke("Reply with exactly: model connection OK")
            elapsed = (perf_counter() - started) * 1000
            usage = getattr(response, "usage_metadata", {}) or {}
            st.success(f"{identity.provider}/{identity.model} replied in {elapsed:.0f} ms. Token usage: {usage or 'not reported by provider'}")
        except Exception as exc:
            st.error(f"Connection failed: {exc}")

elif page == "Dashboard":
    st.header("Performance")
    m = trade_metrics(store.trades())
    cols = st.columns(5)
    cols[0].metric("Net P/L after entered costs & tax", f"${m['net_profit_after_costs_and_tax']:,.2f}")
    cols[1].metric("Average weekly P/L", f"${m['average_weekly_profit']:,.2f}")
    cols[2].metric("Average P/L per trade", f"${m['average_profit_per_trade']:,.2f}")
    cols[3].metric("Average return per trade", f"{m['average_return_per_trade_pct']:.2f}%")
    cols[4].metric("Closed trades", str(m["closed_trades"]))
    st.caption("Tax adjustments are manual entries. For Roth IRA trades, the app does not estimate account distribution taxes.")
    t = telemetry_metrics(store.telemetry())
    st.subheader("Agent telemetry")
    st.caption("Model spend uses public list prices and is an estimate, not an invoice total.")
    cols = st.columns(5)
    cols[0].metric("Agent calls", t["agent_calls"])
    cost_display = f"${t['estimated_model_cost']:.4f}" if t["estimated_model_cost"] is not None else ("No calls" if not t["agent_calls"] else "Incomplete")
    cols[1].metric("Estimated model cost", cost_display)
    if t["unpriced_calls"]:
        st.caption(f"{t['unpriced_calls']} agent call(s) lack a catalog price; no complete cost total is shown.")
    if t["stale_pricing_calls"]:
        st.caption(f"{t['stale_pricing_calls']} agent call(s) used a stale cached model price.")
    cols[2].metric("Input tokens", t["input_tokens"])
    cols[3].metric("Output tokens", t["output_tokens"])
    cols[4].metric("Mean latency", f"{t['average_latency_ms']:.0f} ms")
    all_feedback = store.feedback()
    total_runs = len(store.runs())
    feedback = feedback_metrics(all_feedback, total_runs)
    st.subheader("Human feedback and autonomy progress")
    feedback_cols = st.columns(4)
    rate = feedback["correction_rate_pct"]
    feedback_cols[0].metric("Correction rate · lower is better", f"{rate:.1f}%" if rate is not None else "Not reviewed")
    feedback_cols[1].metric("Review coverage", f"{feedback['review_coverage_pct']:.1f}%" if feedback["review_coverage_pct"] is not None else "No runs")
    feedback_cols[2].metric("Runs reviewed", feedback["reviewed_runs"])
    feedback_cols[3].metric("Runs needing improvement", feedback["needs_improvement_runs"])
    trend = feedback_trend(all_feedback)
    if not trend.empty:
        st.line_chart(trend.set_index("week")["correction_rate_pct"], y_label="Correction rate (%)")
    rows = store.runs()
    if rows:
        st.subheader("Recent research runs")
        for run in rows[:5]:
            with st.expander(run["created_at"]):
                st.write(run["result"])

elif page == "Weekly research":
    st.header("Sunday research run")
    risk_cap = float(store.get_setting("risk_cap", cfg.default_risk_cap))
    approval = store.get_setting("option_approval", cfg.option_approval)
    st.write(f"Risk cap: **${risk_cap:,.2f}** · Options approval configured: **{approval}**")
    st.write("The scanner rotates through active, tradable NYSE, NASDAQ, and AMEX stocks and ranks trend-continuation setups. The analyst must name one candidate when usable market data exists; if no setup passes the preferred screen, it selects the highest-ranked fallback and labels the failed criteria. You do not need to maintain a ticker watchlist. Verify option approval in Fidelity before considering any options idea.")
    if st.button("Run weekly scan and analysis", type="primary"):
        with st.spinner("Loading Alpaca bars and asking the configured model..."):
            try:
                model_config = store.get_setting("model_config", DEFAULT_ROLE_MODELS)
                model_pricing = cached_model_prices(model_config)
                result = run_weekly(risk_cap, settings=cfg, model_pricing=model_pricing,
                                    option_approval=approval, model_config=model_config,
                                    execution_cost_allowance=float(store.get_setting(
                                        "execution_cost_allowance", DEFAULT_EXECUTION_COST_ALLOWANCE)))
                run_id = store.add_run("Draft\n" + result.get("candidate", "") + "\n\nCritique\n" + result.get("review", ""),
                                       transcript=result.get("transcript", []))
                for item in result.get("telemetry", []):
                    store.add_telemetry(run_id=run_id, **item)
                st.session_state["last_research"] = result
            except Exception as exc:
                st.error(f"Research run stopped: {exc}")
    result = st.session_state.get("last_research")
    if result:
        plan = result.get("position_plan", {})
        if plan.get("status") == "within_cap":
            st.success(f"Deterministically sized: {plan['quantity_shares']} shares using ${plan['entry_reference_price']:.2f} "
                       f"as the entry reference ({plan['market_data_as_of']}), "
                       f"stop ${plan['stop_price']:.2f}; notional ${plan['notional_usd']:.2f}; "
                       f"planned stop loss ${plan['planned_stop_loss_with_reserve_usd']:.2f} "
                       f"including a ${plan['round_trip_cost_allowance_usd']:.2f} reserve (cap ${plan['risk_cap_usd']:.2f}).")
        elif plan:
            st.warning(f"No share size validated against X: {plan.get('reason', 'missing or unsupported entry/stop data')}")
        st.caption("Sizing assumes the entry and stop prices in the analyst draft and the configured cost reserve. A stop is a trigger, not a guaranteed fill price; gaps, fees, and slippage can make realized loss exceed X.")
        st.subheader("Candidate draft")
        st.write(result.get("candidate", ""))
        st.subheader("Independent critique")
        st.write(result.get("review", ""))
        st.warning("Review market data, option permissions, liquidity, order details, and maximum loss yourself. No order was placed.")

elif page == "Run transcripts & feedback":
    st.header("Run transcripts and feedback")
    st.write("Inspect each agent's prompt and response. Mark whether the run needed correction; this lowers the correction-rate KPI when results improve.")
    runs = store.runs()
    if not runs:
        st.info("No research runs are saved yet.")
    for run in runs:
        feedback = store.feedback_for_run(run["id"])
        status = f" · {feedback['rating'].replace('_', ' ')}" if feedback else " · not reviewed"
        with st.expander(f"Run {run['id']} · {run['created_at']}{status}"):
            st.markdown("**Run summary**")
            st.write(run["result"])
            transcript = run.get("transcript", [])
            if transcript:
                for entry in transcript:
                    title = f"{entry.get('agent', 'agent')} · {entry.get('provider', '')} / {entry.get('model', '')}"
                    st.subheader(title)
                    st.caption(f"Input tokens: {entry.get('input_tokens', 'unknown')} · Output tokens: {entry.get('output_tokens', 'unknown')} · Latency: {entry.get('latency_ms', 0):.0f} ms")
                    st.markdown("**Prompt**")
                    st.code(entry.get("prompt", ""), language="text")
                    st.markdown("**Response**")
                    st.markdown(entry.get("response", ""))
            else:
                st.info("This run predates transcript capture, so only its saved summary is available.")
            with st.form(f"feedback_{run['id']}"):
                prior_rating = feedback.get("rating") if feedback else "acceptable"
                rating = st.selectbox("Assessment", ["acceptable", "needs_improvement"],
                                      index=["acceptable", "needs_improvement"].index(prior_rating),
                                      key=f"feedback_rating_{run['id']}")
                categories = ["", "factual accuracy", "risk or sizing", "missing evidence", "data quality", "format", "other"]
                prior_category = feedback.get("category", "") if feedback else ""
                category = st.selectbox("Feedback category", categories,
                                        index=categories.index(prior_category) if prior_category in categories else 0,
                                        key=f"feedback_category_{run['id']}")
                notes = st.text_area("What should the agents improve?", value=feedback.get("notes", "") if feedback else "",
                                     key=f"feedback_notes_{run['id']}")
                if st.form_submit_button("Save feedback"):
                    store.save_feedback(run["id"], rating, category, notes)
                    st.success("Feedback saved. This run counts once in the correction-rate metric.")

elif page == "Trade journal":
    st.header("Record a trade")
    with st.form("trade"):
        symbol = st.text_input("Symbol").upper()
        instrument = st.selectbox("Instrument", ["stock", "option"])
        strategy = st.selectbox("Strategy", ["shares"] if instrument == "stock" else ["long_call", "long_put", "debit_spread"])
        direction = "long"
        quantity = st.number_input("Shares or option contracts", min_value=1.0, value=1.0, step=1.0)
        entry = st.number_input("Entry price or option premium per share", min_value=0.0, value=0.0, step=0.01)
        exit_price = st.number_input("Exit price (leave 0 while open)", min_value=0.0, value=0.0, step=0.01)
        deployed = st.number_input("Capital deployed (USD)", min_value=0.0, value=0.0, step=10.0)
        fees = st.number_input("Fees (USD)", min_value=0.0, value=0.0, step=0.01)
        slippage = st.number_input("Estimated slippage (USD)", min_value=0.0, value=0.0, step=0.01)
        tax = st.number_input("Tax adjustment (USD, optional)", min_value=0.0, value=0.0, step=0.01)
        closed_at = st.date_input("Close date", value=date.today()) if exit_price > 0 else None
        notes = st.text_area("Notes")
        submitted = st.form_submit_button("Save trade")
        if submitted:
            if not symbol or entry <= 0 or deployed <= 0:
                st.error("Enter symbol, entry price, and capital deployed.")
            elif instrument == "option" and not option_strategy_allowed(strategy, store.get_setting("option_approval", cfg.option_approval)):
                st.error("This option strategy is not enabled under your configured Fidelity approval level.")
            else:
                store.add_trade({"symbol": symbol, "instrument": instrument, "strategy": strategy,
                                 "direction": direction, "quantity": quantity, "entry": entry,
                                 "exit": exit_price or None, "closed_at": closed_at.isoformat() if closed_at else None,
                                 "deployed": deployed, "fees": fees, "slippage": slippage,
                                 "tax_adjustment": tax, "notes": notes})
                st.success("Trade saved locally.")
    st.subheader("Maximum-loss calculator")
    c1, c2 = st.columns(2)
    with c1:
        entry_calc = st.number_input("Stock entry", min_value=0.0, value=0.0, key="stock_entry")
        stop_calc = st.number_input("Stock stop", min_value=0.0, value=0.0, key="stock_stop")
        if entry_calc and stop_calc:
            stock_costs = st.number_input("Estimated stock costs (USD)", min_value=0.0, value=0.0, step=0.01, key="stock_costs")
            r = share_position(float(store.get_setting("risk_cap", cfg.default_risk_cap)), entry_calc, stop_calc, estimated_costs=stock_costs)
            st.write(f"{r.units} shares · planned loss ${r.max_loss:.2f} · {'within cap' if r.allowed else r.reason}")
    with c2:
        premium = st.number_input("Option premium per share", min_value=0.0, value=0.0, key="option_premium")
        contracts = st.number_input("Contracts", min_value=1, value=1, step=1, key="option_contracts")
        strategy_calc = st.selectbox("Option structure", ["long_call", "long_put", "debit_spread"], key="option_strategy_calc")
        if premium:
            option_costs = st.number_input("Estimated options costs (USD)", min_value=0.0, value=0.0, step=0.01, key="option_costs")
            r = option_position(float(store.get_setting("risk_cap", cfg.default_risk_cap)), premium, contracts, costs=option_costs)
            st.write(f"Max loss ${r.max_loss:.2f} · {'within cap' if r.allowed else 'exceeds cap'}")
    trades = store.trades()
    if trades:
        st.subheader("Journal")
        st.dataframe(trades, use_container_width=True)

elif page == "Retrospective":
    st.header("Weekly retrospective")
    st.write("Uses saved transcripts, human feedback, and telemetry to draft a reviewable improvement proposal. It does not edit files or apply changes.")
    if st.button("Draft improvement proposal", type="primary"):
        try:
            model_config = store.get_setting("model_config", DEFAULT_ROLE_MODELS)
            model_pricing = cached_model_prices(model_config)
            proposal, usage = propose_improvement(store.runs(), store.telemetry(), cfg, model_pricing, model_config)
            store.add_telemetry(**usage)
            proposal_id = store.add_improvement_proposal(proposal)
            st.session_state["proposal_id"] = proposal_id
        except Exception as exc:
            st.error(f"Retrospective stopped: {exc}")
    for proposal in store.improvement_proposals():
        with st.expander(f"Proposal {proposal['id']} · {proposal['created_at']} · {proposal['status']}"):
            st.markdown(proposal["proposal"])
            new_status = st.selectbox("Review status", ["proposed", "applied", "declined"],
                                      index=["proposed", "applied", "declined"].index(proposal["status"]),
                                      key=f"proposal_status_{proposal['id']}")
            if st.button("Save proposal status", key=f"proposal_save_{proposal['id']}"):
                store.set_improvement_status(proposal["id"], new_status)
                st.success("Proposal status saved. Code changes are still manual.")
    st.info("The loop is: inspect transcripts → give feedback → retrospective proposes changes → you apply or decline them. No code is changed automatically.")

