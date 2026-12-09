import asyncio
from datetime import datetime, timezone
import json
from typing import Any

import httpx
from pydantic import ValidationError

from app.core.config import settings
from app.schemas.ai import (
    AIAnalysisRequest,
    AIAnalysisResponse,
    OllamaStructuredOutput,
    PolishNarrativeFields,
)
from app.schemas.fundamentals import (
    CompanyOverviewResponse,
    DividendHistoryResponse,
    FinancialStatementPeriod,
)
from app.schemas.technical import TechnicalAnalysisResponse
from app.services.fundamentals import fundamental_data_service
from app.services.market_data import MarketDataNotFoundError
from app.services.technical_analysis import technical_analysis_service


class AIServiceUnavailableError(Exception):
    """Raised when the local Ollama server cannot be reached or times out."""


class AIAnalysisError(Exception):
    """Raised when Ollama returns an invalid payload or fails during inference."""


class AIAnalysisService:
    @staticmethod
    def _build_raw_context(
        overview: CompanyOverviewResponse,
        statements: list[FinancialStatementPeriod],
        dividends: DividendHistoryResponse,
        technical: TechnicalAnalysisResponse,
        lookback_years: int | None,
    ) -> tuple[dict[str, Any], list[int]]:
        """Assemble compact raw market data without pre-computed scoring verdicts."""
        selected_statements = (
            statements[:lookback_years] if lookback_years is not None else statements
        )
        analyzed_years = [
            int(stmt.period_end[:4])
            for stmt in selected_statements
            if len(stmt.period_end) >= 4 and stmt.period_end[:4].isdigit()
        ]

        # Cap dividend history to 5 years by default to avoid sending 40+ years of payouts
        dividend_limit = lookback_years if lookback_years is not None else 5
        selected_dividends = dividends.history[:dividend_limit]

        latest_ta_raw: dict[str, Any] = {}
        if technical.latest is not None:
            latest_ta_raw = technical.latest.model_dump(
                exclude={"trend_signal", "rsi_signal", "macd_signal_state", "timestamp"},
                exclude_none=True,
            )

        recent_closes = [
            {
                "date": datetime.fromtimestamp(pt.timestamp, tz=timezone.utc).strftime(
                    "%Y-%m-%d"
                ),
                "close": pt.close,
                "rsi_14": pt.rsi_14,
            }
            for pt in technical.series[-3:]
        ]

        raw_payload: dict[str, Any] = {
            "profile": overview.model_dump(
                exclude={"description", "website", "employees"},
                exclude_none=True,
            ),
            "annual_financials": [
                stmt.model_dump(exclude={"period_type"}, exclude_none=True)
                for stmt in selected_statements
            ],
            "dividends_per_share": [
                {
                    "year": div.year,
                    "dps": div.total_dividend_per_share,
                    "count": div.payouts_count,
                }
                for div in selected_dividends
            ],
            "technical": {
                "interval": technical.interval,
                "period": technical.period,
                "latest": latest_ta_raw,
                "last_3_bars": recent_closes,
            },
        }

        return raw_payload, analyzed_years

    @staticmethod
    def _build_prompts(raw_payload: dict[str, Any]) -> tuple[str, str]:
        """Construct concise prompts that require Polish explanations."""
        system_prompt = (
            "Jesteś analitykiem giełdowym. Odpowiadaj WYŁĄCZNIE po polsku. "
            "Wartości pól fundamental_reasoning, technical_reasoning, key_positives i key_risks "
            "muszą być po polsku; nie używaj w nich angielskich zdań ani punktów. "
            "Pozostaw nazwy własne, tickery i standardowe skróty finansowe bez tłumaczenia. "
            "Oceniaj wyłącznie na podstawie przekazanych danych JSON i nie wymyślaj faktów. "
            "Każde uzasadnienie ma mieć najwyżej 2 krótkie zdania i 500 znaków. "
            "Każda lista ma mieć najwyżej 3 punkty, każdy do 160 znaków. "
            "Wartości pól overall_decision, fundamental_verdict i technical_verdict muszą "
            "pozostać jednym z: BUY, HOLD, SELL."
        )

        user_prompt = (
            "Oceń spółkę na podstawie danych i zwróć werdykt w wymaganym formacie JSON. "
            "Cała treść opisowa musi być po polsku:\n"
            f"{json.dumps(raw_payload, separators=(',', ':'), ensure_ascii=False)}"
        )

        return system_prompt, user_prompt

    @staticmethod
    def _parse_ollama_response(response: httpx.Response) -> OllamaStructuredOutput:
        try:
            response_json = response.json()
            raw_content = response_json["message"]["content"]
            return OllamaStructuredOutput.model_validate_json(raw_content)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                for error in exc.errors()
            )
            raise AIAnalysisError(
                f"Ollama response did not match the required schema: {details}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise AIAnalysisError(
                f"Ollama returned invalid JSON at line {exc.lineno}, column {exc.colno}."
            ) from exc
        except (KeyError, TypeError) as exc:
            raise AIAnalysisError(
                "Ollama response is missing message.content or it is not text."
            ) from exc

    @staticmethod
    def _parse_polish_narrative(response: httpx.Response) -> PolishNarrativeFields:
        try:
            response_json = response.json()
            raw_content = response_json["message"]["content"]
            return PolishNarrativeFields.model_validate_json(raw_content)
        except ValidationError as exc:
            details = "; ".join(
                f"{'.'.join(str(part) for part in error['loc'])}: {error['msg']}"
                for error in exc.errors()
            )
            raise AIAnalysisError(
                f"Ollama returned invalid Polish translation JSON: {details}"
            ) from exc
        except json.JSONDecodeError as exc:
            raise AIAnalysisError(
                f"Ollama returned invalid translation JSON at line {exc.lineno}, "
                f"column {exc.colno}."
            ) from exc
        except (KeyError, TypeError) as exc:
            raise AIAnalysisError(
                "Ollama translation response is missing message.content or it is not text."
            ) from exc

    @staticmethod
    async def _translate_narrative_to_polish(
        client: httpx.AsyncClient,
        ollama_url: str,
        verdict: OllamaStructuredOutput,
    ) -> PolishNarrativeFields:
        narrative = verdict.model_dump(
            include={
                "fundamental_reasoning",
                "technical_reasoning",
                "key_positives",
                "key_risks",
            }
        )
        request_body = {
                "model": settings.OLLAMA_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Jesteś tłumaczem finansowym. Przetłumacz wszystkie wartości "
                            "tekstowe na naturalny język polski. Zachowaj liczby, tickery, "
                            "nazwy własne i standardowe skróty. Nie dodawaj nowych faktów. "
                            "Uzasadnienia ogranicz do 500 znaków, a każdy punkt listy do "
                            "160 znaków. Zwróć wyłącznie JSON zgodny ze schematem."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "Przetłumacz na polski wyłącznie wartości tekstowe poniższych "
                            f"pól:\n{json.dumps(narrative, ensure_ascii=False)}"
                        ),
                    },
                ],
                "stream": False,
                "keep_alive": "15m",
                "format": PolishNarrativeFields.model_json_schema(),
                "options": {
                    "temperature": 0.0,
                    "num_ctx": 4096,
                    "num_predict": 1200,
                },
        }
        response = await client.post(ollama_url, json=request_body)
        response.raise_for_status()

        try:
            return AIAnalysisService._parse_polish_narrative(response)
        except AIAnalysisError:
            retry_request_body = {
                **request_body,
                "messages": [
                    *request_body["messages"],
                    {
                        "role": "user",
                        "content": (
                            "Poprzedni JSON był niekompletny lub niepoprawny. Zwróć pełny "
                            "JSON ponownie, zwięźle tłumacząc wszystkie pola na polski. "
                            "Uzasadnienia ogranicz do 500 znaków, listy do 3 punktów "
                            "po maksymalnie 160 znaków każdy. "
                            "Zachowaj najważniejsze liczby i fakty."
                        ),
                    },
                ],
            }
            response = await client.post(ollama_url, json=retry_request_body)
            response.raise_for_status()
            return AIAnalysisService._parse_polish_narrative(response)

    async def analyze_ticker(self, request: AIAnalysisRequest) -> AIAnalysisResponse:
        """Fetch raw market datasets concurrently and query local Ollama for an investment verdict."""
        clean_ticker = request.ticker.strip().upper()

        overview_res, statements_res, dividends_res, ta_res = await asyncio.gather(
            fundamental_data_service.get_overview(clean_ticker),
            fundamental_data_service.get_financial_statements(
                clean_ticker, period_type="annual"
            ),
            fundamental_data_service.get_dividend_history(clean_ticker),
            technical_analysis_service.get_technical_analysis(
                clean_ticker,
                interval=request.ta_interval,
                period=request.ta_period,
            ),
            return_exceptions=True,
        )

        if isinstance(overview_res, BaseException):
            raise overview_res
        if isinstance(ta_res, BaseException):
            raise ta_res

        if isinstance(statements_res, MarketDataNotFoundError):
            statements_list: list[FinancialStatementPeriod] = []
        elif isinstance(statements_res, BaseException):
            raise statements_res
        else:
            statements_list = statements_res.statements

        if isinstance(dividends_res, MarketDataNotFoundError):
            dividend_data = DividendHistoryResponse(
                ticker=clean_ticker,
                currency=overview_res.currency,
                history=[],
            )
        elif isinstance(dividends_res, BaseException):
            raise dividends_res
        else:
            dividend_data = dividends_res

        raw_payload, analyzed_years = self._build_raw_context(
            overview=overview_res,
            statements=statements_list,
            dividends=dividend_data,
            technical=ta_res,
            lookback_years=request.lookback_years,
        )

        system_prompt, user_prompt = self._build_prompts(raw_payload=raw_payload)

        ollama_url = f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/chat"
        ollama_request_body = {
            "model": settings.OLLAMA_MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "stream": False,
            "keep_alive": "15m",
            "format": OllamaStructuredOutput.model_json_schema(),
            "options": {
                "temperature": 0.2,
                "num_ctx": 4096,
                "num_predict": 1200,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=settings.OLLAMA_TIMEOUT) as client:
                response = await client.post(ollama_url, json=ollama_request_body)
                response.raise_for_status()
                try:
                    parsed_verdict = self._parse_ollama_response(response)
                except AIAnalysisError as first_error:
                    retry_request_body = {
                        **ollama_request_body,
                        "messages": [
                            *ollama_request_body["messages"],
                            {
                                "role": "user",
                                "content": (
                                    "Poprzednia próba nie spełniła wymaganego schematu "
                                    f"JSON ({first_error}). Wygeneruj odpowiedź ponownie, "
                                    "zwróć wyłącznie kompletny JSON bez markdown. Tekst "
                                    "opisowy napisz po polsku, uzasadnienia ogranicz do 500 "
                                    "znaków, a punkty list do 160 znaków. Werdykty pozostaw "
                                    "dokładnie jako BUY, HOLD lub SELL."
                                ),
                            },
                        ],
                    }
                    response = await client.post(ollama_url, json=retry_request_body)
                    response.raise_for_status()
                    parsed_verdict = self._parse_ollama_response(response)

                polish_fields = await self._translate_narrative_to_polish(
                    client=client,
                    ollama_url=ollama_url,
                    verdict=parsed_verdict,
                )
                parsed_verdict = parsed_verdict.model_copy(
                    update=polish_fields.model_dump()
                )
        except httpx.TimeoutException as exc:
            raise AIServiceUnavailableError(
                f"Ollama request timed out after {settings.OLLAMA_TIMEOUT}s."
            ) from exc
        except httpx.ConnectError as exc:
            raise AIServiceUnavailableError(
                f"Cannot connect to Ollama server at {settings.OLLAMA_BASE_URL}."
            ) from exc
        except httpx.HTTPStatusError as exc:
            detail = exc.response.text[:300] if exc.response is not None else str(exc)
            raise AIAnalysisError(
                f"Ollama returned HTTP {exc.response.status_code}: {detail}"
            ) from exc

        return AIAnalysisResponse(
            ticker=clean_ticker,
            model_used=settings.OLLAMA_MODEL,
            analyzed_years=analyzed_years,
            ta_interval=request.ta_interval,
            ta_period=request.ta_period,
            **parsed_verdict.model_dump(),
        )


ai_analysis_service = AIAnalysisService()