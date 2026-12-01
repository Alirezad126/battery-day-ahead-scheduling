# Stretch task: real-time settlement

Lets the battery deviate from its day-ahead schedule during the delivery day,
settles the difference at real-time prices, and measures whether that adds
value. It builds on the core study and does not change it.

```bash
.venv/bin/python -m realtime.run_realtime
```

Takes about 2 minutes. Results go to `realtime/results/`, and every run is
tracked in MLflow in the experiment `battery-realtime` (same `mlflow.db` as the
core study).

## How it works

1. **Day-ahead commitment.** The core strategy's schedule for day D, made on the
   morning of D-1 from the similar-day median forecast. It is settled at the
   day-ahead price and never changes.
2. **Hourly re-planning on day D.** At the start of every hour the battery
   re-plans the rest of the day with an LP, starting from its current state of
   charge and ending at 10 MWh. It carries out the first hour only, then
   re-plans.
3. **Settlement.** Every MWh of difference between what the battery actually did
   and what it committed is settled at the real-time price:

   value = sum p_DA q_DA + sum p_RT (q − q_DA) − k sum d

## What the re-planning knows

At the start of hour t it uses only:

- today's day-ahead prices, published on D-1,
- the battery's own commitment,
- real-time prices of hours already over (up to t-1),
- its current state of charge.

Real-time prices of hour t and later are forecast as

forecast_h = DA_h + latest gap × shrink^(h − t + 1)

where the latest gap is real-time minus day-ahead in the last hour that is
over.

The day-ahead revenue of the commitment is already fixed, so the best physical
schedule depends only on the forecast real-time prices. The commitment matters
only in settlement.

## Tuning

`shrink` was chosen on the development period (Aug 2025 to Mar 2026) only,
from 0, 0.5, 0.8 and 1.0. The best value was **0.5**. `results/tuning.csv` also
shows every value on the backtest period, for robustness only.

## Results, 1 April to 30 September 2026

| Run | Total (CAD) | Gain over day-ahead only |
|---|---:|---:|
| Day-ahead only (core strategy) | 101,281 | |
| Re-planning on day-ahead prices only (shrink 0) | 135,229 | +33,948 (+33.5%) |
| **Real-time re-planning** (shrink 0.5) | **160,356** | **+59,076 (+58.3%)** |
| Perfect real-time foresight (upper bound only) | 332,513 | +231,232 |

- The gain has two sources. About 33,900 CAD comes from knowing the actual
  day-ahead prices, which are published after the bid and are a much better
  guide than the median forecast. The other 25,100 CAD comes from the
  persistence of the real-time gap within the day.
- With shrink 0 the forecast is the day-ahead price itself, which often has two
  hours at exactly the same price. Which of the two the solver picks does not
  change the value at day-ahead prices, but it moves the real-time settlement by
  a few hundred CAD.
- Real-time re-planning beats day-ahead only on 128 days and loses on 55.
  August is the only month with a net loss (−1,977 CAD).
- The upper bound is far above every achievable result. The real-time price
  itself is the hard part to forecast.

## Checks

On all 183 days: state of charge stays within 0 to 20 MWh and ends at 10 MWh,
power never exceeds 10 MW, and charging and discharging never happen in the
same hour.

## Limitations

- The battery is assumed to be a price taker in real time and free to deviate.
  In the IESO market, real-time operation of a dispatchable resource follows
  its offers and dispatch instructions, so the real gain would depend on how
  those are submitted.
- The real-time forecast is a simple persistence rule. A forecast using demand
  or weather could close more of the gap to the upper bound.

## Files

| File | What it does |
|---|---|
| `intraday.py` | real-time prices, the hourly re-planning LP, the day loop and settlement |
| `run_realtime.py` | tunes on development data, runs the backtest, tracks in MLflow |
| `figures.py` | the workflow diagram, cumulative gain and the 15 July example day |
