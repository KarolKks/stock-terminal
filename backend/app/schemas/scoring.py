from typing import Literal
from pydantic import BaseModel, Field

VerdictType = Literal["STRONG_BUY", "BUY", "NEUTRAL", "SELL", "STRONG_SELL"]
SignalType = Literal["bullish", "neutral", "bearish", "unavailable"]
PillarKey = Literal[
    "valuation",
    "profitability",
    "financial_health",
    "growth_and_dividend",
]
CompanySizeTier = Literal[
    "Mega Cap",
    "Large Cap",
    "Mid Cap",
    "Small Cap",
    "Micro Cap",
    "Unknown",
]


class MetricScoreItem(BaseModel):
    key: str = Field(..., description="Unique programmatic identifier of the metric")
    label: str = Field(..., description="Human-readable metric name for UI display")
    pillar: PillarKey
    value: float | None = Field(
        default=None,
        description="Raw numeric value or computed multi-year ratio used for scoring",
    )
    display_value: str | None = Field(
        default=None,
        description="Pre-formatted value with unit for direct frontend rendering",
    )
    score: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Normalized metric score from 0 to 100 (None if unavailable)",
    )
    verdict: SignalType
    reason: str = Field(..., description="Rule-based explanation of the assigned score")


class PillarScoreSummary(BaseModel):
    key: PillarKey
    label: str
    weight: float = Field(..., description="Pillar weight in the overall score (0.0 - 1.0)")
    score: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Average score of available metrics within this pillar",
    )
    verdict: SignalType
    available_metrics: int
    total_metrics: int


class FundamentalScoreResponse(BaseModel):
    ticker: str
    name: str | None = None
    sector: str | None = None
    currency: str | None = None
    company_size: CompanySizeTier = "Unknown"
    overall_score: float | None = Field(
        default=None,
        ge=0,
        le=100,
        description="Weighted composite fundamental score (0 - 100)",
    )
    verdict: VerdictType
    data_coverage_pct: float = Field(
        ...,
        ge=0,
        le=100,
        description="Percentage of all 24 metrics that had valid data for evaluation",
    )
    pillars: list[PillarScoreSummary]
    metrics: list[MetricScoreItem]