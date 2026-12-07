from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.market import ValidInterval, ValidPeriod
from app.schemas.technical import TechnicalAnalysisResponse, ValidIndicator
from app.services.market_data import (
    MarketDataNotFoundError,
    MarketDataProviderError,
)
from app.services.technical_analysis import technical_analysis_service

router = APIRouter(prefix="/market/technical", tags=["Technical Analysis"])


@router.get(
    "/{ticker}",
    response_model=TechnicalAnalysisResponse,
)
async def get_technical_indicators(
    ticker: str,
    interval: ValidInterval = Query(
        default="1d",
        description="Candlestick timeframe interval (e.g. 15m, 1h, 1d)",
    ),
    period: ValidPeriod = Query(
        default="6mo",
        description="Historical lookback period (e.g. 1mo, 6mo, 1y)",
    ),
    indicators: list[ValidIndicator] | None = Query(
        default=None,
        description="Optional list of indicators to compute (defaults to all 8 indicators)",
    ),
    current_user: User = Depends(get_current_user),
):
    """Compute technical analysis indicators and latest signal summary for a ticker."""
    try:
        return await technical_analysis_service.get_technical_analysis(
            ticker=ticker,
            interval=interval,
            period=period,
            indicators=indicators,
        )
    except MarketDataNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except MarketDataProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc