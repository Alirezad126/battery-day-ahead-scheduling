"""Checks on physics, the information rule and the benchmarks. Run with: pytest"""

import numpy as np
import pandas as pd
import pytest

from realtime.intraday import load_rt_prices, run_day
from scheduler.backtest import load_prices, run_backtest
from scheduler.battery import Battery

BACKTEST = ("2026-04-01", "2026-09-30")
DAY = pd.Timestamp("2026-07-15")
TOL = 1e-6


@pytest.fixture(scope="module")
def prices():
    return load_prices()


def check_feasible(battery, charge, discharge):
    """Power limits, no charging and discharging in the same hour, SOC within limits and back to the start."""
    assert (charge >= 0).all() and (charge <= battery.power_mw + TOL).all()
    assert (discharge >= 0).all() and (discharge <= battery.power_mw + TOL).all()
    assert not ((charge > TOL) & (discharge > TOL)).any()
    soc = battery.soc_start_mwh + np.cumsum(battery.eta * charge - discharge / battery.eta)
    assert (soc >= -TOL).all() and (soc <= battery.capacity_mwh + TOL).all()
    assert soc[-1] == pytest.approx(battery.soc_start_mwh, abs=TOL)


def test_strategy_is_feasible_and_below_perfect_foresight(prices):
    battery = Battery()
    strategy, schedules = run_backtest(prices, battery, *BACKTEST)
    foresight, _ = run_backtest(prices, battery, *BACKTEST, forecast="perfect")
    assert len(schedules) == 183
    for charge, discharge, _, _ in schedules.values():
        check_feasible(battery, charge, discharge)
    # Perfect foresight is the best possible schedule, so no day can beat it.
    assert (strategy["value"] <= foresight["value"] + TOL).all()


def test_forecast_never_sees_d_minus_1_or_d(prices):
    """Changing the prices of D-1 and D must not change the forecast for D."""
    changed = prices.copy()
    changed.loc[[DAY - pd.Timedelta(days=1), DAY]] += 1000.0
    for forecast in ["median", "persistence"]:
        before = run_backtest(prices, Battery(), DAY, DAY, forecast=forecast)[1][DAY][3]
        after = run_backtest(changed, Battery(), DAY, DAY, forecast=forecast)[1][DAY][3]
        np.testing.assert_array_equal(before, after)


def test_persistence_uses_d_minus_2(prices):
    predicted = run_backtest(prices, Battery(), DAY, DAY, forecast="persistence")[1][DAY][3]
    np.testing.assert_array_equal(predicted, prices.loc[DAY - pd.Timedelta(days=2)].to_numpy())


def test_realtime_day_is_feasible(prices):
    battery, rt = Battery(), load_rt_prices()
    for day in pd.date_range("2026-07-13", "2026-07-17"):
        da, rt_day = prices.loc[day].to_numpy(dtype=float), rt.loc[day].to_numpy(dtype=float)
        previous = day - pd.Timedelta(days=1)
        last_gap = rt.loc[previous, 24] - prices.loc[previous, 24]
        charge, discharge = run_day(battery, da, rt_day, last_gap, shrink=0.5)
        check_feasible(battery, charge, discharge)
