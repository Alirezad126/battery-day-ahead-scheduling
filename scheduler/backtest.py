"""Load the prices and run a backtest one delivery day at a time."""

from pathlib import Path

import numpy as np
import pandas as pd

from .forecast import persistence, similar_day_median

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "ieso_hourly_2025-05-03_2026-09-30.xlsx"


def load_prices(path=DATA_FILE):
    """Day-ahead prices with one row per day and one column per hour 1 to 24.

    Days with a missing price are dropped, which is only 22 May 2025.
    """
    df = pd.read_excel(path)
    df["delivery_date"] = pd.to_datetime(df["delivery_date"])
    df = df.sort_values(["delivery_date", "hour_ending"])
    prices = df.pivot(index="delivery_date", columns="hour_ending", values="da_price")
    return prices[list(range(1, 25))].dropna().sort_index()


def run_backtest(prices, battery, start, end, forecast="median", n_days=14, rule="optimal"):
    """Schedule every day from start to end and settle it at the actual prices.

    battery:  a Battery object
    forecast: "median", "persistence", or "perfect" (actual prices, benchmark only)
    rule:     "optimal" for the full LP, or "two_hour" to trade only in the two
              cheapest and two most expensive forecast hours

    Returns one row per day and a dict of the schedules, keyed by date.
    """
    rows, schedules = [], {}
    for day in prices.loc[start:end].index:
        actual = prices.loc[day].to_numpy(dtype=float)

        # Information rule: the bid for day D is made on the morning of D-1,
        # so the forecast may only use days up to and including D-2.
        history = prices[prices.index <= day - pd.Timedelta(days=2)]

        if forecast == "median":
            predicted = similar_day_median(history, day, n_days)
        elif forecast == "persistence":
            predicted = persistence(history)
        else:  # "perfect": breaks the rule on purpose, upper bound only
            predicted = actual

        charge_hours = discharge_hours = None
        if rule == "two_hour":
            order = np.argsort(predicted, kind="stable") + 1   # hours, cheapest first
            charge_hours, discharge_hours = set(order[:2]), set(order[-2:])

        # Schedule on the forecast, then settle the fixed schedule at actual prices.
        charge, discharge, soc = battery.schedule(predicted, charge_hours, discharge_hours)
        rows.append({
            "date": day,
            "value": battery.settle(charge, discharge, actual),
            "expected": battery.settle(charge, discharge, predicted),
            "discharged": discharge.sum(),
            "cycles": discharge.sum() / battery.capacity_mwh,
            "rank_corr": np.corrcoef(pd.Series(predicted).rank(), pd.Series(actual).rank())[0, 1],
            "spread": actual.max() - actual.min(),
        })
        schedules[day] = (charge, discharge, soc, predicted)

    return pd.DataFrame(rows).set_index("date"), schedules


def summarise(daily, ceiling=None):
    """Headline numbers for one backtest. ceiling is the perfect-foresight total."""
    value = daily["value"]
    metrics = {
        "total_cad": value.sum(),
        "cad_per_day": value.mean(),
        "loss_days": int((value < 0).sum()),
        "worst_day_cad": value.min(),
        "mwh_discharged": daily["discharged"].sum(),
        "cycles_per_day": daily["cycles"].mean(),
        "cad_per_mwh": value.sum() / daily["discharged"].sum(),
        "expected_cad": daily["expected"].sum(),
    }
    if ceiling:
        metrics["capture_pct"] = 100 * value.sum() / ceiling
    return metrics
