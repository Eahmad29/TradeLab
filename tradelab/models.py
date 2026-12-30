"""Money helpers, orders, the order book and the portfolio."""
from abc import ABC, abstractmethod
from decimal import Decimal, InvalidOperation

from .algorithms import PriorityQueue

STARTING_CASH = 1_000_000  # £10,000 in pence


class TradeError(Exception):
    """A problem that can be shown directly to the user."""


def format_pounds(pence):
    sign = "-" if pence < 0 else ""
    return f"{sign}£{abs(pence) // 100:,}.{abs(pence) % 100:02d}"


def parse_pounds(text):
    """Convert text such as '£12.50' to pence without using floats."""
    cleaned = text.strip().replace("£", "").replace(",", "")
    try:
        pence = Decimal(cleaned) * 100
    except InvalidOperation:
        raise TradeError("Enter a price such as 12.50.") from None
    if not pence.is_finite() or pence <= 0:
        raise TradeError("The price must be greater than zero.")
    if pence != int(pence):
        raise TradeError("Use no more than two decimal places.")
    if pence > 100_000_000:
        raise TradeError("The price is too large.")
    return int(pence)


class Order(ABC):
    """Base class. Subclasses decide when they are triggered."""
    kind = ""
    side = ""
    needs_trigger = True
    falling = False  # True if triggered by the price falling

    def __init__(self, user_id, symbol, quantity, trigger=None, order_id=None):
        self.user_id = user_id
        self.symbol = symbol
        self.quantity = quantity
        self.trigger = trigger
        self.order_id = order_id

    @abstractmethod
    def is_triggered(self, price):
        """Return True if the order should execute at this price."""


class MarketOrder(Order):
    needs_trigger = False

    def is_triggered(self, price):
        return True


class MarketBuy(MarketOrder):
    kind, side = "Market buy", "BUY"


class MarketSell(MarketOrder):
    kind, side = "Market sell", "SELL"


class FallingOrder(Order):
    falling = True

    def is_triggered(self, price):
        return price <= self.trigger


class LimitBuy(FallingOrder):
    kind, side = "Limit buy", "BUY"


class StopLoss(FallingOrder):
    kind, side = "Stop-loss", "SELL"


class LimitSell(Order):
    kind, side = "Limit sell", "SELL"

    def is_triggered(self, price):
        return price >= self.trigger


ORDER_TYPES = {cls.kind: cls for cls in
               (MarketBuy, MarketSell, LimitBuy, LimitSell, StopLoss)}


class OrderBook:
    """Two heaps per stock, so only the next order needs checking."""

    def __init__(self):
        self._falling = {}
        self._rising = {}

    def add(self, order):
        side = self._falling if order.falling else self._rising
        queue = side.setdefault(order.symbol, PriorityQueue())
        # A falling price reaches the highest trigger first. Negating it
        # makes the min-heap behave as a max-heap.
        queue.push(-order.trigger if order.falling else order.trigger, order)

    def pop_triggered(self, symbol, price):
        triggered = []
        for side in (self._falling, self._rising):
            queue = side.get(symbol)
            while queue and queue.peek().is_triggered(price):
                triggered.append(queue.pop())
        return triggered


class Holding:
    def __init__(self):
        self.quantity = 0
        self.cost = 0  # total cost in pence of the shares still held

    @property
    def average_cost(self):
        return round(self.cost / self.quantity) if self.quantity else 0


class Portfolio:
    """The result of applying a user's trades in order."""

    def __init__(self):
        self.cash = STARTING_CASH
        self.realised = 0
        self.holdings = {}

    def apply(self, side, symbol, quantity, price):
        """Apply one trade, or raise TradeError and change nothing."""
        total = quantity * price
        if side == "BUY":
            if total > self.cash:
                raise TradeError(
                    f"This costs {format_pounds(total)} but you have "
                    f"{format_pounds(self.cash)}.")
            holding = self.holdings.setdefault(symbol, Holding())
            holding.quantity += quantity
            holding.cost += total
            self.cash -= total
            return

        holding = self.holdings.get(symbol)
        owned = holding.quantity if holding else 0
        if quantity > owned:
            raise TradeError(f"You own {owned} shares of {symbol}.")
        # Integer division is exact when the whole holding is sold,
        # so no stray pennies are left behind.
        cost_sold = holding.cost * quantity // holding.quantity
        holding.quantity -= quantity
        holding.cost -= cost_sold
        self.cash += total
        self.realised += total - cost_sold
        if holding.quantity == 0:
            del self.holdings[symbol]

    def unrealised(self, prices):
        return sum(h.quantity * prices[s] - h.cost
                   for s, h in self.holdings.items())

    def value(self, prices):
        return self.cash + sum(h.quantity * prices[s]
                               for s, h in self.holdings.items())