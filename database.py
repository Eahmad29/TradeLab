"""All SQL lives here. Every query uses parameters."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stocks (
    symbol TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price_pence INTEGER NOT NULL CHECK (price_pence > 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    symbol TEXT NOT NULL REFERENCES stocks(symbol),
    kind TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    trigger_pence INTEGER,
    status TEXT NOT NULL
        CHECK (status IN ('OPEN', 'FILLED', 'CANCELLED', 'REJECTED'))
);
CREATE TABLE IF NOT EXISTS trades (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    price_pence INTEGER NOT NULL CHECK (price_pence > 0),
    executed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS watchlist (
    user_id INTEGER NOT NULL REFERENCES users(id),
    symbol TEXT NOT NULL REFERENCES stocks(symbol),
    PRIMARY KEY (user_id, symbol)
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    value_pence INTEGER NOT NULL
);
"""


class Database:
    def __init__(self, path):
        self.connection = sqlite3.connect(path)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.executescript(SCHEMA)

    def close(self):
        self.connection.close()

    def _all(self, sql, parameters=()):
        return self.connection.execute(sql, parameters).fetchall()

    def _write(self, sql, parameters=()):
        # "with connection" commits on success and rolls back on an error.
        with self.connection:
            return self.connection.execute(sql, parameters)

    # Stocks
    def seed_stocks(self, catalogue):
        with self.connection:
            self.connection.executemany(
                "INSERT OR IGNORE INTO stocks VALUES (?, ?, ?)",
                [(row[0], row[1], row[2]) for row in catalogue])

    def saved_prices(self):
        return {row["symbol"]: row["price_pence"]
                for row in self._all("SELECT symbol, price_pence FROM stocks")}

    def save_prices(self, prices):
        with self.connection:
            self.connection.executemany(
                "UPDATE stocks SET price_pence = ? WHERE symbol = ?",
                [(price, symbol) for symbol, price in prices.items()])

    # Users
    def add_user(self, username, password_hash):
        return self._write(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, password_hash)).lastrowid

    def find_user(self, username):
        return self.connection.execute(
            "SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    def users(self):
        return self._all("SELECT id, username FROM users")

    # Orders and trades
    def add_open_order(self, order):
        order.order_id = self._write(
            "INSERT INTO orders "
            "(user_id, symbol, kind, quantity, trigger_pence, status) "
            "VALUES (?, ?, ?, ?, ?, 'OPEN')",
            (order.user_id, order.symbol, order.kind, order.quantity,
             order.trigger)).lastrowid

    def record_fill(self, order, price):
        """Save the order status and the trade together, or save neither."""
        with self.connection:
            order_id = order.order_id
            if order_id is None:
                order_id = self.connection.execute(
                    "INSERT INTO orders "
                    "(user_id, symbol, kind, quantity, status) "
                    "VALUES (?, ?, ?, ?, 'FILLED')",
                    (order.user_id, order.symbol, order.kind,
                     order.quantity)).lastrowid
            else:
                self.connection.execute(
                    "UPDATE orders SET status = 'FILLED' WHERE id = ?",
                    (order_id,))
            self.connection.execute(
                "INSERT INTO trades (order_id, price_pence) VALUES (?, ?)",
                (order_id, price))
        order.order_id = order_id

    def order_status(self, order_id):
        row = self.connection.execute(
            "SELECT status FROM orders WHERE id = ?", (order_id,)).fetchone()
        return row["status"] if row else None

    def reject_order(self, order_id):
        self._write("UPDATE orders SET status = 'REJECTED' WHERE id = ?",
                    (order_id,))

    def cancel_order(self, user_id, order_id):
        cursor = self._write(
            "UPDATE orders SET status = 'CANCELLED' "
            "WHERE id = ? AND user_id = ? AND status = 'OPEN'",
            (order_id, user_id))
        return cursor.rowcount == 1

    def open_orders(self, user_id=None):
        return self._all(
            "SELECT * FROM orders WHERE status = 'OPEN' "
            "AND (? IS NULL OR user_id = ?) ORDER BY id", (user_id, user_id))

    def trades(self, user_id):
        return self._all(
            "SELECT t.id, t.executed_at, t.price_pence, "
            "o.symbol, o.kind, o.quantity "
            "FROM trades t JOIN orders o ON o.id = t.order_id "
            "WHERE o.user_id = ? ORDER BY t.id", (user_id,))

    # Watchlist
    def watchlist(self, user_id):
        return {row["symbol"] for row in self._all(
            "SELECT symbol FROM watchlist WHERE user_id = ?", (user_id,))}

    def toggle_watch(self, user_id, symbol):
        if symbol in self.watchlist(user_id):
            self._write("DELETE FROM watchlist "
                        "WHERE user_id = ? AND symbol = ?", (user_id, symbol))
        else:
            self._write("INSERT INTO watchlist VALUES (?, ?)",
                        (user_id, symbol))

    # Portfolio values over time
    def add_snapshot(self, user_id, value):
        self._write("INSERT INTO snapshots (user_id, value_pence) "
                    "VALUES (?, ?)", (user_id, value))

    def snapshots(self, user_id):
        return [row["value_pence"] for row in self._all(
            "SELECT value_pence FROM snapshots WHERE user_id = ? ORDER BY id",
            (user_id,))]