"""PyQt6 interface. It displays data and passes actions to the service."""
import sqlite3

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFileDialog,
    QFormLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QSpinBox, QTableWidget, QTableWidgetItem,
    QTabWidget, QVBoxLayout, QWidget)
import pyqtgraph as pg

from . import analytics
from .models import ORDER_TYPES, TradeError, format_pounds, parse_pounds

AVERAGE_WINDOW = 20


def make_table(headers):
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionBehavior(
        QAbstractItemView.SelectionBehavior.SelectRows)
    table.horizontalHeader().setSectionResizeMode(
        QHeaderView.ResizeMode.Stretch)
    table.verticalHeader().hide()
    return table


def fill_table(table, rows):
    """Update cells in place so the user's selection survives each tick."""
    table.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            item = table.item(r, c)
            if item is None:
                table.setItem(r, c, QTableWidgetItem(str(value)))
            else:
                item.setText(str(value))


class LoginDialog(QDialog):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self.user_id = None
        self.setWindowTitle("TradeLab - Log in")

        self.username = QLineEdit()
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.EchoMode.Password)
        self.message = QLabel("Virtual money only.")
        login = QPushButton("Log in")
        register = QPushButton("Create account")
        login.setDefault(True)
        login.clicked.connect(lambda: self._submit(service.login))
        register.clicked.connect(lambda: self._submit(service.register))

        form = QFormLayout(self)
        form.addRow("Username", self.username)
        form.addRow("Password", self.password)
        form.addRow(self.message)
        form.addRow(login)
        form.addRow(register)

    def _submit(self, action):
        try:
            self.user_id = action(self.username.text(), self.password.text())
        except TradeError as error:
            self.message.setText(str(error))
        else:
            self.accept()


class MainWindow(QMainWindow):
    def __init__(self, service, user_id):
        super().__init__()
        self.service = service
        self.user_id = user_id
        self.symbol = next(iter(service.market.stocks))
        self.setWindowTitle("TradeLab - Virtual trading simulator")
        self.resize(1200, 750)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_tick)

        left = QVBoxLayout()
        self.watch_only = QCheckBox("Show watchlist only")
        self.watch_only.toggled.connect(self._refresh)
        self.stock_table = make_table(["Watch", "Symbol", "Name", "Price"])
        self.stock_table.cellClicked.connect(self._select_stock)
        watch = QPushButton("Add/remove selected stock from watchlist")
        watch.clicked.connect(self._toggle_watch)
        for widget in (self.watch_only, self.stock_table, watch):
            left.addWidget(widget)

        right = QVBoxLayout()
        right.addLayout(self._build_controls())
        right.addWidget(self._build_chart(), 2)
        right.addLayout(self._build_ticket())
        right.addWidget(self._build_tabs(), 2)

        root = QWidget()
        layout = QHBoxLayout(root)
        layout.addLayout(left, 2)
        layout.addLayout(right, 3)
        self.setCentralWidget(root)
        self._refresh()
        self.timer.start(1000)

    # Layout
    def _build_controls(self):
        self.summary = QLabel()
        self.pause = QPushButton("Pause")
        self.pause.clicked.connect(self._toggle_pause)
        self.speed = QComboBox()
        self.speed.addItems(["1x", "2x", "5x", "10x"])
        self.speed.currentTextChanged.connect(self._set_speed)
        row = QHBoxLayout()
        row.addWidget(self.summary, 1)
        row.addWidget(QLabel("Speed"))
        row.addWidget(self.speed)
        row.addWidget(self.pause)
        return row

    def _build_chart(self):
        self.chart = pg.PlotWidget()
        self.chart.addLegend()
        self.chart.setLabel("left", "Price (£)")
        self.chart.setLabel("bottom", "Trading days shown")
        self.price_line = self.chart.plot(
            pen=pg.mkPen("#4da3ff", width=2), name="Price")
        self.average_line = self.chart.plot(
            pen=pg.mkPen("#ffb000", width=2),
            name=f"{AVERAGE_WINDOW}-day average")
        return self.chart

    def _build_ticket(self):
        self.ticket_symbol = QLabel()
        self.kind = QComboBox()
        self.kind.addItems(list(ORDER_TYPES))
        self.kind.currentTextChanged.connect(self._update_ticket)
        self.quantity = QSpinBox()
        self.quantity.setRange(1, 1_000_000)
        self.trigger = QLineEdit()
        self.trigger.setPlaceholderText("Trigger price, e.g. 12.50")
        submit = QPushButton("Place order")
        submit.clicked.connect(self._place_order)
        row = QHBoxLayout()
        for widget in (self.ticket_symbol, self.kind, self.quantity,
                       self.trigger, submit):
            row.addWidget(widget)
        self._update_ticket(self.kind.currentText())
        return row

    def _build_tabs(self):
        self.holdings_table = make_table(
            ["Symbol", "Shares", "Average cost", "Value", "Unrealised P/L"])

        self.orders_table = make_table(
            ["ID", "Symbol", "Type", "Shares", "Trigger"])
        cancel = QPushButton("Cancel selected order")
        cancel.clicked.connect(self._cancel_order)

        self.search = QLineEdit()
        self.search.setPlaceholderText("Search by symbol")
        self.search.textChanged.connect(self._refresh_history)
        self.sort = QComboBox()
        self.sort.addItems(["Date", "Symbol", "Quantity", "Price", "Total"])
        self.sort.currentTextChanged.connect(self._refresh_history)
        self.descending = QCheckBox("Descending")
        self.descending.setChecked(True)
        self.descending.toggled.connect(self._refresh_history)
        export = QPushButton("Export CSV")
        export.clicked.connect(self._export)
        self.history_table = make_table(
            ["Date (UTC)", "Symbol", "Type", "Shares", "Price", "Total"])
        filters = QHBoxLayout()
        for widget in (self.search, self.sort, self.descending, export):
            filters.addWidget(widget)

        self.leader_table = make_table(["Rank", "User", "Portfolio value"])
        self.risk = QLabel()

        tabs = QTabWidget()
        tabs.addTab(self.holdings_table, "Portfolio")
        tabs.addTab(self._page(self.orders_table, cancel), "Open orders")
        tabs.addTab(self._page(filters, self.history_table), "History")
        tabs.addTab(self.leader_table, "Leaderboard")
        tabs.addTab(self.risk, "Risk")
        return tabs

    @staticmethod
    def _page(*parts):
        page = QWidget()
        layout = QVBoxLayout(page)
        for part in parts:
            if isinstance(part, QWidget):
                layout.addWidget(part)
            else:
                layout.addLayout(part)
        return page

    # Actions
    def _on_tick(self):
        try:
            messages = self.service.tick(self.user_id)
            self._refresh()
        except sqlite3.Error as error:
            self.timer.stop()
            self.pause.setText("Resume")
            QMessageBox.critical(self, "Database error", str(error))
            return
        if messages:
            self.statusBar().showMessage(" | ".join(messages), 8000)

    def _toggle_pause(self):
        if self.timer.isActive():
            self.timer.stop()
            self.pause.setText("Resume")
        else:
            self.timer.start()
            self.pause.setText("Pause")

    def _set_speed(self, text):
        self.timer.setInterval(1000 // int(text.rstrip("x")))

    def _select_stock(self, row, _column):
        self.symbol = self.stock_table.item(row, 1).text()
        self._refresh()

    def _toggle_watch(self):
        self.service.db.toggle_watch(self.user_id, self.symbol)
        self._refresh()

    def _update_ticket(self, kind):
        self.trigger.setEnabled(ORDER_TYPES[kind].needs_trigger)

    def _place_order(self):
        order_class = ORDER_TYPES[self.kind.currentText()]
        try:
            trigger = (parse_pounds(self.trigger.text())
                       if order_class.needs_trigger else None)
            message = self.service.place(order_class(
                self.user_id, self.symbol, self.quantity.value(), trigger))
        except (TradeError, sqlite3.Error) as error:
            QMessageBox.warning(self, "Order not placed", str(error))
            return
        self.statusBar().showMessage(message, 8000)
        self._refresh()

    def _cancel_order(self):
        item = self.orders_table.item(self.orders_table.currentRow(), 0)
        if item is None:
            self.statusBar().showMessage("Select an order first.", 5000)
            return
        cancelled = self.service.db.cancel_order(
            self.user_id, int(item.text()))
        self.statusBar().showMessage(
            "Order cancelled." if cancelled else "Order is no longer open.",
            5000)
        self._refresh()

    def _export(self):
        path, _ = QFileDialog.getSaveFileName(
            self, "Export history", "tradelab_history.csv", "CSV (*.csv)")
        if not path:
            return
        try:
            self.service.export_history(self.user_id, path)
        except OSError as error:
            QMessageBox.warning(self, "Export failed", str(error))
        else:
            self.statusBar().showMessage("History exported.", 5000)

    # Display
    def _refresh(self, *_):
        market = self.service.market
        prices = market.prices()
        portfolio = self.service.portfolio(self.user_id)
        watched = self.service.db.watchlist(self.user_id)

        self.summary.setText(
            f"Cash {format_pounds(portfolio.cash)}   |   "
            f"Total {format_pounds(portfolio.value(prices))}   |   "
            f"Realised {format_pounds(portfolio.realised)}   |   "
            f"Unrealised {format_pounds(portfolio.unrealised(prices))}")
        self.ticket_symbol.setText(
            f"{self.symbol} @ {format_pounds(prices[self.symbol])}")

        fill_table(self.stock_table, [
            ("★" if symbol in watched else "", symbol, stock.name,
             format_pounds(stock.price))
            for symbol, stock in market.stocks.items()
            if symbol in watched or not self.watch_only.isChecked()])
        fill_table(self.holdings_table, [
            (symbol, h.quantity, format_pounds(h.average_cost),
             format_pounds(h.quantity * prices[symbol]),
             format_pounds(h.quantity * prices[symbol] - h.cost))
            for symbol, h in portfolio.holdings.items()])
        fill_table(self.orders_table, [
            (row["id"], row["symbol"], row["kind"], row["quantity"],
             format_pounds(row["trigger_pence"]))
            for row in self.service.db.open_orders(self.user_id)])
        fill_table(self.leader_table, [
            (rank, name, format_pounds(value)) for rank, (name, value)
            in enumerate(self.service.leaderboard(), start=1)])

        self._refresh_chart()
        self._refresh_history()
        self._refresh_risk()

    def _refresh_chart(self):
        values = [p / 100 for p in
                  self.service.market.stocks[self.symbol].history]
        averages = analytics.moving_average(values, AVERAGE_WINDOW)
        self.chart.setTitle(self.symbol)
        self.price_line.setData(list(range(len(values))), values)
        self.average_line.setData(
            [i + AVERAGE_WINDOW - 1 for i in range(len(averages))], averages)

    def _refresh_history(self, *_):
        rows = self.service.history(
            self.user_id, self.search.text(), self.sort.currentText(),
            self.descending.isChecked())
        fill_table(self.history_table, [
            (row["Date"], row["Symbol"], row["Type"], row["Quantity"],
             format_pounds(row["Price"]), format_pounds(row["Total"]))
            for row in rows])

    def _refresh_risk(self):
        values = self.service.db.snapshots(self.user_id)
        vol = analytics.volatility(values)
        sharpe = analytics.sharpe_ratio(values)
        self.risk.setText(
            "Annualised volatility: "
            + ("not enough data" if vol is None else f"{vol:.2%}")
            + f"\n\nMaximum drawdown: {analytics.max_drawdown(values):.2%}"
            + "\n\nSharpe ratio (risk-free rate 0%): "
            + ("not enough data" if sharpe is None else f"{sharpe:.2f}"))

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)