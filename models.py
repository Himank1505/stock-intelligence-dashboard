from pydantic import BaseModel
from typing import Optional, List, Dict


class CompanyOut(BaseModel):
    symbol: str
    display_symbol: str
    name: Optional[str]
    sector: Optional[str]
    industry: Optional[str]
    market_cap: Optional[float]
    current_price: Optional[float]
    week52_high: Optional[float]
    week52_low: Optional[float]
    volatility_score: Optional[float]
    daily_return: Optional[float]


class StockDataPoint(BaseModel):
    date: str
    open: Optional[float]
    high: Optional[float]
    low: Optional[float]
    close: float
    volume: Optional[int]
    daily_return: Optional[float]
    ma_7: Optional[float]


class StockDataOut(BaseModel):
    symbol: str
    days: int
    data: List[StockDataPoint]


class SummaryOut(BaseModel):
    symbol: str
    name: Optional[str]
    current_price: Optional[float]
    daily_return: Optional[float]
    week52_high: Optional[float]
    week52_low: Optional[float]
    volatility_score: Optional[float]
    ma_7: Optional[float]
    avg_volume: Optional[float]
    price_vs_52w_high_pct: Optional[float]
    price_vs_52w_low_pct: Optional[float]


class NormalizedPoint(BaseModel):
    date: str
    value: float


class CompareOut(BaseModel):
    days: int
    series: Dict[str, List[NormalizedPoint]]


class RefreshOut(BaseModel):
    status: str
    symbols_updated: int
    duration_seconds: float
    errors: List[str]


class CorrelationPair(BaseModel):
    symbol1: str
    symbol2: str
    correlation: float


class CorrelationOut(BaseModel):
    days: int
    pairs: List[CorrelationPair]
