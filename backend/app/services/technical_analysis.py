from datetime import datetime, timezone
import math
import numpy as np
import pandas as pd

from app.schemas.market import ValidInterval, ValidPeriod
from app.schemas.technical import (
    ALL_INDICATORS,
    TechnicalAnalysisResponse,
    TechnicalPoint,
    TechnicalSnapshot,
    ValidIndicator,
)
from app.services.market_data import market_data_service


class TechnicalAnalysisService:
    @staticmethod
    def _clean_float(value: object, decimals: int = 4) -> float | None:
        """Safely convert numeric values to rounded floats, filtering out NaN/Inf."""
        if value is None:
            return None
        try:
            num = float(value)
            if math.isnan(num) or math.isinf(num):
                return None
            return round(num, decimals)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _resolve_fetch_period(
        interval: ValidInterval,
        requested_period: ValidPeriod,
    ) -> ValidPeriod:
        """Expand lookback period so long-window indicators (e.g. SMA 200) have warm-up bars."""
        if interval == "1m":
            return "5d"
        if interval in ("5m", "15m", "30m"):
            return "1mo"
        if interval == "1h":
            if requested_period in ("1d", "5d", "1mo", "3mo", "6mo"):
                return "1y"
            return requested_period
        if interval in ("1wk", "1mo"):
            if requested_period in ("1d", "5d", "1mo", "3mo", "6mo", "1y", "2y"):
                return "5y"
            return requested_period

        # Daily interval ("1d")
        if requested_period in ("1d", "5d", "1mo", "3mo", "6mo", "1y"):
            return "2y"
        return requested_period

    @staticmethod
    def _filter_by_requested_period(
        df: pd.DataFrame,
        requested_period: ValidPeriod,
    ) -> pd.DataFrame:
        """Trim warm-up candles back to the user's requested lookback period."""
        if df.empty or requested_period == "max":
            return df

        latest_ts = int(df["timestamp"].iloc[-1])

        if requested_period == "1d":
            # Keep candles from the last single trading session (~16 hours window)
            cutoff_ts = latest_ts - 16 * 3600
        elif requested_period == "ytd":
            latest_dt = datetime.fromtimestamp(latest_ts, tz=timezone.utc)
            jan_first = datetime(latest_dt.year, 1, 1, tzinfo=timezone.utc)
            cutoff_ts = int(jan_first.timestamp())
        else:
            period_days_map: dict[str, int] = {
                "5d": 7,
                "1mo": 31,
                "3mo": 92,
                "6mo": 183,
                "1y": 366,
                "2y": 731,
                "5y": 1827,
            }
            days = period_days_map.get(requested_period, 183)
            cutoff_ts = latest_ts - days * 86400

        trimmed = df[df["timestamp"] >= cutoff_ts]
        return trimmed if not trimmed.empty else df.tail(1)

    @staticmethod
    def _compute_indicators(
        df: pd.DataFrame,
        selected: set[ValidIndicator],
    ) -> pd.DataFrame:
        """Compute selected technical indicators on an OHLCV DataFrame."""
        close = df["close"]
        high = df["high"]
        low = df["low"]
        volume = df["volume"]

        # 1. Simple Moving Averages (SMA 20, 50, 200)
        if "sma" in selected:
            df["sma_20"] = close.rolling(window=20, min_periods=20).mean()
            df["sma_50"] = close.rolling(window=50, min_periods=50).mean()
            df["sma_200"] = close.rolling(window=200, min_periods=200).mean()

        # 2. Exponential Moving Averages (EMA 12, 26)
        if "ema" in selected:
            df["ema_12"] = close.ewm(span=12, adjust=False, min_periods=12).mean()
            df["ema_26"] = close.ewm(span=26, adjust=False, min_periods=26).mean()

        # 3. Bollinger Bands (20, 2) using population std dev (ddof=0)
        if "bbands" in selected:
            bb_mid = close.rolling(window=20, min_periods=20).mean()
            bb_std = close.rolling(window=20, min_periods=20).std(ddof=0)
            df["bb_middle"] = bb_mid
            df["bb_upper"] = bb_mid + 2.0 * bb_std
            df["bb_lower"] = bb_mid - 2.0 * bb_std

        # 4. Relative Strength Index (RSI 14) with Wilder's smoothing
        if "rsi" in selected:
            delta = close.diff()
            gain = delta.clip(lower=0.0)
            loss = -delta.clip(upper=0.0)
            avg_gain = gain.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()
            avg_loss = loss.ewm(alpha=1 / 14, min_periods=14, adjust=False).mean()

            rs = avg_gain / avg_loss.replace(0.0, np.nan)
            rsi = 100.0 - (100.0 / (1.0 + rs))
            # Handle zero-loss edge cases where price only moved upward
            rsi = np.where((avg_loss == 0.0) & (avg_gain > 0.0), 100.0, rsi)
            rsi = np.where((avg_loss == 0.0) & (avg_gain == 0.0), 50.0, rsi)
            df["rsi_14"] = rsi

        # 5. MACD (12, 26, 9)
        if "macd" in selected:
            ema_fast = close.ewm(span=12, adjust=False, min_periods=12).mean()
            ema_slow = close.ewm(span=26, adjust=False, min_periods=26).mean()
            macd_line = ema_fast - ema_slow
            macd_signal = macd_line.ewm(span=9, adjust=False, min_periods=9).mean()
            df["macd_line"] = macd_line
            df["macd_signal"] = macd_signal
            df["macd_histogram"] = macd_line - macd_signal

        # 6. Slow Stochastic Oscillator (14, 3, 3)
        if "stoch" in selected:
            lowest_low = low.rolling(window=14, min_periods=14).min()
            highest_high = high.rolling(window=14, min_periods=14).max()
            price_range = (highest_high - lowest_low).replace(0.0, np.nan)
            fast_k = 100.0 * (close - lowest_low) / price_range
            slow_k = fast_k.rolling(window=3, min_periods=3).mean()
            slow_d = slow_k.rolling(window=3, min_periods=3).mean()
            df["stoch_k"] = slow_k
            df["stoch_d"] = slow_d

        # 7. Average True Range (ATR 14) with Wilder's smoothing
        if "atr" in selected:
            prev_close = close.shift(1)
            tr_components = pd.concat(
                [
                    high - low,
                    (high - prev_close).abs(),
                    (low - prev_close).abs(),
                ],
                axis=1,
            )
            true_range = tr_components.max(axis=1)
            df["atr_14"] = true_range.ewm(
                alpha=1 / 14, min_periods=14, adjust=False
            ).mean()

        # 8. On-Balance Volume (OBV)
        if "obv" in selected:
            direction = np.sign(close.diff()).fillna(0.0)
            df["obv"] = (direction * volume).cumsum()

        return df

    @staticmethod
    def _build_latest_snapshot(latest_point: TechnicalPoint) -> TechnicalSnapshot:
        """Derive rule-based signal states from the most recent indicator values."""
        trend_signal: str | None = None
        if latest_point.sma_50 is not None and latest_point.sma_200 is not None:
            if latest_point.close > latest_point.sma_50 > latest_point.sma_200:
                trend_signal = "bullish"
            elif latest_point.close < latest_point.sma_50 < latest_point.sma_200:
                trend_signal = "bearish"
            else:
                trend_signal = "neutral"
        elif latest_point.sma_20 is not None:
            if latest_point.close > latest_point.sma_20 * 1.005:
                trend_signal = "bullish"
            elif latest_point.close < latest_point.sma_20 * 0.995:
                trend_signal = "bearish"
            else:
                trend_signal = "neutral"

        rsi_signal: str | None = None
        if latest_point.rsi_14 is not None:
            if latest_point.rsi_14 >= 70.0:
                rsi_signal = "overbought"
            elif latest_point.rsi_14 <= 30.0:
                rsi_signal = "oversold"
            else:
                rsi_signal = "neutral"

        macd_signal_state: str | None = None
        if (
            latest_point.macd_line is not None
            and latest_point.macd_signal is not None
        ):
            if latest_point.macd_line > latest_point.macd_signal:
                macd_signal_state = "bullish"
            elif latest_point.macd_line < latest_point.macd_signal:
                macd_signal_state = "bearish"
            else:
                macd_signal_state = "neutral"

        return TechnicalSnapshot(
            **latest_point.model_dump(),
            trend_signal=trend_signal,  # type: ignore[arg-type]
            rsi_signal=rsi_signal,  # type: ignore[arg-type]
            macd_signal_state=macd_signal_state,  # type: ignore[arg-type]
        )

    async def get_technical_analysis(
        self,
        ticker: str,
        interval: ValidInterval = "1d",
        period: ValidPeriod = "6mo",
        indicators: list[ValidIndicator] | None = None,
    ) -> TechnicalAnalysisResponse:
        """Fetch historical candles, compute requested indicators, and return series + snapshot."""
        clean_ticker = ticker.strip().upper()
        active_indicators: list[ValidIndicator] = (
            list(dict.fromkeys(indicators)) if indicators else list(ALL_INDICATORS)
        )
        selected_set = set(active_indicators)

        fetch_period = self._resolve_fetch_period(interval, period)
        candle_series = await market_data_service.get_candles(
            ticker=clean_ticker,
            interval=interval,
            period=fetch_period,
        )

        df = pd.DataFrame([c.model_dump() for c in candle_series.candles])
        df = self._compute_indicators(df, selected_set)
        df = self._filter_by_requested_period(df, period)

        series: list[TechnicalPoint] = []
        for _, row in df.iterrows():
            series.append(
                TechnicalPoint(
                    timestamp=int(row["timestamp"]),
                    close=round(float(row["close"]), 4),
                    sma_20=self._clean_float(row.get("sma_20")),
                    sma_50=self._clean_float(row.get("sma_50")),
                    sma_200=self._clean_float(row.get("sma_200")),
                    ema_12=self._clean_float(row.get("ema_12")),
                    ema_26=self._clean_float(row.get("ema_26")),
                    bb_upper=self._clean_float(row.get("bb_upper")),
                    bb_middle=self._clean_float(row.get("bb_middle")),
                    bb_lower=self._clean_float(row.get("bb_lower")),
                    rsi_14=self._clean_float(row.get("rsi_14"), decimals=2),
                    macd_line=self._clean_float(row.get("macd_line")),
                    macd_signal=self._clean_float(row.get("macd_signal")),
                    macd_histogram=self._clean_float(row.get("macd_histogram")),
                    stoch_k=self._clean_float(row.get("stoch_k"), decimals=2),
                    stoch_d=self._clean_float(row.get("stoch_d"), decimals=2),
                    atr_14=self._clean_float(row.get("atr_14")),
                    obv=self._clean_float(row.get("obv"), decimals=0),
                )
            )

        latest_snapshot = self._build_latest_snapshot(series[-1]) if series else None

        return TechnicalAnalysisResponse(
            ticker=clean_ticker,
            interval=interval,
            period=period,
            indicators=active_indicators,
            count=len(series),
            latest=latest_snapshot,
            series=series,
        )


technical_analysis_service = TechnicalAnalysisService()