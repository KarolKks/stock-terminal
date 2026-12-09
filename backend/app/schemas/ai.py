from typing import Annotated, Literal
from pydantic import BaseModel, Field, field_validator

from app.schemas.market import ValidInterval, ValidPeriod

AIDecisionType = Literal["BUY", "HOLD", "SELL"]
AnalysisLanguage = Literal["pl"]
ShortNarrativeText = Annotated[str, Field(max_length=160)]


class AIAnalysisRequest(BaseModel):
    ticker: str = Field(
        ...,
        min_length=1,
        max_length=20,
        examples=["AAPL"],
        description="Stock ticker symbol (e.g. AAPL, PKO.WA)",
    )
    lookback_years: int | None = Field(
        default=None,
        ge=1,
        le=20,
        examples=[None],
        description="Number of most recent fiscal years to analyze (None or 0 = all available years)",
    )
    ta_interval: ValidInterval = Field(
        default="1d",
        description="Candlestick interval used for technical indicators",
    )
    ta_period: ValidPeriod = Field(
        default="6mo",
        description="Historical lookback period used for technical indicators",
    )
    language: AnalysisLanguage = Field(
        default="pl",
        description="Język generowanego uzasadnienia: polski",
    )

    @field_validator("lookback_years", mode="before")
    @classmethod
    def normalize_zero_to_none(cls, value: object) -> object:
        if value == 0:
            return None
        return value


class OllamaStructuredOutput(BaseModel):
    """Compact JSON schema enforced on Ollama's structured output."""

    overall_decision: AIDecisionType
    confidence_score: int = Field(..., ge=1, le=10)
    fundamental_verdict: AIDecisionType
    fundamental_reasoning: str = Field(
        ...,
        max_length=500,
        description="Maksymalnie 2 krótkie zdania po polsku, do 500 znaków",
    )
    technical_verdict: AIDecisionType
    technical_reasoning: str = Field(
        ...,
        max_length=500,
        description="Maksymalnie 2 krótkie zdania po polsku, do 500 znaków",
    )
    key_positives: list[ShortNarrativeText] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Maksymalnie 3 krótkie punkty po polsku, każdy do 160 znaków",
    )
    key_risks: list[ShortNarrativeText] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Maksymalnie 3 krótkie punkty po polsku, każdy do 160 znaków",
    )


class PolishNarrativeFields(BaseModel):
    fundamental_reasoning: str = Field(
        ...,
        max_length=500,
        description="Zwięzłe uzasadnienie fundamentalne napisane po polsku",
    )
    technical_reasoning: str = Field(
        ...,
        max_length=500,
        description="Zwięzłe uzasadnienie techniczne napisane po polsku",
    )
    key_positives: list[ShortNarrativeText] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Lista najważniejszych pozytywów napisana po polsku",
    )
    key_risks: list[ShortNarrativeText] = Field(
        ...,
        min_length=1,
        max_length=3,
        description="Lista najważniejszych ryzyk napisana po polsku",
    )


class AIAnalysisResponse(OllamaStructuredOutput):
    """Full API response enriched with deterministic request metadata."""

    ticker: str
    model_used: str
    analyzed_years: list[int]
    ta_interval: ValidInterval
    ta_period: ValidPeriod