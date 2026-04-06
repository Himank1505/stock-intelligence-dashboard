import time
import threading
from contextlib import asynccontextmanager
from datetime import date, timedelta

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from database import init_db, get_db
from data_fetcher import fetch_all_stocks
from predictor import predict_prices
from models import (
    CompanyOut, StockDataOut, StockDataPoint,
    SummaryOut, CompareOut, NormalizedPoint, RefreshOut,
    CorrelationOut, CorrelationPair,
)


# ── In-memory TTL cache ──────────────────────────────────────────────────────
class TTLCache:
    """Simple thread-safe cache with per-key time-to-live."""
    def __init__(self, ttl_seconds: int = 300):
        self.ttl = ttl_seconds
        self._store: dict[str, tuple[float, object]] = {}
        self._lock = threading.Lock()

    def get(self, key: str):
        with self._lock:
            entry = self._store.get(key)
            if entry and (time.time() - entry[0]) < self.ttl:
                return entry[1]
            self._store.pop(key, None)
            return None

    def set(self, key: str, value):
        with self._lock:
            self._store[key] = (time.time(), value)

    def clear(self):
        with self._lock:
            self._store.clear()


cache = TTLCache(ttl_seconds=300)  # 5-minute cache


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    fetch_all_stocks()
    yield


app = FastAPI(
    title="Stock Data Intelligence Dashboard",
    description="Mini financial data platform for NSE stocks",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Static frontend files ──────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
def serve_index():
    return FileResponse("frontend/index.html")


@app.get("/frontend/styles.css", include_in_schema=False)
def serve_css():
    return FileResponse("frontend/styles.css", media_type="text/css")


@app.get("/frontend/app.js", include_in_schema=False)
def serve_js():
    return FileResponse("frontend/app.js", media_type="application/javascript")


# ── API routes ─────────────────────────────────────────────────────────────────

@app.get("/companies", response_model=list[CompanyOut], tags=["stocks"])
def get_companies():
    """Returns all tracked companies sorted by market cap."""
    cached = cache.get("companies")
    if cached:
        return cached
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM companies ORDER BY market_cap DESC NULLS LAST"
    ).fetchall()
    conn.close()
    result = [dict(r) for r in rows]
    cache.set("companies", result)
    return result


@app.get("/data/{symbol}", response_model=StockDataOut, tags=["stocks"])
def get_stock_data(symbol: str, days: int = Query(default=90, ge=1, le=365)):
    """Returns OHLCV + metrics for the given symbol over the last N days."""
    symbol = _normalize_symbol(symbol)
    _require_symbol(symbol)

    cache_key = f"data:{symbol}:{days}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    since = (date.today() - timedelta(days=days)).isoformat()
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM stock_data WHERE symbol=? AND date>=? ORDER BY date ASC",
        (symbol, since),
    ).fetchall()
    conn.close()

    data = [
        StockDataPoint(
            date=r["date"],
            open=r["open"],
            high=r["high"],
            low=r["low"],
            close=r["close"],
            volume=r["volume"],
            daily_return=r["daily_return"],
            ma_7=r["ma_7"],
        )
        for r in rows
    ]
    result = StockDataOut(symbol=symbol, days=days, data=data)
    cache.set(cache_key, result)
    return result


@app.get("/summary/{symbol}", response_model=SummaryOut, tags=["stocks"])
def get_summary(symbol: str):
    """Returns KPI summary for a single stock."""
    symbol = _normalize_symbol(symbol)

    cached = cache.get(f"summary:{symbol}")
    if cached:
        return cached

    conn = get_db()

    company = conn.execute(
        "SELECT * FROM companies WHERE symbol=?", (symbol,)
    ).fetchone()
    if not company:
        conn.close()
        raise HTTPException(status_code=404, detail=f"Symbol {symbol} not found")

    latest = conn.execute(
        "SELECT ma_7 FROM stock_data WHERE symbol=? ORDER BY date DESC LIMIT 1",
        (symbol,),
    ).fetchone()

    avg_vol = conn.execute(
        "SELECT AVG(volume) as avg_volume FROM stock_data WHERE symbol=?",
        (symbol,),
    ).fetchone()
    conn.close()

    cp = company["current_price"]
    h52 = company["week52_high"]
    l52 = company["week52_low"]

    result = SummaryOut(
        symbol=symbol,
        name=company["name"],
        current_price=cp,
        daily_return=company["daily_return"],
        week52_high=h52,
        week52_low=l52,
        volatility_score=company["volatility_score"],
        ma_7=latest["ma_7"] if latest else None,
        avg_volume=round(avg_vol["avg_volume"]) if avg_vol and avg_vol["avg_volume"] else None,
        price_vs_52w_high_pct=round((cp - h52) / h52 * 100, 2) if cp and h52 else None,
        price_vs_52w_low_pct=round((cp - l52) / l52 * 100, 2) if cp and l52 else None,
    )
    cache.set(f"summary:{symbol}", result)
    return result


@app.get("/compare", response_model=CompareOut, tags=["stocks"])
def compare_stocks(
    symbol1: str = Query(...),
    symbol2: str = Query(...),
    days: int = Query(default=90, ge=1, le=365),
):
    """Compare two stocks' performance (normalized to base 100)."""
    s1 = _normalize_symbol(symbol1)
    s2 = _normalize_symbol(symbol2)

    if s1 == s2:
        raise HTTPException(status_code=400, detail="symbol1 and symbol2 must be different")

    _require_symbol(s1)
    _require_symbol(s2)

    since = (date.today() - timedelta(days=days)).isoformat()
    conn = get_db()

    series = {}
    for sym in (s1, s2):
        rows = conn.execute(
            "SELECT date, close FROM stock_data WHERE symbol=? AND date>=? ORDER BY date ASC",
            (sym, since),
        ).fetchall()
        if not rows:
            conn.close()
            raise HTTPException(status_code=404, detail=f"No data for {sym}")
        base = rows[0]["close"]
        series[sym] = [
            NormalizedPoint(date=r["date"], value=round(r["close"] / base * 100, 4))
            for r in rows
        ]

    conn.close()
    return CompareOut(days=days, series=series)


@app.get("/correlation", response_model=CorrelationOut, tags=["stocks"])
def get_correlation(days: int = Query(default=90, ge=1, le=365)):
    """
    Returns pairwise Pearson correlation of daily closing prices
    for all tracked companies over the last N days.
    """
    cache_key = f"correlation:{days}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    import pandas as pd

    since = (date.today() - timedelta(days=days)).isoformat()
    conn = get_db()
    symbols = [r["symbol"] for r in conn.execute("SELECT symbol FROM companies").fetchall()]

    # Build a DataFrame with one column per symbol
    frames = {}
    for sym in symbols:
        rows = conn.execute(
            "SELECT date, close FROM stock_data WHERE symbol=? AND date>=? ORDER BY date ASC",
            (sym, since),
        ).fetchall()
        if rows:
            frames[sym.replace(".NS", "")] = {r["date"]: r["close"] for r in rows}
    conn.close()

    df = pd.DataFrame(frames)
    if df.shape[1] < 2:
        raise HTTPException(status_code=400, detail="Need at least 2 symbols with data")

    corr = df.corr()

    pairs = []
    cols = list(corr.columns)
    for i in range(len(cols)):
        for j in range(i + 1, len(cols)):
            pairs.append(CorrelationPair(
                symbol1=cols[i],
                symbol2=cols[j],
                correlation=round(corr.iloc[i, j], 4),
            ))
    pairs.sort(key=lambda p: abs(p.correlation), reverse=True)
    result = CorrelationOut(days=days, pairs=pairs)
    cache.set(cache_key, result)
    return result


@app.get("/predict/{symbol}", tags=["stocks"])
def get_prediction(symbol: str, forecast_days: int = Query(default=30, ge=5, le=90)):
    """
    Returns a forward price forecast using trend extrapolation
    with volatility-scaled confidence bands. Includes Ridge Regression
    accuracy metrics (R², MAE, MAPE) from an 80/20 train/test split.
    """
    symbol = _normalize_symbol(symbol)
    _require_symbol(symbol)

    cache_key = f"predict:{symbol}:{forecast_days}"
    cached = cache.get(cache_key)
    if cached:
        return cached

    result = predict_prices(symbol, forecast_days)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    cache.set(cache_key, result)
    return result


@app.post("/refresh", response_model=RefreshOut, tags=["admin"])
def refresh_data():
    """Re-fetches all stock data from yfinance and clears cache."""
    cache.clear()
    t0 = time.time()
    result = fetch_all_stocks()
    return RefreshOut(
        status="ok",
        symbols_updated=result["updated"],
        duration_seconds=round(time.time() - t0, 2),
        errors=result["errors"],
    )


# ── Helpers ────────────────────────────────────────────────────────────────────

def _normalize_symbol(symbol: str) -> str:
    s = symbol.upper().strip()
    return s if s.endswith(".NS") else s + ".NS"


def _require_symbol(symbol: str):
    conn = get_db()
    row = conn.execute(
        "SELECT 1 FROM companies WHERE symbol=?", (symbol,)
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(status_code=404, detail=f"Symbol {symbol} not found")
