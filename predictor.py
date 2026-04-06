"""
Price prediction using two complementary approaches:
1. Ridge Regression on technical indicators — for accuracy evaluation (R², MAPE)
2. Trend extrapolation with volatility-scaled bands — for the actual forecast curve

The Ridge model validates that the features capture price dynamics well,
while the trend model produces visually meaningful directional forecasts
instead of the flat lines that recursive MA-based prediction creates.
"""
import numpy as np
import pandas as pd
from datetime import date, timedelta
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import r2_score, mean_absolute_error, mean_absolute_percentage_error
from database import get_db

FEATURE_COLS = [
    "idx", "ma7", "ma14", "ma21",
    "rsi", "bb_width", "momentum_5", "momentum_10", "hl_range",
]


def _next_trading_days(from_date: date, n: int) -> list[str]:
    days = []
    d = from_date
    while len(days) < n:
        d += timedelta(days=1)
        if d.weekday() < 5:
            days.append(d.isoformat())
    return days


def _build_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["idx"] = np.arange(len(df))
    df["ma7"] = df["close"].rolling(7, min_periods=1).mean()
    df["ma14"] = df["close"].rolling(14, min_periods=1).mean()
    df["ma21"] = df["close"].rolling(21, min_periods=1).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=1).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=1).mean()
    rs = gain / loss.replace(0, 1e-10)
    df["rsi"] = 100 - (100 / (1 + rs))

    std20 = df["close"].rolling(20, min_periods=1).std()
    ma20 = df["close"].rolling(20, min_periods=1).mean()
    df["bb_width"] = (std20 * 2) / ma20.replace(0, 1e-10)

    df["momentum_5"] = df["close"].pct_change(5)
    df["momentum_10"] = df["close"].pct_change(10)

    if "high" in df.columns and "low" in df.columns:
        df["hl_range"] = (df["high"] - df["low"]) / df["close"].replace(0, 1e-10)
    else:
        df["hl_range"] = 0.0

    df = df.fillna(0)
    return df


def _evaluate_model(df: pd.DataFrame) -> dict:
    """Train/test split evaluation using Ridge Regression."""
    split = int(len(df) * 0.8)
    train = df.iloc[:split]
    test = df.iloc[split:]

    scaler = StandardScaler()
    X_tr = scaler.fit_transform(train[FEATURE_COLS].values)
    X_te = scaler.transform(test[FEATURE_COLS].values)

    model = Ridge(alpha=1.0)
    model.fit(X_tr, train["close"].values)
    pred = model.predict(X_te)
    y_test = test["close"].values

    return {
        "r2_score": round(r2_score(y_test, pred), 4),
        "mae": round(mean_absolute_error(y_test, pred), 2),
        "mape_pct": round(mean_absolute_percentage_error(y_test, pred) * 100, 2),
        "test_samples": len(test),
    }


def predict_prices(symbol: str, forecast_days: int = 30) -> dict:
    conn = get_db()
    rows = conn.execute(
        "SELECT date, close, high, low FROM stock_data WHERE symbol=? ORDER BY date ASC",
        (symbol,),
    ).fetchall()
    conn.close()

    if len(rows) < 30:
        return {"error": "Not enough data to predict"}

    df = pd.DataFrame(rows, columns=["date", "close", "high", "low"])
    for col in ["close", "high", "low"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = _build_features(df)

    # ── Accuracy evaluation (Ridge on full history) ───────────────────────
    accuracy = _evaluate_model(df)

    # ── Trend-based forecast ──────────────────────────────────────────────
    closes = df["close"].values
    last_close = float(closes[-1])

    # Compute short-term (7d) and medium-term (30d) trend slopes
    last30 = closes[-30:]
    last7 = closes[-7:]
    slope_30d = np.polyfit(np.arange(len(last30)), last30, 1)[0]
    slope_7d = np.polyfit(np.arange(len(last7)), last7, 1)[0]

    # Blend: weight recent momentum more
    blended_slope = 0.6 * slope_7d + 0.4 * slope_30d

    # Daily volatility for confidence bands
    daily_returns = pd.Series(closes).pct_change().dropna()
    daily_vol = float(daily_returns.tail(30).std())

    # Generate forecast with exponential trend decay (mean reversion)
    future_closes = []
    for i in range(1, forecast_days + 1):
        decay = 0.97 ** i  # trend gradually fades
        trend = blended_slope * i * decay
        predicted = last_close + trend
        future_closes.append(predicted)

    # Confidence band widens with sqrt(time) — proper uncertainty scaling
    bands = []
    for i in range(forecast_days):
        half_width = last_close * daily_vol * np.sqrt(i + 1) * 1.96
        bands.append(half_width)

    last_date = date.fromisoformat(df["date"].iloc[-1])
    future_dates = _next_trading_days(last_date, forecast_days)

    # ── Fitted line on last 30 historical days (Ridge for visual) ─────────
    train = df.tail(120).reset_index(drop=True)
    train["idx"] = np.arange(len(train))
    train = _recompute_features(train)

    scaler = StandardScaler()
    X = scaler.fit_transform(train[FEATURE_COLS].values)
    model = Ridge(alpha=1.0)
    model.fit(X, train["close"].values)

    last30_df = train.tail(30)
    fitted_y = model.predict(scaler.transform(last30_df[FEATURE_COLS].values)).tolist()

    return {
        "symbol": symbol,
        "forecast_days": forecast_days,
        "model": "Trend Extrapolation + Ridge Regression",
        "trend": {
            "slope_7d": round(slope_7d, 4),
            "slope_30d": round(slope_30d, 4),
            "blended_slope": round(blended_slope, 4),
            "daily_volatility": round(daily_vol, 6),
        },
        "accuracy": accuracy,
        "fit": [
            {"date": row["date"], "fitted": round(fitted_y[j], 4)}
            for j, (_, row) in enumerate(last30_df.iterrows())
        ],
        "forecast": [
            {
                "date": future_dates[i],
                "predicted": round(future_closes[i], 4),
                "lower": round(future_closes[i] - bands[i], 4),
                "upper": round(future_closes[i] + bands[i], 4),
            }
            for i in range(forecast_days)
        ],
    }


def _recompute_features(df: pd.DataFrame) -> pd.DataFrame:
    """Recompute rolling features on an already-sliced DataFrame."""
    df["ma7"] = df["close"].rolling(7, min_periods=1).mean()
    df["ma14"] = df["close"].rolling(14, min_periods=1).mean()
    df["ma21"] = df["close"].rolling(21, min_periods=1).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14, min_periods=1).mean()
    loss = (-delta.clip(upper=0)).rolling(14, min_periods=1).mean()
    rs = gain / loss.replace(0, 1e-10)
    df["rsi"] = 100 - (100 / (1 + rs))

    std20 = df["close"].rolling(20, min_periods=1).std()
    ma20 = df["close"].rolling(20, min_periods=1).mean()
    df["bb_width"] = (std20 * 2) / ma20.replace(0, 1e-10)

    df["momentum_5"] = df["close"].pct_change(5)
    df["momentum_10"] = df["close"].pct_change(10)

    if "high" in df.columns and "low" in df.columns:
        df["hl_range"] = (df["high"] - df["low"]) / df["close"].replace(0, 1e-10)
    else:
        df["hl_range"] = 0.0

    df = df.fillna(0)
    return df
