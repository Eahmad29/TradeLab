"""Statistics. These are ratios rather than money, so floats are suitable."""
import math
import statistics

from .market import TRADING_DAYS


def moving_average(values, window):
    """Running-total moving average. O(n), not O(n * window)."""
    values = list(values)
    if window < 1:
        raise ValueError("Window must be positive")
    if len(values) < window:
        return []
    total = sum(values[:window])
    averages = [total / window]
    for index in range(window, len(values)):
        total += values[index] - values[index - window]
        averages.append(total / window)
    return averages


def _returns(values):
    return [later / earlier - 1 for earlier, later in zip(values, values[1:])]


def volatility(values):
    """Annualised volatility, or None with too little data."""
    returns = _returns(values)
    if len(returns) < 2:
        return None
    return statistics.stdev(returns) * math.sqrt(TRADING_DAYS)


def sharpe_ratio(values):
    """Annualised Sharpe ratio, assuming a risk-free rate of zero."""
    returns = _returns(values)
    if len(returns) < 2:
        return None
    deviation = statistics.stdev(returns)
    if deviation == 0:
        return None
    return statistics.mean(returns) / deviation * math.sqrt(TRADING_DAYS)


def max_drawdown(values):
    """Largest fall from a peak, as a fraction of that peak."""
    peak = worst = 0
    for value in values:
        peak = max(peak, value)
        if peak:
            worst = max(worst, (peak - value) / peak)
    return worst