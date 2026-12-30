import random
import sqlite3

import pytest

from tradelab import analytics
from tradelab.algorithms import PriorityQueue, lower_bound, merge_sort
from tradelab.database import Database
from tradelab.market import CATALOGUE, Market
from tradelab.models import (
    STARTING_CASH, LimitBuy, LimitSell, MarketBuy, MarketSell, StopLoss,
    TradeError, format_pounds, parse_pounds)
from tradelab.service import TradingService


@pytest.fixture
def service():
    database = Database(":memory:")
    database.seed_stocks(CATALOGUE)
    yield TradingService(database, Market(seed=1))
    database.close()


@pytest.fixture
def user(service):
    return service.register("alice", "password123")


def set_price(service, price, symbol="ACRN"):
    service.market.stocks[symbol].set_price(price)


# Algorithms
@pytest.mark.parametrize("size", [0, 1, 2, 101])
def test_merge_sort(size):
    data = [random.Random(size).randint(0, 50) for _ in range(size)]
    assert merge_sort(data) == sorted(data)
    assert merge_sort(data, reverse=True) == sorted(data, reverse=True)


def test_merge_sort_is_stable():
    data = [(1, "a"), (0, "b"), (1, "c")]
    assert merge_sort(data, key=lambda x: x[0]) == [
        (0, "b"), (1, "a"), (1, "c")]


def test_lower_bound():
    assert [lower_bound([1, 3, 3, 7], x) for x in (0, 3, 4, 9)] == [0, 1, 3, 4]


def test_priority_queue_order_and_ties():
    queue = PriorityQueue()
    for priority, item in [(5, "e"), (1, "first"), (3, "c"), (1, "second")]:
        queue.push(priority, item)
    assert [queue.pop() for _ in range(4)] == ["first", "second", "c", "e"]
    with pytest.raises(IndexError):
        queue.pop()


# Money and market
def test_money_conversion():
    assert parse_pounds("£1,234.50") == 123450
    assert format_pounds(-123450) == "-£1,234.50"


@pytest.mark.parametrize("text", ["", "abc", "0", "-1", "1.234", "NaN"])
def test_invalid_money(text):
    with pytest.raises(TradeError):
        parse_pounds(text)


def test_same_seed_gives_same_prices():
    first, second = Market(seed=7), Market(seed=7)
    for _ in range(50):
        first.tick()
        second.tick()
    assert first.prices() == second.prices()
    assert all(price > 0 for price in first.prices().values())


# Accounts
def test_login_and_hashing(service, user):
    assert service.login("ALICE", "password123") == user
    assert "password123" not in service.db.find_user("alice")["password_hash"]
    with pytest.raises(TradeError):
        service.login("alice", "wrong-password")
    with pytest.raises(TradeError):
        service.register("Alice", "password123")


# Trading
def test_buy_then_sell_calculates_profit(service, user):
    set_price(service, 1000)
    service.place(MarketBuy(user, "ACRN", 10))
    set_price(service, 1200)
    service.place(MarketSell(user, "ACRN", 4))
    portfolio = service.portfolio(user)
    assert portfolio.cash == STARTING_CASH - 10_000 + 4_800
    assert portfolio.realised == 800
    assert portfolio.unrealised(service.market.prices()) == 1200
    assert portfolio.holdings["ACRN"].quantity == 6


def test_exact_cash_boundary(service, user):
    set_price(service, 1000)
    with pytest.raises(TradeError):
        service.place(MarketBuy(user, "ACRN", 1001))
    service.place(MarketBuy(user, "ACRN", 1000))
    assert service.portfolio(user).cash == 0


@pytest.mark.parametrize("quantity", [0, -1, 1.5, 1_000_001])
def test_invalid_quantity(service, user, quantity):
    with pytest.raises(TradeError):
        service.place(MarketBuy(user, "ACRN", quantity))


def test_cannot_sell_unowned_shares(service, user):
    with pytest.raises(TradeError):
        service.place(MarketSell(user, "ACRN", 1))


def test_limit_buy_waits_for_price(service, user):
    set_price(service, 1000)
    service.place(LimitBuy(user, "ACRN", 5, 900))
    service.process_orders()
    assert not service.portfolio(user).holdings
    set_price(service, 900)
    service.process_orders()
    assert service.portfolio(user).holdings["ACRN"].quantity == 5


@pytest.mark.parametrize("order_class, trigger, new_price", [
    (StopLoss, 800, 790), (LimitSell, 1200, 1210)])
def test_conditional_sells(service, user, order_class, trigger, new_price):
    set_price(service, 1000)
    service.place(MarketBuy(user, "ACRN", 5))
    service.place(order_class(user, "ACRN", 5, trigger))
    set_price(service, new_price)
    service.process_orders()
    assert not service.portfolio(user).holdings


def test_cancelled_order_never_fills(service, user):
    set_price(service, 1000)
    order = LimitBuy(user, "ACRN", 5, 900)
    service.place(order)
    assert service.db.cancel_order(user, order.order_id)
    set_price(service, 800)
    service.process_orders()
    assert not service.portfolio(user).holdings


def test_failed_fill_rolls_back(service, user):
    order = LimitBuy(user, "ACRN", 5, 900)
    service.place(order)
    with pytest.raises(sqlite3.IntegrityError):
        service.db.record_fill(order, 0)  # breaks the price CHECK
    assert service.db.order_status(order.order_id) == "OPEN"
    assert not service.db.trades(user)


def test_data_persists(tmp_path):
    path = tmp_path / "test.db"
    database = Database(path)
    database.seed_stocks(CATALOGUE)
    service = TradingService(database, Market(seed=1))
    user_id = service.register("bob", "password123")
    service.place(MarketBuy(user_id, "ACRN", 2))
    database.close()

    database = Database(path)
    reopened = TradingService(database, Market(database.saved_prices()))
    assert reopened.portfolio(user_id).holdings["ACRN"].quantity == 2
    database.close()


# Queries and analytics
def test_history_search_and_export(service, user, tmp_path):
    for symbol in ("BRZE", "ACRN", "BRZE"):
        service.place(MarketBuy(user, symbol, 1))
    assert len(service.history(user, "br")) == 2
    assert service.history(user, "zzz") == []
    path = tmp_path / "history.csv"
    service.export_history(user, path)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 4


def test_leaderboard_order(service, user):
    other = service.register("bob", "password123")
    set_price(service, 1000)
    service.place(MarketBuy(other, "ACRN", 10))
    set_price(service, 2000)
    assert [name for name, _ in service.leaderboard()] == ["bob", "alice"]


def test_analytics():
    assert analytics.moving_average([1, 2, 3, 4], 2) == [1.5, 2.5, 3.5]
    assert analytics.max_drawdown([100, 120, 90, 130]) == 0.25
    assert analytics.volatility([100]) is None
    assert analytics.sharpe_ratio([100, 100, 100]) is None