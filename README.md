# Battery day-ahead scheduling, Ontario

Decides when a 10 MW / 20 MWh battery should charge and discharge in the IESO
day-ahead market, and backtests it from 1 April to 30 September 2026.

The full method is in [METHODOLOGY.md](METHODOLOGY.md). The input data and
its notes are in [data/](data/README.md).

## Results

| Run | Total (CAD) | CAD/day | % of perfect foresight | Losing days |
|---|---:|---:|---:|---:|
| Perfect foresight | 131,624 | 719 | 100.0 | 0 |
| Strategy (14-day median) | 101,281 | 553 | 76.9 | 23 |
| Strategy, previous-day forecast | 92,325 | 505 | 70.1 | 25 |
| Simple 2-hour rule | 62,390 | 341 | 47.4 | 16 |

183 days. The strategy gets about three quarters of what perfect foresight
would earn, and 1.6 times the simple rule.

The 23 losing days cost 1,523 CAD between them, which is 1.5% of the total.
Most of them (20 of 23) fall on low-spread days, but a profitable schedule
existed on 22 of them, so the losses come from forecast error rather than from
an untradeable market.

## Running it

```bash
python3 -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

```bash
.venv/bin/python main.py
```

Takes under a minute. It picks the forecast window on development data, runs
the strategy and the benchmarks, breaks the results down by month, day type and
spread, sweeps the degradation cost, and writes everything to `results/`.

The tests check that every schedule is physically feasible, that no day beats
perfect foresight, and that the forecast for day D never sees D-1 or D:

```bash
.venv/bin/python -m pytest
```

Every backtest is tracked in MLflow (24 runs inside one parent "full study"
run, with parameters, metrics, a `stage` tag, and the result files attached as
artifacts). To browse them:

```bash
.venv/bin/mlflow ui --backend-store-uri sqlite:///mlflow.db
```

| File | What it is |
|---|---|
| `summary.csv` | the results table above |
| `tuning_lookback.csv` | forecast window selection on development data, plus backtest capture per window for robustness |
| `breakdown_month.csv`, `breakdown_day_type.csv`, `breakdown_spread.csv` | strategy against perfect foresight by month, weekday or weekend, and daily spread |
| `breakdown_loss_days.csv` | totals for the loss-making days |
| `sensitivity_degradation.csv` | degradation cost sweep |
| `daily_strategy.csv` | value and MWh per day |
| `runs.csv` | flat export of the MLflow runs, for reading without MLflow |
| `framework`, `day_comparison` | the two figures in the report (PNG and PDF) |
| `cumulative_value`, `sensitivity` | two further figures for the slides |

## Stretch task: real-time settlement

In the separate folder [realtime/](realtime/README.md). The battery re-plans
every hour during the delivery day and settles deviations from its day-ahead
schedule at real-time prices. It reuses the core code without changing it.

```bash
.venv/bin/python -m realtime.run_realtime
```

Result: +59,076 CAD (+58%) over the day-ahead strategy, tracked in the MLflow
experiment `battery-realtime`.

## Files

| File | What it does |
|---|---|
| `data/` | IESO hourly prices and demand, the assignment input |
| `scheduler/battery.py` | the `Battery` class: parameters, `schedule()` (the LP) and `settle()` |
| `scheduler/forecast.py` | `similar_day_median()` and `persistence()` |
| `scheduler/backtest.py` | `load_prices()`, `run_backtest()` (the day loop) and `summarise()` |
| `scheduler/plots.py` | the four figures |
| `main.py` | runs the study top to bottom and tracks it in MLflow |
| `tests/test_scheduler.py` | feasibility, information rule and benchmark checks |

## The battery

`Battery()` is the battery from the brief: 10 MW, 20 MWh, 10 MWh at the start
and end of each day, 85% round-trip efficiency, 15 CAD/MWh degradation. Any
parameter can be changed to model a different battery, and the backtest takes
the battery as an argument:

```python
from scheduler.battery import Battery
from scheduler.backtest import load_prices, run_backtest

big = Battery(power_mw=20, capacity_mwh=40)
daily, schedules = run_backtest(load_prices(), big, "2026-04-01", "2026-09-30")
```

The degradation sensitivity in `main.py` works this way, building
`Battery(degradation_cost=k)` for each cost. Every MLflow run records the
battery parameters it used.

## The model

One LP per day, since the state of charge is fixed at 10 MWh at both ends of
the day.

```
max   sum_h  p_h (d_h - c_h)  -  15 sum_h d_h

      soc_h = soc_{h-1} + eta_c c_h - d_h/eta_d     h = 1..24
      soc_0 = soc_24 = 10 MWh
      0 <= c_h, d_h <= 10 MW
      0 <= soc_h <= 20 MWh
```

Pyomo with HiGHS. There are no binaries to stop simultaneous charge and
discharge. That only pays at negative prices, which do not occur in this data,
and `main.py` asserts it on load.

## Assumptions

- 85% round trip split evenly, so each leg is sqrt(0.85) = 0.922.
- Price taker. 10 MW does not move the Ontario zonal price.
- Days with a missing day-ahead price are dropped. That is 22 May 2025 only,
  which falls in the development period. Nothing is imputed.
- The core study trades day-ahead only, with no reserves or capacity payments.
  Real-time settlement is the separate extension in [realtime/](realtime/README.md).

## Information rule

The bid for day D goes in on the morning of D-1, so the newest data is D-2.
Inside `run_backtest()` the history is cut at D-2 in one line, and only that
cut history is passed to the forecast. It cannot see the delivery day.

The perfect-foresight benchmark (`forecast="perfect"`) is the only exception. It
uses the actual prices on purpose, in its own clearly labelled branch.

The forecast window was chosen on 1 Aug 2025 to 31 Mar 2026, before the
backtest period.

## Sensitivity

| CAD/MWh | Strategy | Foresight | Capture | Cycles/day | Losing days |
|---:|---:|---:|---:|---:|---:|
| 0 | 161,673 | 193,501 | 83.6 | 1.44 | 1 |
| 5 | 139,167 | 170,001 | 81.9 | 1.21 | 2 |
| 10 | 120,050 | 149,816 | 80.1 | 1.10 | 7 |
| 15 | 101,281 | 131,624 | 76.9 | 1.00 | 23 |
| 20 | 83,186 | 114,968 | 72.4 | 0.90 | 34 |
| 25 | 55,978 | 99,969 | 56.0 | 0.74 | 50 |
| 30 | 40,368 | 86,588 | 46.6 | 0.61 | 47 |
| 40 | 14,964 | 65,485 | 22.9 | 0.37 | 50 |

A higher degradation cost takes value off every MWh and also makes the battery
cycle less, from 1.44 cycles a day down to 0.37. It also makes forecast errors
more expensive, since a trade in the wrong hours now pays degradation without
earning the spread. The gap to perfect foresight grows from about 30,000 to
50,500 CAD and the capture rate drops from 84% to 23%. So the more it costs to
cycle the battery, the more a better forecast is worth.

The strategy does best when the daily price shape is regular: capture is 85%
in July and August, 60% in April, and 57% on weekends against 80% on weekdays.
Price spikes are handled well. On 2 July, the best day, it earned 98% of
perfect foresight.
