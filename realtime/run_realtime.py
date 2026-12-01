"""Run the real-time settlement study: python -m realtime.run_realtime

Starts from the core strategy's day-ahead commitments and lets the battery
re-plan every hour during the delivery day. Tables and figures go to
realtime/results/. Every run is tracked in MLflow, experiment "battery-realtime".
"""

import os
from dataclasses import asdict
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
os.environ.setdefault("DO_NOT_TRACK", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow
import pandas as pd

from realtime import figures
from realtime.intraday import (day_ahead_commitments, load_rt_prices,
                               run_realtime_backtest, summarise)
from scheduler.backtest import load_prices
from scheduler.battery import Battery

DEVELOPMENT = ("2025-08-01", "2026-03-31")   # same periods as main.py
BACKTEST = ("2026-04-01", "2026-09-30")
N_DAYS = 14                                  # forecast window chosen in main.py
SHRINKS = [0.0, 0.5, 0.8, 1.0]               # how fast the real-time gap fades
RESULTS = Path(__file__).resolve().parent / "results"
TRACKING_URI = "sqlite:///" + str(Path(__file__).resolve().parent.parent / "mlflow.db")


def track(name, stage, battery, params, metrics):
    """Record one run in MLflow, inside the current study run."""
    with mlflow.start_run(run_name=name, nested=True):
        mlflow.set_tag("stage", stage)
        mlflow.log_params({**asdict(battery), "n_days": N_DAYS, **params})
        mlflow.log_metrics(metrics)


def main():
    RESULTS.mkdir(exist_ok=True)
    da, rt = load_prices(), load_rt_prices()
    battery = Battery()

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment("battery-realtime")
    with mlflow.start_run(run_name="realtime study"):

        # 1. Choose the forecast shrink on development data only.
        dev_commitments = day_ahead_commitments(da, battery, *DEVELOPMENT, n_days=N_DAYS)
        grid = {}
        for shrink in SHRINKS:
            result = summarise(run_realtime_backtest(da, rt, battery, dev_commitments, shrink))
            grid[shrink] = {"dev_gain_cad": result["gain_cad"], "dev_gain_pct": result["gain_pct"]}
            track(f"tuning shrink={shrink}", "tuning", battery,
                  {"shrink": shrink, "period": "development"}, result)
        best_shrink = max(grid, key=lambda shrink: grid[shrink]["dev_gain_cad"])
        print(f"Chosen on development data: shrink {best_shrink}")

        # 2. Backtest: day-ahead only, real-time re-planning, and two reference runs.
        commitments = day_ahead_commitments(da, battery, *BACKTEST, n_days=N_DAYS)
        setups = {
            "Real-time re-planning": {"shrink": best_shrink},
            "Re-planning on day-ahead prices only": {"shrink": 0.0},
            "Perfect real-time foresight": {"shrink": 0.0, "perfect": True},
        }
        dailies = {name: run_realtime_backtest(da, rt, battery, commitments, **setup)
                   for name, setup in setups.items()}
        summary = {"Day-ahead only": {"total_cad": dailies["Real-time re-planning"]["day_ahead_only"].sum()}}
        for name, setup in setups.items():
            summary[name] = summarise(dailies[name])
            track(name, "result", battery, {**setup, "period": "backtest"}, summary[name])

        # 3. Robustness: every setting on the backtest period. Reported only.
        for shrink in grid:
            result = summarise(run_realtime_backtest(da, rt, battery, commitments, shrink))
            grid[shrink]["backtest_gain_cad"] = result["gain_cad"]
            track(f"robustness shrink={shrink}", "robustness", battery,
                  {"shrink": shrink, "period": "backtest"}, result)

        # 4. Save tables and figures and attach them to the MLflow study run.
        chosen = dailies["Real-time re-planning"]
        for sim in dailies.values():
            assert sim["simultaneous_hours"].sum() == 0, "simultaneous charge and discharge found"
        tables = {
            "summary": pd.DataFrame(summary).T,
            "tuning": pd.DataFrame(grid).T.rename_axis("shrink"),
            "monthly_gain": chosen.groupby(chosen.index.strftime("%b"), sort=False)
                                  [["day_ahead_only", "value", "gain"]].sum(),
        }
        for name, table in tables.items():
            table.round(2).to_csv(RESULTS / f"{name}.csv")
            print(f"\n{name}\n{table.round(2).to_string()}")
        chosen.to_csv(RESULTS / "daily.csv")

        figures.framework(RESULTS)
        figures.cumulative_gain(dailies, RESULTS)
        figures.example_day(da, rt, battery, commitments, pd.Timestamp("2026-07-15"),
                            best_shrink, RESULTS)

        mlflow.log_param("chosen_shrink", best_shrink)
        mlflow.log_artifacts(str(RESULTS))
    print(f"\nDone. Tables and figures in {RESULTS}, runs in MLflow experiment 'battery-realtime'.")


if __name__ == "__main__":
    main()
