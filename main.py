"""Start TradeLab."""
import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from tradelab.database import Database
from tradelab.gui import LoginDialog, MainWindow
from tradelab.market import CATALOGUE, Market
from tradelab.service import TradingService


def main():
    app = QApplication(sys.argv)
    database = Database(Path(__file__).with_name("tradelab.db"))
    try:
        database.seed_stocks(CATALOGUE)
        # Pass seed=42 to Market for a repeatable demonstration.
        service = TradingService(database, Market(database.saved_prices()))
        login = LoginDialog(service)
        login.exec()
        if login.user_id is None:
            return 0
        window = MainWindow(service, login.user_id)
        window.show()
        return app.exec()
    finally:
        database.close()


if __name__ == "__main__":
    sys.exit(main())