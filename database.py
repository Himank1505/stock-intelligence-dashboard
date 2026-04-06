import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "stocks.db")


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    cur = conn.cursor()

    cur.executescript("""
        CREATE TABLE IF NOT EXISTS companies (
            id               INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol           TEXT    UNIQUE NOT NULL,
            display_symbol   TEXT    NOT NULL,
            name             TEXT,
            sector           TEXT,
            industry         TEXT,
            market_cap       REAL,
            current_price    REAL,
            week52_high      REAL,
            week52_low       REAL,
            volatility_score REAL,
            daily_return     REAL,
            last_updated     TEXT
        );

        CREATE TABLE IF NOT EXISTS stock_data (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol       TEXT    NOT NULL,
            date         TEXT    NOT NULL,
            open         REAL,
            high         REAL,
            low          REAL,
            close        REAL    NOT NULL,
            volume       INTEGER,
            daily_return REAL,
            ma_7         REAL,
            UNIQUE(symbol, date)
        );
    """)

    conn.commit()
    conn.close()
