# Ontario hourly market data — assignment input

File: `ieso_hourly_2025-05-03_2026-09-30.xlsx` (516 days × 24 hours = 12,384 rows)
Source: IESO public market data.

## Columns

| Column | Unit | Description |
|---|---|---|
| `delivery_date` | date | Delivery day |
| `hour_ending` | 1–24 | Hour ending. Hour 1 covers 00:00–01:00 |
| `da_price` | CAD/MWh | Day-ahead Ontario Zonal Price |
| `rt_price` | CAD/MWh | Real-time Ontario Zonal Price (hourly) |
| `ontario_demand_mw` | MW | Ontario demand, hourly |

## Time convention

All times are Eastern Standard Time year-round, which is IESO market time. There is no daylight-saving shift: every day has exactly 24 hours.

## Data notes

- The data starts on 3 May 2025, the first full day of day-ahead prices after the renewed market launched.
- Missing values are left blank. They are:
  - `da_price` for all of 22 May 2025
  - `rt_price` for 24 July 2025, hour 19
  - `ontario_demand_mw` for 76 scattered hours, almost all between 3 and 8 May 2025
- Prices of exactly 0 are genuine. They occur in low-demand hours surrounded by other near-zero prices.
- Real-time prices are occasionally negative. Day-ahead prices in this period are not.
- Price spikes above 500 CAD/MWh are genuine, mostly on summer heat days and winter peaks.
- The backtest window (1 April – 30 September 2026) has no missing values.
