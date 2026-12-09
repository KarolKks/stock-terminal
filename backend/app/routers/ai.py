from fastapi import APIRouter, Depends, HTTPException, status

from app.core.dependencies import get_current_user
from app.models.user import User
from app.schemas.ai import AIAnalysisRequest, AIAnalysisResponse
from app.services.ai_analysis import (
    AIAnalysisError,
    AIServiceUnavailableError,
    ai_analysis_service,
)
from app.services.market_data import (
    MarketDataNotFoundError,
    MarketDataProviderError,
)

router = APIRouter(prefix="/market/ai", tags=["AI Analysis"])


@router.post(
    "/analyze",
    response_model=AIAnalysisResponse,
)
async def analyze_stock_with_ai(
    payload: AIAnalysisRequest,
    current_user: User = Depends(get_current_user),
):
    """Run local Ollama LLM evaluation on raw multi-year fundamentals and technical indicators."""
    try:
        return await ai_analysis_service.analyze_ticker(payload)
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
    except AIServiceUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except AIAnalysisError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc