"""Day-ahead price forecasts.

Both forecasts receive only the price history up to day D-2. The backtest
cuts the history before calling them.
"""


def similar_day_median(history, day, n_days=14):
    """Hour-by-hour median of the last n days of the same type (weekday or weekend)."""
    is_weekend = day.dayofweek >= 5
    same_type = history[(history.index.dayofweek >= 5) == is_weekend]
    if same_type.empty:
        same_type = history
    return same_type.tail(n_days).median().to_numpy(dtype=float)


def persistence(history):
    """The prices of the latest available day, which is D-2."""
    return history.iloc[-1].to_numpy(dtype=float)
