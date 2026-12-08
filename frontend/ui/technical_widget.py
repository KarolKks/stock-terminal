from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from api.client import ApiClient
from ui.styles import NAVY, WHITE, BORDER_GREY, TEXT_DARK, TEXT_MUTED
from utils.worker import run_in_background

_SIGNAL_PL = {
    "bullish": "Wzrostowy",
    "bearish": "Spadkowy",
    "neutral": "Neutralny",
    "overbought": "Wykupienie",
    "oversold": "Wyprzedanie",
}


def _fmt(val, decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{val:,.{decimals}f}".replace(",", " ")


class TechnicalAnalysisWidget(QWidget):
    """Prosty widok najnowszych wskaźników analizy technicznej."""

    def __init__(self, api: ApiClient, parent=None):
        super().__init__(parent)
        self.api = api
        self.ticker = ""
        self.interval = "1d"
        self.period = "6mo"
        self.is_active = False
        self._last_key = ""

        self.setStyleSheet(f"background-color: {WHITE}; border-radius: 6px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.lbl_header = QLabel("Wybierz spółkę, aby zobaczyć analizę techniczną.")
        self.lbl_header.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {NAVY};")
        layout.addWidget(self.lbl_header)

        self.lbl_signals = QLabel("")
        self.lbl_signals.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_MUTED};")
        layout.addWidget(self.lbl_signals)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Wskaźnik", "Wartość"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.setStyleSheet(
            f"""
            QTableWidget {{
                background-color: {WHITE};
                alternate-background-color: #F4F6FB;
                color: {TEXT_DARK};
                border: 1px solid {BORDER_GREY};
                border-radius: 6px;
                gridline-color: #E0E0E0;
                font-size: 13px;
            }}
            QHeaderView::section {{
                background-color: {NAVY};
                color: {WHITE};
                font-weight: 600;
                padding: 6px;
                border: none;
            }}
            """
        )
        layout.addWidget(self.table, stretch=1)

    def set_active(self, active: bool):
        self.is_active = active
        if active:
            self.load()

    def set_params(self, ticker: str, interval: str, period: str):
        self.ticker = ticker.strip().upper()
        self.interval = interval
        self.period = period
        if self.is_active:
            self.load()

    def load(self, force: bool = False):
        if not self.ticker:
            return
        key = f"{self.ticker}:{self.interval}:{self.period}"
        if not force and key == self._last_key:
            return

        ticker, interval, period = self.ticker, self.interval, self.period
        self.lbl_header.setText(f"Ładowanie analizy technicznej dla {ticker}...")
        self.lbl_signals.setText("")
        self.table.setRowCount(0)

        run_in_background(
            lambda: self.api.get_technical_analysis(ticker, interval=interval, period=period),
            on_success=lambda data: self._render(key, data),
            on_error=lambda err: self.lbl_header.setText(f"Błąd ({ticker}): {err}"),
        )

    def _render(self, key: str, data: dict):
        if key != f"{self.ticker}:{self.interval}:{self.period}":
            return
        self._last_key = key

        latest = data.get("latest")
        if not latest:
            self.lbl_header.setText(f"{self.ticker} – brak danych do analizy technicznej.")
            return

        self.lbl_header.setText(
            f"{self.ticker} – Analiza techniczna ({self.interval}, {self.period})"
        )

        trend = _SIGNAL_PL.get(latest.get("trend_signal"), "—")
        rsi_sig = _SIGNAL_PL.get(latest.get("rsi_signal"), "—")
        macd_sig = _SIGNAL_PL.get(latest.get("macd_signal_state"), "—")
        self.lbl_signals.setText(
            f"Sygnały:   Trend (SMA): {trend}   |   RSI: {rsi_sig}   |   MACD: {macd_sig}"
        )

        rows = [
            ("Cena zamknięcia", _fmt(latest.get("close"))),
            ("SMA (20 / 50 / 200)", f"{_fmt(latest.get('sma_20'))}  /  {_fmt(latest.get('sma_50'))}  /  {_fmt(latest.get('sma_200'))}"),
            ("EMA (12 / 26)", f"{_fmt(latest.get('ema_12'))}  /  {_fmt(latest.get('ema_26'))}"),
            ("Wstęgi Bollingera (Górna / Środek / Dolna)", f"{_fmt(latest.get('bb_upper'))}  /  {_fmt(latest.get('bb_middle'))}  /  {_fmt(latest.get('bb_lower'))}"),
            ("RSI (14)", _fmt(latest.get("rsi_14"))),
            ("MACD (Linia / Sygnał / Histogram)", f"{_fmt(latest.get('macd_line'))}  /  {_fmt(latest.get('macd_signal'))}  /  {_fmt(latest.get('macd_histogram'))}"),
            ("Stochastic (%K / %D)", f"{_fmt(latest.get('stoch_k'))}  /  {_fmt(latest.get('stoch_d'))}"),
            ("ATR (14)", _fmt(latest.get("atr_14"))),
            ("OBV (On-Balance Volume)", _fmt(latest.get("obv"), decimals=0)),
        ]

        self.table.setRowCount(len(rows))
        for r, (name, value) in enumerate(rows):
            self.table.setItem(r, 0, QTableWidgetItem(name))
            self.table.setItem(r, 1, QTableWidgetItem(value))