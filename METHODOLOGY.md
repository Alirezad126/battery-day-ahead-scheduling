# Methodology

What the code does, in the order it does it.

## 1. Data

The input is `data/ieso_hourly_2025-05-03_2026-09-30.xlsx`, which holds 12,384
rows, 516 days of 24 hours, from 3 May 2025 to 30 Sep 2026. All times are EST
year-round, so every day has 24 hours and no daylight saving handling is
needed.

Only `da_price` is used, since the battery settles day-ahead and the forecast
is built from day-ahead prices. Real-time price and demand are in the file but
not used. The obvious extensions would bring them in.

`load_prices()` pivots the data to 515 by 24, with dates as rows and
hours 1 to 24 as columns. Everything after that works on whole rows, which is
what makes the D-2 cutoff a single slice.

Days with any missing day-ahead price are dropped whole. That is 22 May 2025
only, which falls in the development period. The backtest window has no gaps,
so nothing is dropped there and nothing is imputed anywhere. Prices of exactly
zero are genuine according to the data README, so they are kept.

## 2. Battery

| Parameter | Value |
|---|---|
| Max charge and discharge power | 10 MW |
| Energy capacity | 20 MWh |
| Usable state of charge | 0 to 20 MWh |
| State of charge at start and end of day | 10 MWh |
| Round-trip efficiency | 85% |
| Degradation cost | 15 CAD per MWh discharged |

These are the defaults of the `Battery` class in `scheduler/battery.py`, so
`Battery()` is this battery and `Battery(capacity_mwh=40)` is a different one.
The class also holds the scheduling LP (`schedule()`) and the settlement
formula (`settle()`), so every run is tied to the battery it was made for.

The brief leaves the efficiency split open. It is split evenly here:

```
eta_c = eta_d = sqrt(0.85) = 0.92195
```

An even split does not favour either leg, and the round trip loses 15% either
way. The split changes how much is lost going in against coming out, but not
the total value, because everything charged is discharged the same day.

Charge and discharge are both measured at the grid connection, where
settlement happens. So `c_h` MWh drawn from the grid puts `eta_c * c_h` MWh
into the battery, and `d_h` MWh delivered to the grid takes `d_h / eta_d` out
of it.

Because the state of charge is pinned at 10 MWh at both ends of every day, the
183 days are 183 independent problems. That follows from the brief and is not
a simplification made here.

## 3. The LP

One LP per day, with three variables per hour.

| Symbol | Meaning | Bounds |
|---|---|---|
| `c_h` | energy drawn from the grid in hour h | 0 to 10 MWh |
| `d_h` | energy delivered to the grid in hour h | 0 to 10 MWh |
| `soc_h` | state of charge at the end of hour h | 0 to 20 MWh |

Each interval is one hour, so MW and MWh are interchangeable and the power
limit doubles as the per-hour energy limit.

```
max   sum_h  p_h (d_h - c_h)  -  15 sum_h d_h

      soc_h = soc_{h-1} + eta_c c_h - d_h/eta_d     h = 1..24
      soc_0 = 10
      soc_24 = 10
      0 <= c_h, d_h <= 10
      0 <= soc_h <= 20
```

That is 48 variables and 25 equality constraints. Pyomo 6.11 builds the model
and HiGHS solves it through `appsi_highs`. A day solves in a few
milliseconds, and the whole study comes to roughly 4,000 LPs in under a
minute.

### No binaries

The textbook version adds a binary per hour, with `c_h <= 10 u_h` and
`d_h <= 10 (1 - u_h)`, to stop the battery charging and discharging at the
same time.

That is not needed here. Doing both at once loses 15% on the round trip and
pays the degradation cost, so it only pays when the price is negative. The
data README states that day-ahead prices are never negative in this period,
and `main.py` asserts it:

```python
if (matrix.to_numpy() < 0).any():
    raise AssertionError(...)
```

If the data ever changes, the run fails instead of going quietly wrong.
Without the binaries the problem stays a pure LP, which is faster and returns
a global optimum rather than a branch-and-bound gap.

This was checked across all 183 days. No hour has both `c_h > 0` and
`d_h > 0`, the state of charge stays inside [0, 20], and it returns to exactly
10.0 MWh every day. If negative prices appeared, the binaries would go back in
and the model would become a MIP.

## 4. Forecast

The forecast does not need to get the price level right. The schedule depends
mainly on which hours are cheap and which are expensive. A forecast that is uniformly
40% low still ranks the hours correctly, so it produces nearly the same
schedule. The level only enters through the efficiency loss and the
degradation threshold, so it is not exactly the same. That is why the
brief can say a naive method is fine, and why the effort went into the
backtest instead.

Both forecasters receive a history that the backtest has already cut at D-2,
so neither can see the delivery day.

**`previous_day`** returns the 24 prices of the most recent day available,
which is D-2.

**`similar_day_median`** is the one used for the reported results:

1. Classify day D as a weekday or a weekend day.
2. Filter the history to days of the same type.
3. Take the last `n` of them.
4. For each hour, take the median across those `n` days.

Weekday against weekend matters because demand, and so the price shape,
differs between them. The weekday evening peak runs about 18 CAD/MWh higher at
HE 20 than the weekend one. A median rather than a mean stops one spike day
from dragging the whole profile up.

### Choosing n

The window was chosen on development data only, 1 Aug 2025 to 31 Mar 2026,
which sits entirely before the backtest window. It starts in August rather
than May so the forecaster has three months of history to work from.

| n | Development total (CAD) | Capture rate |
|---:|---:|---:|
| 1 | 178,946 | 59.2% |
| 3 | 187,326 | 61.9% |
| 5 | 200,032 | 66.1% |
| 7 | 204,390 | 67.6% |
| 10 | 203,754 | 67.4% |
| 14 | 214,356 | 70.9% |

n = 14 wins, and that is what the reported results use. The selection re-runs
every time `main.py` executes, so the reported number always comes from a
window chosen without seeing the test period.

After the fact, n = 14 was not the best choice for the backtest window. n = 10
would have returned 102,526 CAD, or 77.9%, against the 101,281 CAD and 76.9%
reported here. That one point is the cost of choosing honestly. Every window
from 5 upward lands between 76% and 78%, so the result does not hinge on this
parameter. The post-hoc table sits in
`results/robustness_lookback_posthoc.csv` and was not used to select anything.

## 5. Information rule

The schedule for day D is submitted on the morning of D-1, so the forecast may
only use delivery days up to and including D-2.

This is enforced by one line at the top of the day loop in `run_backtest()`:

```python
history = prices[prices.index <= day - pd.Timedelta(days=2)]
```

Only `history` is passed to the forecast. A forecast never receives the full
price table and never receives the delivery day's row, so the rule does not
depend on anyone remembering it.

For delivery day Saturday 11 April 2026, the history handed to the forecaster
ends on Thursday 9 April 2026. This was verified in code.

The perfect-foresight benchmark breaks the rule on purpose, since it is the
upper bound. It is the one branch of the loop that uses the actual prices:

```python
else:  # "perfect": breaks the rule on purpose, upper bound only
    predicted = actual
```

so the single place that sees the future is easy to find.

One thing is not being claimed. The data file is a single historical extract,
so all the prices sit on disk the whole time. The guarantee covers what
reaches the forecaster, not what exists in memory. A real system would also
face publication delays, revisions and late data, none of which this file
exposes.

## 6. Backtest loop

For each of the 183 delivery days in 1 Apr to 30 Sep 2026, in date order:

1. `history = prices[prices.index <= day - 2 days]`, everything up to D-2.
2. `predicted = similar_day_median(history, day, n)`, 24 predicted prices.
3. `charge, discharge, soc = battery.schedule(predicted)`, the LP solved against
   the forecast. This is the bid that would have been submitted.
4. The schedule is frozen. Nothing downstream changes it.
5. `battery.settle(charge, discharge, actual)`, the frozen schedule valued at day D's
   actual prices.

Steps 3 and 5 use different price vectors, and that separation is the whole
backtest. The schedule never sees the actual prices, and the settlement never
sees the forecast.

Settlement is applied identically to every strategy and benchmark:

```python
def settle(self, charge, discharge, prices):
    traded = float(np.dot(prices, discharge - charge))
    return traded - self.degradation_cost * float(discharge.sum())
```

which is the brief's formula unchanged.

Recorded per day: settled value, MWh discharged, `expected` (what the day
would have been worth if the forecast had come true), the rank correlation
between forecast and actual prices, and the day's price spread. The gap
between value and expected value is the cost of forecast error.

The direction of that gap is worth noting. The strategy expected 83,153 CAD
and realised 101,281, so it earned 18% more than it bid for. A 14-day median
smooths spikes away, so it understates the evening peak, and the battery
discharges into peaks that turn out better than predicted. That is the
opposite of the usual backtest failure, where a model promises more than the
market pays, and it follows directly from using a median rather than a mean.

## 7. Benchmarks

Both run through the same loop, the same LP and the same settlement function
as the strategy, so the comparison is fair by construction.

**Perfect foresight** uses the same LP with actual prices in place of the
forecast at step 2. This is the maximum for this battery on this price series
and the denominator of the capture rate.

**Simple 2-hour rule** charges in the two cheapest forecast hours and
discharges in the two most expensive. It runs as the same LP with the upper bounds on
`c_h` and `d_h` set to zero outside those hours:

```python
order = np.argsort(predicted, kind="stable") + 1   # hours, cheapest first
charge_hours, discharge_hours = set(order[:2]), set(order[-2:])
```

Doing it this way matters. Taken literally, charging 10 MW for two hours and
discharging 10 MW for two hours is infeasible. 20 MWh drawn from the grid
becomes 18.4 MWh stored, which would take the battery from 10 MWh to 28.4 MWh,
past its 20 MWh capacity. With an 85% round trip, energy neutrality means
`eta_c * C = D / eta_d`, so charge and discharge volumes cannot be equal.
Letting the solver handle it means the limits are enforced the same way as in
every other run. The rule uses the same forecast as the strategy, so the
comparison isolates the scheduling logic rather than the forecast.

## 8. Metrics

| Metric | Definition |
|---|---|
| `total_cad` | sum of daily settled value |
| `cad_per_day` | mean daily settled value |
| `capture_rate_pct` | 100 times total_cad divided by perfect foresight total_cad |
| `losing_days` | days with settled value below zero |
| `worst_day_cad`, `best_day_cad` | min and max daily value |
| `mwh_discharged` | total MWh delivered to the grid |
| `cycles_per_day` | mean daily MWh discharged divided by 20 MWh |

Capture rate is the main one. It normalises away how volatile the period
happened to be, which makes it the only number comparable across the
sensitivity sweep.

## 9. Sensitivity

The degradation cost is swept over 0, 5, 10, 15, 20, 25, 30 and 40 CAD/MWh.
Both the strategy and perfect foresight are re-run at each value, so the
capture rate is measured against the correct ceiling at every point rather
than against the 15 CAD/MWh one.

Degradation cost was picked over efficiency because it changes behaviour and
not just the total. It is the threshold that decides which days are worth
cycling at all. Results are in README.md.

## 10. Run tracking

Every execution of `main.py` is one MLflow parent run, "full study", in the
experiment `battery-day-ahead`, stored in `mlflow.db`. Inside it, each of the
24 backtests is a nested run with:

- a `stage` tag: `tuning`, `benchmark`, `robustness` or `sensitivity`,
- its parameters: forecast, window `n_days`, trading rule, period, degradation cost,
- its metrics from section 8.

The parent run also records the chosen window and has every result table and
figure attached as artifacts. Re-running adds a new study run rather than
overwriting the old one, so earlier results stay comparable. Browse with
`mlflow ui --backend-store-uri sqlite:///mlflow.db`. A flat copy of the runs is
also written to `results/runs.csv` for readers without MLflow.

## 11. Checks

- All 183 schedules checked hour by hour. No simultaneous charge and
  discharge, no power limit broken, state of charge inside [0, 20], and
  closing state of charge equal to 10.0 MWh to within 1e-6 on every day.
- The history handed to the forecaster for day D was confirmed to end on D-2.
- Every solve asserts optimal termination, so a bad status raises instead of
  returning a wrong schedule quietly.
- Negative prices asserted absent on load, since the no-binaries argument
  depends on it.
- `results/` was deleted and rebuilt from scratch, with identical numbers.
  There is no randomness anywhere in the pipeline.

## 12. Limitations

1. Day-ahead only. No real-time deviation, reserves, ancillary services or
   capacity payments, so the CAD figure understates what the asset would make.
2. Price taker. A 10 MW battery is small against roughly 16,800 MW average
   Ontario demand, so this is reasonable, but it would not hold for a fleet.
3. Deterministic. The LP treats the forecast as certain and will commit the
   full 10 MW to a predicted peak that may not arrive.
4. Degradation is flat at 15 CAD/MWh. Real degradation depends on depth of
   discharge, rate, temperature and state of charge, and is convex in depth.
5. No outages and no bid rejection. Every schedule is assumed accepted and
   delivered in full.
6. One spring and one summer, 183 days. Not a through-the-year figure, and
   winter peaks fall outside the period.
7. The forecast uses no demand, weather or temperature, and no calendar
   effects beyond weekday against weekend.

## 13. Next steps

1. Add demand and temperature to the forecast. IESO publishes a day-ahead
   demand forecast and demand is already in the file. Most of the gap to
   perfect foresight is on days with an irregular price shape: capture is 60%
   in April against 85% in July and August, and 57% on weekends against 80% on
   weekdays. Spike days are already handled well (98% on 2 July), so the gain
   is in telling regular-peak days from irregular ones. Section 9 shows the
   value of a better forecast rising as degradation cost rises.
2. Hedge the forecast with scenarios or a robust formulation, so the battery
   stops committing full power to a peak that may not arrive. That should cut
   into the 23 losing days, which cost 1,523 CAD between them.
3. Co-optimise real time. Let the battery deviate from the day-ahead schedule
   and settle the difference at real-time prices. Real-time prices are more
   volatile here than day-ahead, with sigma of 78 against 58, and occasionally
   negative.
4. Reserve capacity for peak hours, which is the first stretch task, and
   quantify what holding capacity back costs in arbitrage value.
