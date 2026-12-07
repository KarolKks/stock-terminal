import asyncio

from app.schemas.fundamentals import (
    CompanyOverviewResponse,
    DividendHistoryResponse,
    FinancialStatementPeriod,
    FinancialStatementsResponse,
)
from app.schemas.scoring import (
    CompanySizeTier,
    FundamentalScoreResponse,
    MetricScoreItem,
    PillarKey,
    PillarScoreSummary,
    SignalType,
    VerdictType,
)
from app.services.fundamentals import fundamental_data_service
from app.services.market_data import MarketDataNotFoundError

PILLAR_CONFIG: list[tuple[PillarKey, str, float]] = [
    ("valuation", "Valuation", 0.25),
    ("profitability", "Profitability", 0.25),
    ("financial_health", "Financial Health & Cash Flow", 0.25),
    ("growth_and_dividend", "Growth & Dividends", 0.25),
]


class FundamentalScoringService:
    @staticmethod
    def _score_to_signal(score: float | None) -> SignalType:
        """Map a numeric 0-100 score to a categorical signal."""
        if score is None:
            return "unavailable"
        if score >= 65.0:
            return "bullish"
        if score >= 45.0:
            return "neutral"
        return "bearish"

    @staticmethod
    def _score_to_verdict(score: float | None) -> VerdictType:
        """Map the composite 0-100 score to an overall investment verdict."""
        if score is None:
            return "NEUTRAL"
        if score >= 80.0:
            return "STRONG_BUY"
        if score >= 65.0:
            return "BUY"
        if score >= 45.0:
            return "NEUTRAL"
        if score >= 30.0:
            return "SELL"
        return "STRONG_SELL"

    @staticmethod
    def _classify_market_cap(market_cap: int | None) -> CompanySizeTier:
        """Classify company capitalization tier without biasing the buy/sell score."""
        if market_cap is None or market_cap <= 0:
            return "Unknown"
        if market_cap >= 200_000_000_000:
            return "Mega Cap"
        if market_cap >= 10_000_000_000:
            return "Large Cap"
        if market_cap >= 2_000_000_000:
            return "Mid Cap"
        if market_cap >= 300_000_000:
            return "Small Cap"
        return "Micro Cap"

    @staticmethod
    def _unavailable_metric(
        key: str,
        label: str,
        pillar: PillarKey,
        reason: str = "Data not reported for this company",
    ) -> MetricScoreItem:
        """Helper to construct a standardized unavailable metric item."""
        return MetricScoreItem(
            key=key,
            label=label,
            pillar=pillar,
            value=None,
            display_value=None,
            score=None,
            verdict="unavailable",
            reason=reason,
        )

    @staticmethod
    def _compute_yoy_pct(current: float | None, previous: float | None) -> float | None:
        """Calculate year-over-year percentage change when both values are positive."""
        if current is None or previous is None or previous <= 0:
            return None
        return round(((current - previous) / abs(previous)) * 100, 2)

    def _evaluate_valuation(
        self,
        overview: CompanyOverviewResponse,
        statements: list[FinancialStatementPeriod],
    ) -> list[MetricScoreItem]:
        metrics: list[MetricScoreItem] = []

        # 1. Trailing P/E
        pe = overview.pe_ratio
        if pe is None:
            metrics.append(self._unavailable_metric("pe_ratio", "Trailing P/E", "valuation"))
        elif pe <= 0:
            metrics.append(
                MetricScoreItem(
                    key="pe_ratio",
                    label="Trailing P/E",
                    pillar="valuation",
                    value=pe,
                    display_value=f"{pe:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Negative trailing earnings (company is unprofitable)",
                )
            )
        else:
            if pe < 12:
                score, reason = 95, "Deep value multiple (< 12x)"
            elif pe < 18:
                score, reason = 76, "Attractive earnings valuation (12x - 18x)"
            elif pe < 25:
                score, reason = 55, "Fair market valuation multiple (18x - 25x)"
            elif pe < 35:
                score, reason = 35, "Elevated valuation multiple (25x - 35x)"
            else:
                score, reason = 15, "Expensive valuation multiple (> 35x)"
            metrics.append(
                MetricScoreItem(
                    key="pe_ratio",
                    label="Trailing P/E",
                    pillar="valuation",
                    value=pe,
                    display_value=f"{pe:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 2. Forward P/E
        fpe = overview.forward_pe
        if fpe is None:
            metrics.append(self._unavailable_metric("forward_pe", "Forward P/E", "valuation"))
        elif fpe <= 0:
            metrics.append(
                MetricScoreItem(
                    key="forward_pe",
                    label="Forward P/E",
                    pillar="valuation",
                    value=fpe,
                    display_value=f"{fpe:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Projected negative forward earnings",
                )
            )
        else:
            if fpe < 12:
                score = 90
            elif fpe < 17:
                score = 75
            elif fpe < 23:
                score = 55
            elif fpe < 32:
                score = 35
            else:
                score = 15

            if pe is not None and pe > 0 and fpe < pe:
                score = min(100, score + 8)
                reason = f"Forward P/E ({fpe:.1f}x) improves over trailing P/E ({pe:.1f}x)"
            else:
                reason = f"Forward earnings priced at {fpe:.1f}x"

            metrics.append(
                MetricScoreItem(
                    key="forward_pe",
                    label="Forward P/E",
                    pillar="valuation",
                    value=fpe,
                    display_value=f"{fpe:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 3. Price to Book (P/B)
        pb = overview.pb_ratio
        if pb is None:
            metrics.append(self._unavailable_metric("pb_ratio", "Price to Book (P/B)", "valuation"))
        elif pb <= 0:
            metrics.append(
                MetricScoreItem(
                    key="pb_ratio",
                    label="Price to Book (P/B)",
                    pillar="valuation",
                    value=pb,
                    display_value=f"{pb:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Negative book value (liabilities exceed assets)",
                )
            )
        else:
            if pb < 1.0:
                score, reason = 95, "Trading below book value (< 1.0x)"
            elif pb < 2.0:
                score, reason = 76, "Reasonable asset-backed valuation (1.0x - 2.0x)"
            elif pb < 3.5:
                score, reason = 55, "Moderate premium to book value (2.0x - 3.5x)"
            elif pb < 6.0:
                score, reason = 35, "High premium to book value (3.5x - 6.0x)"
            else:
                score, reason = 15, "Very high book value multiple (> 6.0x)"
            metrics.append(
                MetricScoreItem(
                    key="pb_ratio",
                    label="Price to Book (P/B)",
                    pillar="valuation",
                    value=pb,
                    display_value=f"{pb:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 4. Price to Sales (P/S)
        ps = overview.ps_ratio
        if ps is None:
            metrics.append(self._unavailable_metric("ps_ratio", "Price to Sales (P/S)", "valuation"))
        elif ps <= 0:
            metrics.append(
                MetricScoreItem(
                    key="ps_ratio",
                    label="Price to Sales (P/S)",
                    pillar="valuation",
                    value=ps,
                    display_value=f"{ps:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Invalid or zero revenue base",
                )
            )
        else:
            if ps < 1.0:
                score, reason = 90, "Low revenue multiple (< 1.0x)"
            elif ps < 2.5:
                score, reason = 72, "Healthy sales valuation (1.0x - 2.5x)"
            elif ps < 5.0:
                score, reason = 52, "Moderate sales multiple (2.5x - 5.0x)"
            elif ps < 8.0:
                score, reason = 32, "Rich revenue valuation (5.0x - 8.0x)"
            else:
                score, reason = 15, "Aggressive revenue valuation (> 8.0x)"
            metrics.append(
                MetricScoreItem(
                    key="ps_ratio",
                    label="Price to Sales (P/S)",
                    pillar="valuation",
                    value=ps,
                    display_value=f"{ps:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 5. EV / EBITDA
        ev_ebitda = overview.ev_to_ebitda
        if ev_ebitda is None:
            metrics.append(
                self._unavailable_metric(
                    "ev_to_ebitda",
                    "EV / EBITDA",
                    "valuation",
                    "EV/EBITDA not applicable or unavailable",
                )
            )
        elif ev_ebitda <= 0:
            metrics.append(
                MetricScoreItem(
                    key="ev_to_ebitda",
                    label="EV / EBITDA",
                    pillar="valuation",
                    value=ev_ebitda,
                    display_value=f"{ev_ebitda:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Negative EBITDA",
                )
            )
        else:
            if ev_ebitda < 8.0:
                score, reason = 95, "Highly attractive enterprise multiple (< 8x)"
            elif ev_ebitda < 12.0:
                score, reason = 76, "Solid enterprise valuation (8x - 12x)"
            elif ev_ebitda < 16.0:
                score, reason = 55, "Fair enterprise multiple (12x - 16x)"
            elif ev_ebitda < 22.0:
                score, reason = 35, "Stretched enterprise valuation (16x - 22x)"
            else:
                score, reason = 15, "Expensive enterprise multiple (> 22x)"
            metrics.append(
                MetricScoreItem(
                    key="ev_to_ebitda",
                    label="EV / EBITDA",
                    pillar="valuation",
                    value=ev_ebitda,
                    display_value=f"{ev_ebitda:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 6. Earnings Per Share (EPS & YoY trajectory)
        latest_eps = overview.eps if overview.eps is not None else (
            statements[0].eps if statements else None
        )
        if latest_eps is None:
            metrics.append(self._unavailable_metric("eps", "Earnings Per Share (EPS)", "valuation"))
        elif latest_eps <= 0:
            metrics.append(
                MetricScoreItem(
                    key="eps",
                    label="Earnings Per Share (EPS)",
                    pillar="valuation",
                    value=latest_eps,
                    display_value=f"{latest_eps:.2f}",
                    score=12,
                    verdict="bearish",
                    reason="Negative earnings per share",
                )
            )
        else:
            eps_yoy = None
            if len(statements) >= 2:
                eps_yoy = self._compute_yoy_pct(statements[0].eps, statements[1].eps)

            if eps_yoy is not None:
                if eps_yoy >= 15:
                    score, reason = 92, f"Positive EPS with strong +{eps_yoy:.1f}% YoY growth"
                elif eps_yoy >= 5:
                    score, reason = 78, f"Positive EPS growing +{eps_yoy:.1f}% YoY"
                elif eps_yoy >= -5:
                    score, reason = 60, f"Positive EPS, stable YoY ({eps_yoy:+.1f}%)"
                else:
                    score, reason = 38, f"Positive EPS, but declined {eps_yoy:.1f}% YoY"
            else:
                score, reason = 68, "Positive trailing earnings per share"

            metrics.append(
                MetricScoreItem(
                    key="eps",
                    label="Earnings Per Share (EPS)",
                    pillar="valuation",
                    value=latest_eps,
                    display_value=f"{latest_eps:.2f}",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        return metrics

    def _evaluate_profitability(
        self,
        overview: CompanyOverviewResponse,
        statements: list[FinancialStatementPeriod],
    ) -> list[MetricScoreItem]:
        metrics: list[MetricScoreItem] = []
        is_financial = overview.sector == "Financial Services"

        # 7. Return on Equity (ROE)
        roe = overview.roe
        if roe is None:
            metrics.append(self._unavailable_metric("roe", "Return on Equity (ROE)", "profitability"))
        else:
            if roe < 0:
                score, reason = 10, "Negative return on equity"
            elif roe < 8:
                score, reason = 35, "Weak capital efficiency (ROE < 8%)"
            elif roe < 15:
                score, reason = 58, "Moderate return on equity (8% - 15%)"
            elif roe < 22:
                score, reason = 80, "Strong return on equity (15% - 22%)"
            else:
                score, reason = 95, "Exceptional return on equity (> 22%)"
            metrics.append(
                MetricScoreItem(
                    key="roe",
                    label="Return on Equity (ROE)",
                    pillar="profitability",
                    value=roe,
                    display_value=f"{roe:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 8. Return on Assets (ROA) - adjusted for Financial Services leverage
        roa = overview.roa
        if roa is None:
            metrics.append(self._unavailable_metric("roa", "Return on Assets (ROA)", "profitability"))
        else:
            if roa < 0:
                score, reason = 10, "Negative return on assets"
            elif is_financial:
                if roa >= 1.5:
                    score, reason = 92, "Top-tier bank asset profitability (ROA >= 1.5%)"
                elif roa >= 1.0:
                    score, reason = 76, "Healthy financial sector ROA (1.0% - 1.5%)"
                elif roa >= 0.5:
                    score, reason = 55, "Average financial sector ROA (0.5% - 1.0%)"
                else:
                    score, reason = 32, "Low financial sector ROA (< 0.5%)"
            else:
                if roa >= 10:
                    score, reason = 95, "High asset efficiency (ROA >= 10%)"
                elif roa >= 6:
                    score, reason = 78, "Solid return on assets (6% - 10%)"
                elif roa >= 3:
                    score, reason = 55, "Moderate return on assets (3% - 6%)"
                else:
                    score, reason = 32, "Low asset profitability (ROA < 3%)"
            metrics.append(
                MetricScoreItem(
                    key="roa",
                    label="Return on Assets (ROA)",
                    pillar="profitability",
                    value=roa,
                    display_value=f"{roa:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 9. Gross Profit Margin (from annual statements)
        gross_margin: float | None = None
        if statements and statements[0].gross_profit is not None and statements[0].total_revenue:
            if statements[0].total_revenue > 0:
                gross_margin = round(
                    (statements[0].gross_profit / statements[0].total_revenue) * 100, 2
                )

        if gross_margin is None:
            metrics.append(
                self._unavailable_metric(
                    "gross_margin",
                    "Gross Profit Margin",
                    "profitability",
                    "Gross profit not separately reported",
                )
            )
        else:
            if gross_margin < 10:
                score, reason = 25, "Very thin gross margin (< 10%)"
            elif gross_margin < 25:
                score, reason = 50, "Moderate gross margin (10% - 25%)"
            elif gross_margin < 45:
                score, reason = 75, "Healthy gross margin (25% - 45%)"
            else:
                score, reason = 92, "Strong pricing power (Gross Margin >= 45%)"
            metrics.append(
                MetricScoreItem(
                    key="gross_margin",
                    label="Gross Profit Margin",
                    pillar="profitability",
                    value=gross_margin,
                    display_value=f"{gross_margin:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 10. Operating Margin
        op_margin = overview.operating_margin
        if (
            op_margin is None
            and statements
            and statements[0].operating_income is not None
            and statements[0].total_revenue
            and statements[0].total_revenue > 0
        ):
            op_margin = round(
                (statements[0].operating_income / statements[0].total_revenue) * 100, 2
            )

        if op_margin is None:
            metrics.append(
                self._unavailable_metric("operating_margin", "Operating Margin", "profitability")
            )
        else:
            if op_margin < 0:
                score, reason = 10, "Operating loss (negative EBIT margin)"
            elif op_margin < 8:
                score, reason = 38, "Low operating margin (< 8%)"
            elif op_margin < 15:
                score, reason = 58, "Moderate operating margin (8% - 15%)"
            elif op_margin < 25:
                score, reason = 80, "Strong operating profitability (15% - 25%)"
            else:
                score, reason = 95, "Superior operating margin (>= 25%)"
            metrics.append(
                MetricScoreItem(
                    key="operating_margin",
                    label="Operating Margin",
                    pillar="profitability",
                    value=op_margin,
                    display_value=f"{op_margin:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 11. Net Profit Margin
        net_margin = overview.profit_margin
        if (
            net_margin is None
            and statements
            and statements[0].net_income is not None
            and statements[0].total_revenue
            and statements[0].total_revenue > 0
        ):
            net_margin = round(
                (statements[0].net_income / statements[0].total_revenue) * 100, 2
            )

        if net_margin is None:
            metrics.append(
                self._unavailable_metric("profit_margin", "Net Profit Margin", "profitability")
            )
        else:
            if net_margin < 0:
                score, reason = 10, "Net loss (negative bottom-line margin)"
            elif net_margin < 5:
                score, reason = 38, "Thin net profit margin (< 5%)"
            elif net_margin < 12:
                score, reason = 58, "Solid net profit margin (5% - 12%)"
            elif net_margin < 20:
                score, reason = 80, "High net profit margin (12% - 20%)"
            else:
                score, reason = 95, "Exceptional bottom-line margin (>= 20%)"
            metrics.append(
                MetricScoreItem(
                    key="profit_margin",
                    label="Net Profit Margin",
                    pillar="profitability",
                    value=net_margin,
                    display_value=f"{net_margin:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 12. Multi-Year Earnings & EBITDA Consistency
        net_incomes = [s.net_income for s in statements if s.net_income is not None]
        if not net_incomes:
            metrics.append(
                self._unavailable_metric(
                    "earnings_consistency",
                    "Multi-Year Profit Consistency",
                    "profitability",
                )
            )
        else:
            profitable_years = sum(1 for val in net_incomes if val > 0)
            total_years = len(net_incomes)
            ratio_pct = round((profitable_years / total_years) * 100, 1)

            ebitda_positive = (
                statements[0].ebitda is not None and statements[0].ebitda > 0
            )
            if profitable_years == total_years:
                score = 92 if ebitda_positive or is_financial else 85
                reason = f"Profitable in all {total_years} reported annual periods"
            elif ratio_pct >= 75:
                score = 70
                reason = f"Profitable in {profitable_years} of {total_years} reported years"
            elif ratio_pct >= 50:
                score = 48
                reason = f"Mixed profitability ({profitable_years}/{total_years} profitable years)"
            else:
                score = 20
                reason = f"Frequent losses ({profitable_years}/{total_years} profitable years)"

            metrics.append(
                MetricScoreItem(
                    key="earnings_consistency",
                    label="Multi-Year Profit Consistency",
                    pillar="profitability",
                    value=ratio_pct,
                    display_value=f"{profitable_years}/{total_years} yrs",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        return metrics
    def _evaluate_financial_health(
        self,
        overview: CompanyOverviewResponse,
        statements: list[FinancialStatementPeriod],
    ) -> list[MetricScoreItem]:
        metrics: list[MetricScoreItem] = []
        latest = statements[0] if statements else None
        is_financial = overview.sector == "Financial Services"

        # 13. Debt to Equity (yfinance reports percentage points, e.g. 45.0 -> 0.45x)
        dte_ratio: float | None = None
        if overview.debt_to_equity is not None:
            dte_ratio = round(overview.debt_to_equity / 100.0, 2)
        elif (
            latest is not None
            and latest.total_debt is not None
            and latest.total_equity is not None
            and latest.total_equity > 0
        ):
            dte_ratio = round(latest.total_debt / latest.total_equity, 2)

        if dte_ratio is None:
            metrics.append(
                self._unavailable_metric("debt_to_equity", "Debt to Equity", "financial_health")
            )
        elif dte_ratio < 0:
            metrics.append(
                MetricScoreItem(
                    key="debt_to_equity",
                    label="Debt to Equity",
                    pillar="financial_health",
                    value=dte_ratio,
                    display_value=f"{dte_ratio:.2f}x",
                    score=10,
                    verdict="bearish",
                    reason="Negative shareholders' equity",
                )
            )
        elif is_financial:
            score = 62 if dte_ratio < 8.0 else 45
            metrics.append(
                MetricScoreItem(
                    key="debt_to_equity",
                    label="Debt to Equity",
                    pillar="financial_health",
                    value=dte_ratio,
                    display_value=f"{dte_ratio:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason="Leverage evaluated in Financial Services sector context",
                )
            )
        else:
            if dte_ratio < 0.5:
                score, reason = 92, "Conservative debt load (< 0.5x equity)"
            elif dte_ratio < 1.0:
                score, reason = 76, "Manageable leverage (0.5x - 1.0x equity)"
            elif dte_ratio < 2.0:
                score, reason = 52, "Moderate financial leverage (1.0x - 2.0x)"
            elif dte_ratio < 3.0:
                score, reason = 32, "High debt-to-equity ratio (2.0x - 3.0x)"
            else:
                score, reason = 15, "Heavy debt burden (> 3.0x equity)"
            metrics.append(
                MetricScoreItem(
                    key="debt_to_equity",
                    label="Debt to Equity",
                    pillar="financial_health",
                    value=dte_ratio,
                    display_value=f"{dte_ratio:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 14. Current Ratio
        cr = overview.current_ratio
        if cr is None:
            metrics.append(
                self._unavailable_metric(
                    "current_ratio",
                    "Current Ratio",
                    "financial_health",
                    "Current ratio not applicable or unavailable",
                )
            )
        else:
            if cr < 1.0:
                score, reason = 25, "Short-term liquidity risk (Current Ratio < 1.0)"
            elif cr < 1.3:
                score, reason = 50, "Tight short-term liquidity (1.0 - 1.3)"
            elif cr < 2.5:
                score, reason = 88, "Strong short-term liquidity buffer (1.3 - 2.5)"
            elif cr < 4.0:
                score, reason = 76, "Very high liquidity cushion (2.5 - 4.0)"
            else:
                score, reason = 62, "Excess working capital (> 4.0)"
            metrics.append(
                MetricScoreItem(
                    key="current_ratio",
                    label="Current Ratio",
                    pillar="financial_health",
                    value=cr,
                    display_value=f"{cr:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 15. Balance Sheet Solvency (Equity / Total Assets)
        equity_ratio: float | None = None
        if latest is not None and latest.total_assets and latest.total_assets > 0:
            equity = latest.total_equity
            if equity is None and latest.total_liabilities is not None:
                equity = latest.total_assets - latest.total_liabilities
            if equity is not None:
                equity_ratio = round((equity / latest.total_assets) * 100, 2)

        if equity_ratio is None:
            metrics.append(
                self._unavailable_metric(
                    "equity_to_assets", "Equity to Total Assets", "financial_health"
                )
            )
        elif is_financial:
            if equity_ratio >= 10.0:
                score, reason = 85, "Strong bank capital buffer (Equity >= 10% of assets)"
            elif equity_ratio >= 7.0:
                score, reason = 68, "Solid financial institution capitalization (7% - 10%)"
            else:
                score, reason = 40, "Thin capital buffer (< 7% of assets)"
            metrics.append(
                MetricScoreItem(
                    key="equity_to_assets",
                    label="Equity to Total Assets",
                    pillar="financial_health",
                    value=equity_ratio,
                    display_value=f"{equity_ratio:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )
        else:
            if equity_ratio <= 0:
                score, reason = 10, "Insolvent balance sheet (negative equity)"
            elif equity_ratio < 25:
                score, reason = 35, "Low equity share (< 25% of assets)"
            elif equity_ratio < 45:
                score, reason = 58, "Balanced capital structure (25% - 45% equity)"
            elif equity_ratio < 65:
                score, reason = 80, "Strong balance sheet solvency (45% - 65% equity)"
            else:
                score, reason = 92, "Fortress balance sheet (>= 65% equity)"
            metrics.append(
                MetricScoreItem(
                    key="equity_to_assets",
                    label="Equity to Total Assets",
                    pillar="financial_health",
                    value=equity_ratio,
                    display_value=f"{equity_ratio:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 16. Cash vs. Total Debt Coverage
        if (
            latest is None
            or latest.cash_and_equivalents is None
            or latest.total_debt is None
        ):
            metrics.append(
                self._unavailable_metric(
                    "cash_to_debt", "Cash to Total Debt", "financial_health"
                )
            )
        elif latest.total_debt <= 0:
            metrics.append(
                MetricScoreItem(
                    key="cash_to_debt",
                    label="Cash to Total Debt",
                    pillar="financial_health",
                    value=100.0,
                    display_value="Debt-Free",
                    score=98,
                    verdict="bullish",
                    reason="Zero financial debt on the balance sheet",
                )
            )
        else:
            cash_debt_ratio = round(latest.cash_and_equivalents / latest.total_debt, 2)
            if cash_debt_ratio >= 1.0:
                score, reason = 95, "Net cash position (cash exceeds total debt)"
            elif cash_debt_ratio >= 0.5:
                score, reason = 76, "Healthy cash coverage (>= 50% of total debt)"
            elif cash_debt_ratio >= 0.25:
                score, reason = 55, "Moderate cash reserves (25% - 50% of debt)"
            else:
                score, reason = 30, "Low cash relative to debt (< 25%)"
            metrics.append(
                MetricScoreItem(
                    key="cash_to_debt",
                    label="Cash to Total Debt",
                    pillar="financial_health",
                    value=cash_debt_ratio,
                    display_value=f"{cash_debt_ratio:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 17. Earnings Quality (Operating Cash Flow / Net Income)
        if (
            latest is None
            or latest.operating_cash_flow is None
            or latest.net_income is None
        ):
            metrics.append(
                self._unavailable_metric(
                    "ocf_to_net_income",
                    "Cash Conversion (OCF / Net Income)",
                    "financial_health",
                )
            )
        elif latest.operating_cash_flow <= 0:
            metrics.append(
                MetricScoreItem(
                    key="ocf_to_net_income",
                    label="Cash Conversion (OCF / Net Income)",
                    pillar="financial_health",
                    value=0.0,
                    display_value="Negative OCF",
                    score=15,
                    verdict="bearish",
                    reason="Negative operating cash flow",
                )
            )
        elif latest.net_income <= 0:
            metrics.append(
                MetricScoreItem(
                    key="ocf_to_net_income",
                    label="Cash Conversion (OCF / Net Income)",
                    pillar="financial_health",
                    value=1.0,
                    display_value="Positive OCF",
                    score=62,
                    verdict="neutral",
                    reason="Positive operating cash flow despite accounting net loss",
                )
            )
        else:
            ocf_ratio = round(latest.operating_cash_flow / latest.net_income, 2)
            if ocf_ratio >= 1.1:
                score, reason = 92, "High earnings quality (OCF > 110% of net income)"
            elif ocf_ratio >= 0.85:
                score, reason = 76, "Solid cash conversion (OCF >= 85% of net income)"
            elif ocf_ratio >= 0.6:
                score, reason = 52, "Moderate cash conversion (60% - 85%)"
            else:
                score, reason = 30, "Weak cash conversion (< 60% of net income)"
            metrics.append(
                MetricScoreItem(
                    key="ocf_to_net_income",
                    label="Cash Conversion (OCF / Net Income)",
                    pillar="financial_health",
                    value=ocf_ratio,
                    display_value=f"{ocf_ratio:.2f}x",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 18. Free Cash Flow & CapEx Discipline
        if latest is None or latest.free_cash_flow is None:
            metrics.append(
                self._unavailable_metric(
                    "free_cash_flow", "Free Cash Flow (FCF)", "financial_health"
                )
            )
        elif latest.free_cash_flow <= 0:
            metrics.append(
                MetricScoreItem(
                    key="free_cash_flow",
                    label="Free Cash Flow (FCF)",
                    pillar="financial_health",
                    value=latest.free_cash_flow,
                    display_value="Negative FCF",
                    score=20,
                    verdict="bearish",
                    reason="Negative free cash flow after capital expenditures",
                )
            )
        else:
            if (
                latest.operating_cash_flow is not None
                and latest.operating_cash_flow > 0
            ):
                fcf_conversion = round(
                    (latest.free_cash_flow / latest.operating_cash_flow) * 100, 1
                )
                if fcf_conversion >= 65:
                    score, reason = 92, f"Strong FCF generation ({fcf_conversion:.0f}% of OCF)"
                elif fcf_conversion >= 40:
                    score, reason = 76, f"Healthy FCF after CapEx ({fcf_conversion:.0f}% of OCF)"
                else:
                    score, reason = 65, f"Positive FCF, capital-intensive ({fcf_conversion:.0f}% of OCF)"
                display = f"{fcf_conversion:.0f}% of OCF"
            else:
                score, reason = 75, "Positive annual free cash flow"
                display = "Positive"

            metrics.append(
                MetricScoreItem(
                    key="free_cash_flow",
                    label="Free Cash Flow (FCF)",
                    pillar="financial_health",
                    value=latest.free_cash_flow,
                    display_value=display,
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        return metrics

    def _evaluate_growth_and_dividends(
        self,
        overview: CompanyOverviewResponse,
        statements: list[FinancialStatementPeriod],
        dividend_history: DividendHistoryResponse,
    ) -> list[MetricScoreItem]:
        metrics: list[MetricScoreItem] = []

        # 19. Revenue Growth YoY
        rev_yoy = (
            self._compute_yoy_pct(statements[0].total_revenue, statements[1].total_revenue)
            if len(statements) >= 2
            else None
        )
        if rev_yoy is None:
            metrics.append(
                self._unavailable_metric(
                    "revenue_growth_yoy", "Revenue Growth (YoY)", "growth_and_dividend"
                )
            )
        else:
            if rev_yoy >= 15:
                score, reason = 92, f"Rapid top-line expansion (+{rev_yoy:.1f}% YoY)"
            elif rev_yoy >= 5:
                score, reason = 76, f"Solid revenue growth (+{rev_yoy:.1f}% YoY)"
            elif rev_yoy >= 0:
                score, reason = 55, f"Flat-to-modest revenue growth (+{rev_yoy:.1f}% YoY)"
            elif rev_yoy >= -5:
                score, reason = 38, f"Slight revenue contraction ({rev_yoy:.1f}% YoY)"
            else:
                score, reason = 18, f"Significant revenue decline ({rev_yoy:.1f}% YoY)"
            metrics.append(
                MetricScoreItem(
                    key="revenue_growth_yoy",
                    label="Revenue Growth (YoY)",
                    pillar="growth_and_dividend",
                    value=rev_yoy,
                    display_value=f"{rev_yoy:+.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 20. Net Income Growth YoY
        if (
            len(statements) < 2
            or statements[0].net_income is None
            or statements[1].net_income is None
        ):
            metrics.append(
                self._unavailable_metric(
                    "net_income_growth_yoy",
                    "Net Income Growth (YoY)",
                    "growth_and_dividend",
                )
            )
        else:
            curr_ni = statements[0].net_income
            prev_ni = statements[1].net_income
            if prev_ni <= 0 and curr_ni > 0:
                metrics.append(
                    MetricScoreItem(
                        key="net_income_growth_yoy",
                        label="Net Income Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=100.0,
                        display_value="Turnaround",
                        score=88,
                        verdict="bullish",
                        reason="Turned profitable compared to prior year loss",
                    )
                )
            elif prev_ni > 0 and curr_ni <= 0:
                metrics.append(
                    MetricScoreItem(
                        key="net_income_growth_yoy",
                        label="Net Income Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=-100.0,
                        display_value="Loss Swing",
                        score=12,
                        verdict="bearish",
                        reason="Swung from net profit to net loss",
                    )
                )
            elif prev_ni <= 0 and curr_ni <= 0:
                metrics.append(
                    MetricScoreItem(
                        key="net_income_growth_yoy",
                        label="Net Income Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=0.0,
                        display_value="Consecutive Loss",
                        score=15,
                        verdict="bearish",
                        reason="Unprofitable in both current and prior year",
                    )
                )
            else:
                ni_yoy = round(((curr_ni - prev_ni) / abs(prev_ni)) * 100, 2)
                if ni_yoy >= 15:
                    score, reason = 92, f"Strong earnings acceleration (+{ni_yoy:.1f}% YoY)"
                elif ni_yoy >= 5:
                    score, reason = 76, f"Healthy net income growth (+{ni_yoy:.1f}% YoY)"
                elif ni_yoy >= -5:
                    score, reason = 54, f"Stable net income ({ni_yoy:+.1f}% YoY)"
                else:
                    score, reason = 28, f"Net income contraction ({ni_yoy:.1f}% YoY)"
                metrics.append(
                    MetricScoreItem(
                        key="net_income_growth_yoy",
                        label="Net Income Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=ni_yoy,
                        display_value=f"{ni_yoy:+.2f}%",
                        score=score,
                        verdict=self._score_to_signal(score),
                        reason=reason,
                    )
                )

        # 21. Free Cash Flow Growth YoY
        if (
            len(statements) < 2
            or statements[0].free_cash_flow is None
            or statements[1].free_cash_flow is None
        ):
            metrics.append(
                self._unavailable_metric(
                    "fcf_growth_yoy",
                    "Free Cash Flow Growth (YoY)",
                    "growth_and_dividend",
                )
            )
        else:
            curr_fcf = statements[0].free_cash_flow
            prev_fcf = statements[1].free_cash_flow
            if prev_fcf <= 0 and curr_fcf > 0:
                metrics.append(
                    MetricScoreItem(
                        key="fcf_growth_yoy",
                        label="Free Cash Flow Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=100.0,
                        display_value="Positive Turnaround",
                        score=86,
                        verdict="bullish",
                        reason="Free cash flow turned positive YoY",
                    )
                )
            elif prev_fcf > 0 and curr_fcf <= 0:
                metrics.append(
                    MetricScoreItem(
                        key="fcf_growth_yoy",
                        label="Free Cash Flow Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=-100.0,
                        display_value="Negative Swing",
                        score=18,
                        verdict="bearish",
                        reason="Free cash flow turned negative YoY",
                    )
                )
            elif prev_fcf <= 0 and curr_fcf <= 0:
                metrics.append(
                    MetricScoreItem(
                        key="fcf_growth_yoy",
                        label="Free Cash Flow Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=0.0,
                        display_value="Negative FCF",
                        score=20,
                        verdict="bearish",
                        reason="Negative free cash flow in consecutive years",
                    )
                )
            else:
                fcf_yoy = round(((curr_fcf - prev_fcf) / abs(prev_fcf)) * 100, 2)
                if fcf_yoy >= 15:
                    score, reason = 90, f"Strong free cash flow expansion (+{fcf_yoy:.1f}% YoY)"
                elif fcf_yoy >= 3:
                    score, reason = 75, f"Growing free cash flow (+{fcf_yoy:.1f}% YoY)"
                elif fcf_yoy >= -10:
                    score, reason = 52, f"Stable free cash flow ({fcf_yoy:+.1f}% YoY)"
                else:
                    score, reason = 30, f"Declining free cash flow ({fcf_yoy:.1f}% YoY)"
                metrics.append(
                    MetricScoreItem(
                        key="fcf_growth_yoy",
                        label="Free Cash Flow Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=fcf_yoy,
                        display_value=f"{fcf_yoy:+.2f}%",
                        score=score,
                        verdict=self._score_to_signal(score),
                        reason=reason,
                    )
                )

        # 22. Dividend Yield
        div_yield = overview.dividend_yield
        if div_yield is None or div_yield <= 0:
            metrics.append(
                MetricScoreItem(
                    key="dividend_yield",
                    label="Dividend Yield",
                    pillar="growth_and_dividend",
                    value=0.0,
                    display_value="0.00%",
                    score=48,
                    verdict="neutral",
                    reason="No active dividend yield (capital retained for growth)",
                )
            )
        else:
            if div_yield < 1.5:
                score, reason = 58, "Modest dividend yield (< 1.5%)"
            elif div_yield < 3.5:
                score, reason = 78, "Attractive dividend yield (1.5% - 3.5%)"
            elif div_yield <= 7.5:
                score, reason = 92, "High income dividend yield (3.5% - 7.5%)"
            else:
                score, reason = 65, "Very high yield (> 7.5%) - verify payout sustainability"
            metrics.append(
                MetricScoreItem(
                    key="dividend_yield",
                    label="Dividend Yield",
                    pillar="growth_and_dividend",
                    value=div_yield,
                    display_value=f"{div_yield:.2f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        # 23. Dividend Per Share Growth (YoY)
        history = dividend_history.history
        if not history:
            metrics.append(
                self._unavailable_metric(
                    "dividend_growth_yoy",
                    "Dividend Growth (YoY)",
                    "growth_and_dividend",
                    "No dividend payout history",
                )
            )
        else:
            # Skip current partial calendar year if fewer payouts occurred than prior year
            target_point = history[0]
            if (
                len(history) >= 2
                and history[0].payouts_count < history[1].payouts_count
                and history[1].yoy_change_pct is not None
            ):
                target_point = history[1]

            if target_point.yoy_change_pct is None:
                metrics.append(
                    MetricScoreItem(
                        key="dividend_growth_yoy",
                        label="Dividend Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=target_point.total_dividend_per_share,
                        display_value=f"{target_point.total_dividend_per_share:.2f}",
                        score=65,
                        verdict="bullish",
                        reason=f"Paid dividend in {target_point.year} (first recorded year)",
                    )
                )
            else:
                div_yoy = target_point.yoy_change_pct
                if div_yoy > 8:
                    score, reason = 92, f"Strong dividend hike (+{div_yoy:.1f}% in {target_point.year})"
                elif div_yoy > 0:
                    score, reason = 80, f"Dividend raised (+{div_yoy:.1f}% in {target_point.year})"
                elif div_yoy == 0:
                    score, reason = 60, f"Dividend maintained unchanged in {target_point.year}"
                else:
                    score, reason = 25, f"Dividend reduced ({div_yoy:.1f}% in {target_point.year})"
                metrics.append(
                    MetricScoreItem(
                        key="dividend_growth_yoy",
                        label="Dividend Growth (YoY)",
                        pillar="growth_and_dividend",
                        value=div_yoy,
                        display_value=f"{div_yoy:+.2f}%",
                        score=score,
                        verdict=self._score_to_signal(score),
                        reason=reason,
                    )
                )

        # 24. Dividend FCF Payout Coverage
        latest = statements[0] if statements else None
        if latest is None or latest.dividends_paid is None or latest.dividends_paid <= 0:
            metrics.append(
                self._unavailable_metric(
                    "dividend_payout_safety",
                    "Dividend FCF Payout Ratio",
                    "growth_and_dividend",
                    "No cash dividends paid in latest annual statement",
                )
            )
        elif latest.free_cash_flow is None or latest.free_cash_flow <= 0:
            metrics.append(
                MetricScoreItem(
                    key="dividend_payout_safety",
                    label="Dividend FCF Payout Ratio",
                    pillar="growth_and_dividend",
                    value=100.0,
                    display_value="Uncovered",
                    score=20,
                    verdict="bearish",
                    reason="Dividend paid despite negative or missing free cash flow",
                )
            )
        else:
            fcf_payout_pct = round(
                (latest.dividends_paid / latest.free_cash_flow) * 100, 1
            )
            if fcf_payout_pct <= 50:
                score, reason = 94, f"Very safe FCF payout ratio ({fcf_payout_pct:.0f}%)"
            elif fcf_payout_pct <= 75:
                score, reason = 78, f"Well-covered dividend ({fcf_payout_pct:.0f}% of FCF)"
            elif fcf_payout_pct <= 100:
                score, reason = 55, f"High FCF payout ratio ({fcf_payout_pct:.0f}%)"
            else:
                score, reason = 25, f"Dividend exceeds annual FCF ({fcf_payout_pct:.0f}%)"
            metrics.append(
                MetricScoreItem(
                    key="dividend_payout_safety",
                    label="Dividend FCF Payout Ratio",
                    pillar="growth_and_dividend",
                    value=fcf_payout_pct,
                    display_value=f"{fcf_payout_pct:.1f}%",
                    score=score,
                    verdict=self._score_to_signal(score),
                    reason=reason,
                )
            )

        return metrics

    async def score_company(self, ticker: str) -> FundamentalScoreResponse:
        """Fetch all fundamental datasets concurrently and compute the 24-metric score."""
        clean_ticker = ticker.strip().upper()

        overview_res, statements_res, dividends_res = await asyncio.gather(
            fundamental_data_service.get_overview(clean_ticker),
            fundamental_data_service.get_financial_statements(
                clean_ticker, period_type="annual"
            ),
            fundamental_data_service.get_dividend_history(clean_ticker),
            return_exceptions=True,
        )

        # Propagate errors if the core overview lookup failed
        if isinstance(overview_res, BaseException):
            raise overview_res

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

        all_metrics: list[MetricScoreItem] = []
        all_metrics.extend(self._evaluate_valuation(overview_res, statements_list))
        all_metrics.extend(self._evaluate_profitability(overview_res, statements_list))
        all_metrics.extend(self._evaluate_financial_health(overview_res, statements_list))
        all_metrics.extend(
            self._evaluate_growth_and_dividends(
                overview_res, statements_list, dividend_data
            )
        )

        pillar_summaries: list[PillarScoreSummary] = []
        weighted_sum = 0.0
        active_weight_total = 0.0

        for pillar_key, pillar_label, weight in PILLAR_CONFIG:
            pillar_items = [m for m in all_metrics if m.pillar == pillar_key]
            valid_scores = [m.score for m in pillar_items if m.score is not None]

            if valid_scores:
                avg_score = round(sum(valid_scores) / len(valid_scores), 1)
                weighted_sum += avg_score * weight
                active_weight_total += weight
            else:
                avg_score = None

            pillar_summaries.append(
                PillarScoreSummary(
                    key=pillar_key,
                    label=pillar_label,
                    weight=weight,
                    score=avg_score,
                    verdict=self._score_to_signal(avg_score),
                    available_metrics=len(valid_scores),
                    total_metrics=len(pillar_items),
                )
            )

        overall_score = (
            round(weighted_sum / active_weight_total, 1)
            if active_weight_total > 0
            else None
        )

        available_count = sum(1 for m in all_metrics if m.score is not None)
        total_count = len(all_metrics)
        coverage_pct = (
            round((available_count / total_count) * 100, 1) if total_count > 0 else 0.0
        )

        return FundamentalScoreResponse(
            ticker=clean_ticker,
            name=overview_res.name,
            sector=overview_res.sector,
            currency=overview_res.currency,
            company_size=self._classify_market_cap(overview_res.market_cap),
            overall_score=overall_score,
            verdict=self._score_to_verdict(overall_score),
            data_coverage_pct=coverage_pct,
            pillars=pillar_summaries,
            metrics=all_metrics,
        )


fundamental_scoring_service = FundamentalScoringService()