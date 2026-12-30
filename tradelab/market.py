"""Simulated market. One tick represents one trading day."""
import math
import random
from collections import deque

TRADING_DAYS = 252

# symbol, name, starting price in pence, annual drift, annual volatility
CATALOGUE = [
    ("ACRN", "Acorn Foods", 1250, 0.05, 0.15),
    ("BRZE", "Breeze Energy", 3420, 0.08, 0.28),
    ("CBLT", "Cobalt Mining", 875, 0.06, 0.40),
    ("DRFT", "Drift Motors", 5600, 0.12, 0.50),
    ("EMBR", "Ember Games", 2100, 0.10, 0.45),
    ("FJRD", "Fjord Shipping", 1630, 0.04, 0.22),
    ("GLXY", "Galaxy Telecom", 940, 0.03, 0.18),
    ("HELX", "Helix Biotech", 7200, 0.15, 0.60),
    ("IRIS", "Iris Optics", 2850, 0.07, 0.25),
    ("JADE", "Jade Banking", 4100, 0.05, 0.20),
    ("KITE", "Kite Airlines", 680, 0.02, 0.38),
    ("LUMN", "Lumen Software", 9900, 0.14, 0.35),
]


class Stock:
    """A company whose price follows geometric Brownian motion."""

    def __init__(self, symbol, name, price_pence, drift, volatility):
        self.symbol = symbol
        self.name = name
        self.drift = drift
        self.volatility = volatility
        self.history = deque(maxlen=500)
        self.set_price(price_pence)

    @property
    def price(self):
        """The tradable price in whole pence."""
        return self.history[-1]

    def set_price(self, price_pence):
        # The model keeps a float so that rounding errors do not accumulate.
        # Only the rounded integer is ever used as money.
        self._model_price = float(price_pence)
        self.history.append(max(1, round(price_pence)))

    def step(self, rng):
        dt = 1 / TRADING_DAYS
        trend = (self.drift - self.volatility ** 2 / 2) * dt
        shock = self.volatility * math.sqrt(dt) * rng.gauss(0, 1)
        self.set_price(max(1.0, self._model_price * math.exp(trend + shock)))


class Market:
    """Holds every stock and moves them forward together."""

    def __init__(self, saved_prices=None, seed=None):
        saved_prices = saved_prices or {}
        self._rng = random.Random(seed)
        self.stocks = {
            symbol: Stock(symbol, name, saved_prices.get(symbol, price),
                          drift, volatility)
            for symbol, name, price, drift, volatility in CATALOGUE
        }

    def price(self, symbol):
        return self.stocks[symbol].price

    def prices(self):
        return {symbol: stock.price for symbol, stock in self.stocks.items()}

    def tick(self):
        for stock in self.stocks.values():
            stock.step(self._rng)