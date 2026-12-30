"""Business rules. This layer knows nothing about the GUI."""
import csv
import sqlite3

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from .algorithms import lower_bound, merge_sort
from .models import ORDER_TYPES, OrderBook, Portfolio, TradeError

MAX_QUANTITY = 1_000_000


class TradingService:
    def __init__(self, database, market):
        self.db = database
        self.market = market
        self._hasher = PasswordHasher()  # generates a random salt per hash
        self._book = OrderBook()
        for row in self.db.open_orders():
            self._book.add(ORDER_TYPES[row["kind"]](
                row["user_id"], row["symbol"], row["quantity"],
                row["trigger_pence"], row["id"]))

    # Accounts
    def register(self, username, password):
        username = username.strip()
        if not (3 <= len(username) <= 20 and username.isalnum()):
            raise TradeError("Username must be 3-20 letters or digits.")
        if not 8 <= len(password) <= 128:
            raise TradeError("Password must be 8-128 characters.")
        try:
            return self.db.add_user(username, self._hasher.hash(password))
        except sqlite3.IntegrityError:
            raise TradeError("That username is taken.") from None

    def login(self, username, password):
        user = self.db.find_user(username.strip())
        # The same message is used for both failures, so it does not
        # reveal which usernames exist.
        error = TradeError("Incorrect username or password.")
        if user is None:
            raise error
        try:
            self._hasher.verify(user["password_hash"], password)
        except VerifyMismatchError:
            raise error from None
        return user["id"]

    # Trading
    def portfolio(self, user_id):
        """Rebuild the portfolio from trades, the only source of truth."""
        portfolio = Portfolio()
        for trade in self.db.trades(user_id):
            portfolio.apply(ORDER_TYPES[trade["kind"]].side, trade["symbol"],
                            trade["quantity"], trade["price_pence"])
        return portfolio

    def place(self, order):
        """Validate an order, then fill it or add it to the book."""
        if order.symbol not in self.market.stocks:
            raise TradeError("Unknown stock.")
        if (not isinstance(order.quantity, int)
                or not 1 <= order.quantity <= MAX_QUANTITY):
            raise TradeError("Quantity must be between 1 and 1,000,000.")

        if not order.needs_trigger:
            return self._fill(order)

        if order.trigger is None or order.trigger <= 0:
            raise TradeError("Enter a trigger price.")
        if order.side == "SELL":
            holding = self.portfolio(order.user_id).holdings.get(order.symbol)
            if holding is None or holding.quantity < order.quantity:
                raise TradeError("You do not own enough shares.")
        self.db.add_open_order(order)
        self._book.add(order)
        return f"{order.kind} order placed for {order.symbol}."

    def _fill(self, order):
        price = self.market.price(order.symbol)
        # Applying the trade to a rebuilt portfolio checks cash and shares.
        self.portfolio(order.user_id).apply(
            order.side, order.symbol, order.quantity, price)
        self.db.record_fill(order, price)
        return f"{order.kind} filled: {order.quantity} {order.symbol}."

    def process_orders(self):
        """Attempt every order triggered by the current prices."""
        messages = []
        for symbol, price in self.market.prices().items():
            for order in self._book.pop_triggered(symbol, price):
                # Cancelled orders stay in the heap until they surface here.
                if self.db.order_status(order.order_id) != "OPEN":
                    continue
                try:
                    messages.append(self._fill(order))
                except TradeError as error:
                    self.db.reject_order(order.order_id)
                    messages.append(f"{order.kind} rejected: {error}")
        return messages

    def tick(self, user_id):
        self.market.tick()
        messages = self.process_orders()
        prices = self.market.prices()
        self.db.save_prices(prices)
        self.db.add_snapshot(user_id, self.portfolio(user_id).value(prices))
        return messages

    # Queries
    def history(self, user_id, search="", sort_by="Date", descending=True):
        rows = [{
            "Date": trade["executed_at"],
            "Symbol": trade["symbol"],
            "Type": trade["kind"],
            "Quantity": trade["quantity"],
            "Price": trade["price_pence"],
            "Total": trade["quantity"] * trade["price_pence"],
            "id": trade["id"],
        } for trade in self.db.trades(user_id)]

        prefix = search.strip().upper()
        if prefix:
            # Once sorted by symbol, matching rows sit next to each other,
            # so binary search can find the first one.
            rows = merge_sort(rows, key=lambda row: row["Symbol"])
            start = lower_bound(rows, prefix, key=lambda row: row["Symbol"])
            end = start
            while (end < len(rows)
                   and rows[end]["Symbol"].startswith(prefix)):
                end += 1
            rows = rows[start:end]
        return merge_sort(rows, key=lambda row: (row[sort_by], row["id"]),
                          reverse=descending)

    def export_history(self, user_id, path):
        fields = ["Date", "Symbol", "Type", "Quantity", "Price", "Total"]
        with open(path, "w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["Date (UTC)", "Symbol", "Type", "Quantity",
                             "Price (pence)", "Total (pence)"])
            for row in self.history(user_id):
                writer.writerow([row[field] for field in fields])

    def leaderboard(self):
        prices = self.market.prices()
        entries = [(user["username"], self.portfolio(user["id"]).value(prices))
                   for user in self.db.users()]
        return merge_sort(entries, key=lambda entry: entry[1], reverse=True)