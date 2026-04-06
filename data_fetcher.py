import math
import yfinance as yf
import pandas as pd
from datetime import datetime
from database import get_db

NSE_SYMBOLS = [
    "RELIANCE.NS",
    "TCS.NS",
    "INFY.NS",
    "HDFCBANK.NS",
    "WIPRO.NS",
    "ICICIBANK.NS",
    "KOTAKBANK.NS",
    "HINDUNILVR.NS",
    "BAJFINANCE.NS",
    "SBIN.NS",
]


def safe_float(val) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
        return None if (math.isnan(f) or math.isinf(f)) else round(f, 4)
    except (TypeError, ValueError):
        return None


def fetch_all_stocks() -> dict:
    updated = 0
    errors = []

    conn = get_db()
    cur = conn.cursor()

    for symbol in NSE_SYMBOLS:
        try:
            ticker = yf.Ticker(symbol)
            hist = ticker.history(period="1y")

            if hist.empty:
                errors.append(f"{symbol}: no data returned")
                continue

            # Remove timezone info
            hist.index = hist.index.tz_localize(None)

            # Compute metrics — Daily Return = (Close - Open) / Open
            hist["daily_return"] = ((hist["Close"] - hist["Open"]) / hist["Open"]) * 100
            hist["ma_7"] = hist["Close"].rolling(window=7).mean()

            # 52-week stats
            week52_high = safe_float(hist["High"].max())
            week52_low = safe_float(hist["Low"].min())

            # Volatility score (annualized std dev of daily returns, normalized 0-100)
            vol_annualized = hist["daily_return"].dropna().std() * (252 ** 0.5)
            vol_score = safe_float(min(100.0, max(0.0, (vol_annualized / 80.0) * 100)))

            # Latest daily return for companies table
            latest_return = safe_float(hist["daily_return"].iloc[-1]) if len(hist) > 1 else None

            # Company metadata
            info = {}
            try:
                info = ticker.info or {}
            except Exception:
                pass

            name = info.get("shortName") or info.get("longName") or symbol.replace(".NS", "")
            sector = info.get("sector")
            industry = info.get("industry")
            market_cap = safe_float(info.get("marketCap"))
            current_price = safe_float(hist["Close"].iloc[-1])
            display_symbol = symbol.replace(".NS", "")

            cur.execute("""
                INSERT OR REPLACE INTO companies
                (symbol, display_symbol, name, sector, industry, market_cap,
                 current_price, week52_high, week52_low, volatility_score, daily_return, last_updated)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                symbol, display_symbol, name, sector, industry, market_cap,
                current_price, week52_high, week52_low, vol_score, latest_return,
                datetime.utcnow().isoformat()
            ))

            # Upsert daily rows
            for date, row in hist.iterrows():
                date_str = date.strftime("%Y-%m-%d")
                cur.execute("""
                    INSERT OR REPLACE INTO stock_data
                    (symbol, date, open, high, low, close, volume, daily_return, ma_7)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    symbol,
                    date_str,
                    safe_float(row.get("Open")),
                    safe_float(row.get("High")),
                    safe_float(row.get("Low")),
                    safe_float(row.get("Close")),
                    int(row.get("Volume")) if pd.notna(row.get("Volume")) else None,
                    safe_float(row.get("daily_return")),
                    safe_float(row.get("ma_7")),
                ))

            conn.commit()
            updated += 1

        except Exception as e:
            errors.append(f"{symbol}: {str(e)}")

    conn.close()
    return {"updated": updated, "errors": errors}
