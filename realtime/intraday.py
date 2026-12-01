"""Real-time re-planning during the delivery day.

The day-ahead commitment is the schedule from the core strategy. On day D the
battery re-plans every hour and may deviate from that commitment. Deviations
are settled at the real-time price:

    value = sum p_DA * q_DA  +  sum p_RT * (q - q_DA)  -  k * sum d

where q = discharge - charge is the net export, q_DA the committed export and
q the export actually delivered.

The day-ahead revenue of the commitment is already fixed, so the best physical
schedule depends only on the real-time prices. The commitment matters only in
settlement.

Information rule: the decision for hour t uses today's day-ahead prices
(published on D-1) and real-time prices of hours already over (up to t-1),
never the real-time price of hour t or later.
"""

import numpy as np
import pandas as pd
import pyomo.environ as pyo

from scheduler.backtest import DATA_FILE, run_backtest
from scheduler.battery import SOLVER


def load_rt_prices(path=DATA_FILE):
    """Real-time prices with one row per day and one column per hour 1 to 24.

    The one missing hour (24 July 2025, hour 19) takes the previous hour's price.
    """
    df = pd.read_excel(path)
    df["delivery_date"] = pd.to_datetime(df["delivery_date"])
    df = df.sort_values(["delivery_date", "hour_ending"])
    rt = df.pivot(index="delivery_date", columns="hour_ending", values="rt_price")
    return rt[list(range(1, 25))].ffill(axis=1).sort_index()


def plan_rest_of_day(battery, hours, soc_now, forecast):
    """Best schedule for the remaining hours against forecast real-time prices.

    Starts from the current state of charge and ends the day at the required
    level. Returns the charge and discharge for the first remaining hour, which
    is the only one carried out before re-planning.
    """
    m = pyo.ConcreteModel()
    m.H = pyo.Set(initialize=hours, ordered=True)
    m.charge = pyo.Var(m.H, bounds=(0.0, battery.power_mw))
    m.discharge = pyo.Var(m.H, bounds=(0.0, battery.power_mw))
    m.soc = pyo.Var(m.H, bounds=(0.0, battery.capacity_mwh))

    def energy_balance(m, h):
        previous = soc_now if h == hours[0] else m.soc[h - 1]
        return m.soc[h] == previous + battery.eta * m.charge[h] - m.discharge[h] / battery.eta

    m.energy_balance = pyo.Constraint(m.H, rule=energy_balance)
    m.end_of_day = pyo.Constraint(expr=m.soc[24] == battery.soc_start_mwh)
    m.value = pyo.Objective(
        expr=sum(forecast[h] * (m.discharge[h] - m.charge[h])
                 - battery.degradation_cost * m.discharge[h] for h in m.H),
        sense=pyo.maximize,
    )

    status = str(SOLVER.solve(m).solver.termination_condition).lower()
    if "optimal" not in status:
        raise RuntimeError(f"solver did not reach optimality: {status}")
    first = hours[0]
    return max(pyo.value(m.charge[first]), 0.0), max(pyo.value(m.discharge[first]), 0.0)


def run_day(battery, da, rt, last_gap, shrink, perfect=False):
    """Re-plan hour by hour through one day. Returns the charge and discharge carried out.

    Real-time forecast for future hour h, made at the start of hour t:
        forecast_h = DA_h + latest gap * shrink ** (h - t + 1)
    where latest gap = RT - DA in the last hour that is over.
    perfect=True uses the actual real-time prices instead (upper bound only).
    """
    charge, discharge = np.zeros(24), np.zeros(24)
    soc, gap = battery.soc_start_mwh, last_gap

    for t in range(1, 25):
        hours = list(range(t, 25))
        if perfect:
            forecast = {h: rt[h - 1] for h in hours}
        else:
            forecast = {h: da[h - 1] + gap * shrink ** (h - t + 1) for h in hours}

        c, d = plan_rest_of_day(battery, hours, soc, forecast)
        charge[t - 1], discharge[t - 1] = c, d
        soc += battery.eta * c - d / battery.eta

        # Hour t is now over, so its real-time price becomes known.
        gap = rt[t - 1] - da[t - 1]

    return charge, discharge


def run_realtime_backtest(da_prices, rt_prices, battery, commitments, shrink, perfect=False):
    """Real-time re-planning for every day that has a day-ahead commitment.

    commitments are the core strategy's schedules from day_ahead_commitments().
    Returns one row per day.
    """
    rows = []
    for day, (c_da, d_da, _, _) in commitments.items():
        da = da_prices.loc[day].to_numpy(dtype=float)
        rt = rt_prices.loc[day].to_numpy(dtype=float)
        previous = day - pd.Timedelta(days=1)
        last_gap = rt_prices.loc[previous, 24] - da_prices.loc[previous, 24]

        c, d = run_day(battery, da, rt, last_gap, shrink, perfect)
        q_da, q = d_da - c_da, d - c
        rows.append({
            "date": day,
            "value": float(np.dot(da, q_da) + np.dot(rt, q - q_da))
                     - battery.degradation_cost * d.sum(),
            "day_ahead_only": battery.settle(c_da, d_da, da),
            "deviation_mwh": np.abs(q - q_da).sum(),
            "discharged": d.sum(),
            "simultaneous_hours": int(((c > 1e-6) & (d > 1e-6)).sum()),
        })
    daily = pd.DataFrame(rows).set_index("date")
    daily["gain"] = daily["value"] - daily["day_ahead_only"]
    return daily


def day_ahead_commitments(da_prices, battery, start, end, n_days):
    """The core strategy's day-ahead schedules: similar-day median forecast, then the LP."""
    return run_backtest(da_prices, battery, start, end, n_days=n_days)[1]


def summarise(daily):
    """Headline numbers for one real-time run."""
    return {
        "total_cad": daily["value"].sum(),
        "day_ahead_only_cad": daily["day_ahead_only"].sum(),
        "gain_cad": daily["gain"].sum(),
        "gain_pct": 100 * daily["gain"].sum() / daily["day_ahead_only"].sum(),
        "days_with_gain": int((daily["gain"] > 0).sum()),
        "days_with_loss": int((daily["gain"] < 0).sum()),
        "deviation_mwh": daily["deviation_mwh"].sum(),
        "mwh_discharged": daily["discharged"].sum(),
        "simultaneous_hours": int(daily["simultaneous_hours"].sum()),
    }
