from swing_swarm.risk import (
    debit_spread_position,
    option_position,
    option_strategy_allowed,
    share_position,
)


def test_share_position_sizes_with_costs_and_respects_cap():
    result = share_position(100, 50, 45, estimated_costs=2)
    assert result.units == 19
    assert result.max_loss == 97
    assert result.allowed


def test_share_position_rejects_invalid_prices_and_excess_costs():
    assert not share_position(100, 0, 1).allowed
    assert not share_position(100, 50, 50).allowed
    result = share_position(10, 50, 49, estimated_costs=11)
    assert result.units == 0
    assert not result.allowed


def test_long_option_maximum_loss_uses_contract_multiplier():
    assert option_position(200, 1.5, 1, costs=1).max_loss == 151
    assert option_position(150, 1.5, 1).allowed
    assert not option_position(100, 1.5, 1).allowed
    assert not option_position(100, 0, 1).allowed


def test_debit_spread_and_strategy_permissions():
    assert debit_spread_position(500, 2.25, 2).max_loss == 450
    assert not debit_spread_position(400, 2.25, 2).allowed
    assert not debit_spread_position(500, 0, 1).allowed
    assert option_strategy_allowed("long_call", "long_options")
    assert option_strategy_allowed("debit_spread", "defined_risk_spreads")
    assert option_strategy_allowed("covered_call", "covered_calls")
    assert not option_strategy_allowed("short_call", "defined_risk_spreads")
    assert not option_strategy_allowed("long_put", "none")
