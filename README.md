# TradeLab

A desktop stock trading simulator that uses £10,000 of virtual money.
This is an AI-generated study example for A Level Computer Science.

## Features
- Accounts with securely hashed passwords
- 12 fictional stocks with live price charts
- Market, limit and stop-loss orders
- Portfolio, trade history, watchlist and leaderboard
- Risk statistics and CSV export

## How to run it on a Mac
1. Open Terminal in the TradeLab folder.
2. Run `python3 -m venv .venv`
3. Run `.venv/bin/python -m pip install --only-binary=PyQt6 -r requirements.txt`
4. Run `.venv/bin/python main.py`

## How to run the tests
Run `.venv/bin/python -m pytest`

## Built with
Python, PyQt6, pyqtgraph, SQLite and argon2-cffi
