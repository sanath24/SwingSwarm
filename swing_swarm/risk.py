from dataclasses import dataclass
from typing import Literal

DEFAULT_EXECUTION_COST_ALLOWANCE = 1.0


@dataclass(frozen=True)
class RiskResult:
    max_loss: float
    units: int
    allowed: bool
    reason: str


def share_position(risk_cap: float, entry: float, stop: float, *, estimated_costs: float = 0) -> RiskResult:
    if risk_cap <= 0 or entry <= 0 or stop <= 0 or stop >= entry:
        return RiskResult(0, 0, False, "Need a positive cap and prices, with stop below entry for a long stock position.")
    per_share = entry - stop
    units = int(max(0, risk_cap - estimated_costs) // per_share)
    loss = units * per_share + estimated_costs
    return RiskResult(loss, units, units > 0 and loss <= risk_cap, "Position sized from entry-to-stop risk plus estimated costs.")


def option_position(risk_cap: float, premium_per_share: float, contracts: int = 1, *, costs: float = 0) -> RiskResult:
    if risk_cap <= 0 or premium_per_share <= 0 or contracts < 1:
        return RiskResult(0, 0, False, "Need a positive cap, premium, and contract count.")
    loss = premium_per_share * 100 * contracts + costs
    return RiskResult(loss, contracts, loss <= risk_cap, "Long option maximum loss is premium paid plus entered costs.")


def debit_spread_position(risk_cap: float, debit_per_share: float, contracts: int = 1, *, costs: float = 0) -> RiskResult:
    if risk_cap <= 0 or debit_per_share <= 0 or contracts < 1:
        return RiskResult(0, 0, False, "Need a positive cap, debit, and contract count.")
    loss = debit_per_share * 100 * contracts + costs
    return RiskResult(loss, contracts, loss <= risk_cap, "Defined-risk debit spread maximum loss is debit paid plus entered costs.")


def option_strategy_allowed(strategy: str, approval: str) -> bool:
    strategy = strategy.lower().strip()
    permissions: dict[str, set[str]] = {
        "covered_call": {"covered_calls", "long_options", "defined_risk_spreads"},
        "long_call": {"long_options", "defined_risk_spreads"},
        "long_put": {"long_options", "defined_risk_spreads"},
        "debit_spread": {"defined_risk_spreads"},
    }
    return approval in permissions.get(strategy, set())
