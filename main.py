"""Run the full study: python main.py

Tables and figures go to results/. Every backtest is tracked in MLflow.
To browse the runs: mlflow ui --backend-store-uri sqlite:///mlflow.db
"""

import os
from dataclasses import asdict
from pathlib import Path

# MLflow's usage telemetry waits on the network and slows the run down a lot.
os.environ.setdefault("MLFLOW_DISABLE_TELEMETRY", "true")
os.environ.setdefault("DO_NOT_TRACK", "true")
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

import mlflow
import numpy as np
import pandas as pd

from scheduler import plots
from scheduler.backtest import load_prices, run_backtest, summarise
from scheduler.battery import Battery

DEVELOPMENT = ("2025-08-01", "2026-03-31")   # used only to choose the forecast window
BACKTEST = ("2026-04-01", "2026-09-30")      # the reported period
WINDOWS = [1, 3, 5, 7, 10, 14]
DEGRADATION_COSTS = [0, 5, 10, 15, 20, 25, 30, 40]
RESULTS = Path("results")


def track(name, stage, battery, params, metrics):
    """Record one backtest as an MLflow run inside the current study."""
    with mlflow.start_run(run_name=name, nested=True):
        mlflow.set_tag("stage", stage)
        mlflow.log_params({**asdict(battery), **params})
        mlflow.log_metrics(metrics)


def by_group(strategy, foresight, groups):
    """Strategy against perfect foresight for each group of days."""
    days = strategy.assign(foresight=foresight["value"], loss=strategy["value"] < 0)
    table = days.groupby(groups, sort=False, observed=True).agg(
        days=("value", "size"),
        strategy_cad=("value", "sum"),
        foresight_cad=("foresight", "sum"),
        rank_corr=("rank_corr", "mean"),
        mean_spread=("spread", "mean"),
        loss_days=("loss", "sum"),
    )
    table["capture_pct"] = 100 * table["strategy_cad"] / table["foresight_cad"]
    return table


def main():
    RESULTS.mkdir(exist_ok=True)
    prices = load_prices()
    battery = Battery()   # the battery from the brief
    assert (prices.to_numpy() >= 0).all(), "negative prices: the LP would need binaries"

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("battery-day-ahead")
    with mlflow.start_run(run_name="full study") as study:

        # 1. Choose the forecast window n on development data only.
        dev_ceiling = run_backtest(prices, battery, *DEVELOPMENT, forecast="perfect")[0]["value"].sum()
        tuning = {}
        for n in WINDOWS:
            daily, _ = run_backtest(prices, battery, *DEVELOPMENT, n_days=n)
            tuning[n] = summarise(daily, dev_ceiling)
            track(f"tuning n={n}", "tuning", battery,
                  {"forecast": "median", "n_days": n, "period": "development"}, tuning[n])
        best_n = max(tuning, key=lambda n: tuning[n]["total_cad"])
        print(f"Chosen forecast window: {best_n} days")

        # 2. Backtest the strategy and the three benchmarks.
        setups = {
            "Perfect foresight": {"forecast": "perfect"},
            "Similar-day median": {"forecast": "median", "n_days": best_n},
            "Persistence": {"forecast": "persistence"},
            "Two-hour rule": {"forecast": "median", "n_days": best_n, "rule": "two_hour"},
        }
        runs = {name: run_backtest(prices, battery, *BACKTEST, **setup) for name, setup in setups.items()}
        ceiling = runs["Perfect foresight"][0]["value"].sum()
        summary = {}
        for name, setup in setups.items():
            summary[name] = summarise(runs[name][0], ceiling)
            track(name, "benchmark", battery, {**setup, "period": "backtest"}, summary[name])

        # 3. Where the strategy does well and where it loses value.
        strategy, foresight = runs["Similar-day median"][0], runs["Perfect foresight"][0]
        breakdowns = {
            "month": by_group(strategy, foresight, strategy.index.strftime("%b")),
            "day_type": by_group(strategy, foresight,
                                 np.where(strategy.index.dayofweek < 5, "Weekday", "Weekend")),
            "spread": by_group(strategy, foresight, pd.qcut(strategy["spread"], 3, labels=[
                "Lowest-spread third", "Middle third", "Highest-spread third"])),
        }
        loss = strategy["value"] < 0
        loss_days = pd.Series({
            "loss_days": int(loss.sum()),
            "strategy_cad": strategy["value"][loss].sum(),
            "worst_day_cad": strategy["value"].min(),
            "foresight_cad": foresight["value"][loss].sum(),
            "foresight_profitable_days": int((foresight["value"][loss] > 1e-6).sum()),
            "rank_corr": strategy["rank_corr"][loss].mean(),
            "mean_spread": strategy["spread"][loss].mean(),
        })

        # 4. Robustness: every window on the backtest period. Reported only,
        #    the window was already chosen in step 1.
        for n in WINDOWS:
            result = summarise(run_backtest(prices, battery, *BACKTEST, n_days=n)[0], ceiling)
            tuning[n]["backtest_capture_pct"] = result["capture_pct"]
            track(f"robustness n={n}", "robustness", battery,
                  {"forecast": "median", "n_days": n, "period": "backtest"}, result)

        # 5. Sensitivity to the degradation cost: the same battery with a different k.
        sensitivity = {}
        for k in DEGRADATION_COSTS:
            variant = Battery(degradation_cost=float(k))
            best = run_backtest(prices, variant, *BACKTEST, forecast="perfect")[0]["value"].sum()
            result = summarise(run_backtest(prices, variant, *BACKTEST, n_days=best_n)[0], best)
            result["foresight_cad"] = best
            sensitivity[k] = result
            track(f"degradation k={k}", "sensitivity", variant,
                  {"forecast": "median", "n_days": best_n}, result)

        # 6. Save the tables and figures and attach them to the MLflow study run.
        tables = {
            "summary": pd.DataFrame(summary).T,
            "tuning_lookback": pd.DataFrame(tuning).T.rename_axis("n_days"),
            "sensitivity_degradation": pd.DataFrame(sensitivity).T
                .rename(columns={"total_cad": "strategy_cad"}).rename_axis("degradation_cost"),
            **{f"breakdown_{name}": table for name, table in breakdowns.items()},
        }
        for name, table in tables.items():
            # Capture rates are rounded once, to the 1 decimal used in the report.
            table = table.round({"capture_pct": 1, "backtest_capture_pct": 1}).round(2)
            table.to_csv(RESULTS / f"{name}.csv")
            print(f"\n{name}\n{table.to_string()}")
        loss_days.round(2).to_csv(RESULTS / "breakdown_loss_days.csv", header=False)
        print(f"\nloss days\n{loss_days.round(2).to_string()}")
        strategy.to_csv(RESULTS / "daily_strategy.csv")

        best_day, worst_day = strategy["value"].idxmax(), strategy["value"].idxmin()
        plots.framework(RESULTS)
        plots.cumulative_value({name: daily for name, (daily, _) in runs.items()}, RESULTS)
        plots.sensitivity(tables["sensitivity_degradation"], RESULTS)
        plots.day_comparison(prices, [best_day, worst_day],
                             runs["Similar-day median"], runs["Perfect foresight"], RESULTS)

        mlflow.log_param("chosen_n_days", best_n)
        mlflow.log_artifacts(str(RESULTS))

    # A flat copy of every tracked run, for readers without MLflow.
    mlflow.search_runs(
        experiment_names=["battery-day-ahead"],
        filter_string=f"tags.mlflow.parentRunId = '{study.info.run_id}'",
    ).to_csv(RESULTS / "runs.csv", index=False)
    print(f"\nDone. Tables and figures in {RESULTS}/, runs in MLflow (mlflow.db).")


if __name__ == "__main__":
    main()
