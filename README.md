# Stock Data Intelligence Dashboard

A mini financial data platform for NSE (India) stocks built with FastAPI, SQLite, yfinance, and Chart.js.

## Features

- **10 NSE stocks**: RELIANCE, TCS, INFY, HDFCBANK, WIPRO, ICICIBANK, KOTAKBANK, HINDUNILVR, BAJFINANCE, SBIN
- **Computed metrics**: Daily Return, 7-Day Moving Average, 52-Week High/Low, Volatility Score
- **REST API** with full Swagger docs at `/docs`
- **Interactive dashboard**: closing price chart, date filters (30/90/180 days), gainers/losers
- **Stock comparison**: normalized-to-100 performance chart for any two stocks
- **Correlation matrix**: pairwise Pearson correlation across all tracked stocks
- **AI Forecast**: Linear Regression price prediction with confidence bands
- **Dockerized**: ready to build and deploy as a container

## Tech Stack

- **Backend**: Python 3.13, FastAPI, SQLite
- **Data**: yfinance, Pandas, NumPy, scikit-learn
- **Frontend**: Vanilla HTML/CSS/JS, Chart.js (CDN)
- **Containerization**: Docker

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Run the server

```bash
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

On first startup, the app automatically fetches 1 year of data for all 10 symbols from yfinance (~30-60 seconds).

### 3. Open in browser

- **Dashboard**: http://localhost:8000
- **Swagger API docs**: http://localhost:8000/docs

### Docker (Alternative)

```bash
docker build -t stock-dashboard .
docker run -p 8000:8000 stock-dashboard
```

## API Reference

| Endpoint | Method | Description |
|---|---|---|
| `/companies` | GET | List all companies with current price & metrics |
| `/data/{symbol}` | GET | OHLCV + daily return + 7-day MA (query: `?days=90`) |
| `/summary/{symbol}` | GET | KPI summary: 52w high/low, volatility, avg volume |
| `/compare` | GET | Normalized comparison of two stocks (`?symbol1=TCS&symbol2=INFY&days=90`) |
| `/correlation` | GET | Pairwise Pearson correlation matrix (`?days=90`) |
| `/predict/{symbol}` | GET | AI price forecast with confidence bands (`?forecast_days=30`) |
| `/refresh` | POST | Re-fetch all data from yfinance |

Symbol format: `RELIANCE` or `RELIANCE.NS` — both accepted.

## Metrics Explained

| Metric | Formula |
|---|---|
| Daily Return | `(close - open) / open * 100` |
| 7-Day MA | Rolling 7-day mean of close price |
| 52-Week High/Low | Max high / Min low over last 1 year |
| Volatility Score | Annualized std dev of daily returns, normalized 0-100 (ceiling at 80% annualized vol) |
| Correlation | Pearson correlation of daily closing prices between stock pairs |

## AI Prediction Model

The `/predict/{symbol}` endpoint uses **Linear Regression** trained on the last 120 trading days.

**Features**: day index, 7-day MA, 14-day MA, 21-day MA

**Output**: forecasted closing prices for the next N trading days with a +/-1 standard deviation confidence band.

The prediction is displayed on the dashboard chart as a purple dashed line when "AI Forecast" is toggled on.

## Project Structure

```
├── main.py             # FastAPI app, all routes
├── database.py         # SQLite schema, connection factory
├── models.py           # Pydantic response models
├── data_fetcher.py     # yfinance fetch logic, metric computation
├── predictor.py        # Linear Regression price prediction
├── requirements.txt
├── Dockerfile
├── .dockerignore
├── README.md
└── frontend/
    ├── index.html      # Single-page dashboard shell
    ├── styles.css      # Dark theme CSS
    └── app.js          # Chart.js charts, API integration
```

## Design Decisions

- **SQLite** chosen for zero-config setup — ideal for a self-contained demo. The schema uses `INSERT OR REPLACE` for idempotent data refreshes.
- **Volatility Score** is an annualized standard deviation of daily returns, capped and scaled to 0-100 for intuitive visualization.
- **Prediction model** iteratively updates moving averages during forecast to produce a smooth forward curve rather than a flat extrapolation.
- **Frontend** is vanilla JS with no build step — served directly by FastAPI for single-binary simplicity.
