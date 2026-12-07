from typing import Literal
from pydantic import BaseModel, Field

from app.schemas.market import ValidInterval, ValidPeriod

ValidIndicator = Literal[
    "sma",
    "ema",
    "bbands",
    "rsi",
    "macd",
    "stoch",
    "atr",
    "obv",
]

ALL_INDICATORS: list[ValidIndicator] = [
    "sma",
    "ema",
    "bbands",
    "rsi",
    "macd",
    "stoch",
    "atr",
    "obv",
]


class TechnicalPoint(BaseModel):
    timestamp: int = Field(..., description="Unix timestamp in seconds (UTC)")
    close: float

    # Trend overlays
    sma_20: float | None = None
    sma_50: float | None = None
    sma_200: float | None = None
    ema_12: float | None = None
    ema_26: float | None = None

    # Volatility bands overlay
    bb_upper: float | None = None
    bb_middle: float | None = None
    bb_lower: float | None = None

    # Oscillators and momentum
    rsi_14: float | None = None
    macd_line: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    stoch_k: float | None = None
    stoch_d: float | None = None

    # Volatility and volume
    atr_14: float | None = None
    obv: float | None = None


class TechnicalSnapshot(TechnicalPoint):
    """Latest indicator values paired with rule-based signal interpretations."""

    trend_signal: Literal["bullish", "bearish", "neutral"] | None = None
    rsi_signal: Literal["overbought", "oversold", "neutral"] | None = None
    macd_signal_state: Literal["bullish", "bearish", "neutral"] | None = None


class TechnicalAnalysisResponse(BaseModel):
    ticker: str
    interval: ValidInterval
    period: ValidPeriod
    indicators: list[ValidIndicator]
    count: int
    latest: TechnicalSnapshot | None = None
    series: list[TechnicalPoint]