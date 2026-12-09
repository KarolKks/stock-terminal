from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QComboBox,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QAbstractItemView,
)

from api.client import ApiClient
from ui.styles import NAVY, WHITE, BORDER_GREY, TEXT_DARK, TEXT_MUTED, COMBOBOX_STYLE
from utils.worker import run_in_background

_VERDICT_META = {
    "STRONG_BUY": ("MOCNE KUPUJ", "#1B5E20", "#E8F5E9"),
    "BUY": ("KUPUJ", "#2E7D32", "#E8F5E9"),
    "NEUTRAL": ("NEUTRALNIE", "#37474F", "#ECEFF1"),
    "SELL": ("SPRZEDAJ", "#C62828", "#FFEBEE"),
    "STRONG_SELL": ("MOCNE SPRZEDAJ", "#B71C1C", "#FFEBEE"),
}

_SIGNAL_META = {
    "bullish": ("Pozytywny", "#2E7D32"),
    "neutral": ("Neutralny", "#455A64"),
    "bearish": ("Negatywny", "#C62828"),
    "unavailable": ("Brak danych", "#9E9E9E"),
}

_PILLAR_PL = {
    "valuation": "Wycena",
    "profitability": "Rentowność",
    "financial_health": "Kondycja finansowa",
    "growth_and_dividend": "Wzrost i dywidendy",
}


class FundamentalScoringWidget(QWidget):
    """Uproszczony widok 24-wskaźnikowego algorytmu scoringowego spółki."""

    def __init__(self, api: ApiClient, parent=None):
        super().__init__(parent)
        self.api = api
        self.ticker = ""
        self.is_active = False
        self._loaded_ticker = ""
        self._all_metrics: list[dict] = []
        self._build_ui()

    def _build_ui(self):
        self.setStyleSheet(f"background-color: {WHITE}; border-radius: 6px;")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        # Górny pasek: nazwa spółki + wynik główny + werdykt
        top_row = QHBoxLayout()
        self.lbl_title = QLabel("Wybierz spółkę, aby obliczyć scoring fundamentalny.")
        self.lbl_title.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {NAVY};")
        top_row.addWidget(self.lbl_title, stretch=1)

        self.lbl_overall = QLabel("— / 100")
        self.lbl_overall.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {NAVY};")
        top_row.addWidget(self.lbl_overall)

        self.lbl_verdict = QLabel("BRAK OCENY")
        self.lbl_verdict.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_verdict.setStyleSheet(
            "background-color: #ECEFF1; color: #37474F; font-weight: 700; padding: 6px 12px; border-radius: 6px;"
        )
        top_row.addWidget(self.lbl_verdict)
        layout.addLayout(top_row)

        # Podtytuł z danymi spółki oraz pasek 4 filarów
        self.lbl_subtitle = QLabel("24 wskaźniki w 4 filarach (Wycena, Rentowność, Kondycja, Wzrost i dywidendy)")
        self.lbl_subtitle.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED};")
        layout.addWidget(self.lbl_subtitle)

        self.lbl_pillars = QLabel("Filary: Wycena: — | Rentowność: — | Kondycja: — | Wzrost i dyw.: —")
        self.lbl_pillars.setStyleSheet(
            f"background-color: #F4F6FB; color: {TEXT_DARK}; font-size: 12.5px; "
            f"font-weight: 600; padding: 8px 12px; border: 1px solid {BORDER_GREY}; border-radius: 6px;"
        )
        layout.addWidget(self.lbl_pillars)

        # Filtr filaru + pokrycie danych
        filter_row = QHBoxLayout()
        lbl_f = QLabel("Filar:")
        lbl_f.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {NAVY};")
        filter_row.addWidget(lbl_f)

        self.combo_pillar = QComboBox()
        self.combo_pillar.setStyleSheet(COMBOBOX_STYLE)
        self.combo_pillar.setMinimumWidth(210)
        self.combo_pillar.addItem("Wszystkie filary (24)", "all")
        for key, label_pl in _PILLAR_PL.items():
            self.combo_pillar.addItem(label_pl, key)
        self.combo_pillar.currentIndexChanged.connect(self._apply_table_filter)
        filter_row.addWidget(self.combo_pillar)

        filter_row.addStretch()
        self.lbl_coverage = QLabel("")
        self.lbl_coverage.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED};")
        filter_row.addWidget(self.lbl_coverage)
        layout.addLayout(filter_row)

        # Tabela 24 wskaźników
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["Filar", "Wskaźnik", "Wartość", "Ocena", "Sygnał", "Uzasadnienie"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)

        hdr = self.table.horizontalHeader()
        for col in range(5):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)

        self.table.setStyleSheet(
            f"QTableWidget {{ background-color: {WHITE}; alternate-background-color: #F4F6FB; "
            f"color: {TEXT_DARK}; border: 1px solid {BORDER_GREY}; border-radius: 6px; font-size: 12.5px; }} "
            f"QHeaderView::section {{ background-color: {NAVY}; color: {WHITE}; font-weight: 600; padding: 6px; border: none; }}"
        )
        layout.addWidget(self.table, stretch=1)

    def set_active(self, active: bool):
        self.is_active = active
        if active:
            self.load()

    def set_ticker(self, ticker: str):
        clean = ticker.strip().upper()
        if clean != self.ticker:
            self.ticker = clean
            self._loaded_ticker = ""
        if self.is_active:
            self.load()

    def load(self, force: bool = False):
        if not self.ticker or (not force and self._loaded_ticker == self.ticker):
            return

        ticker = self.ticker
        self.lbl_title.setText(f"Obliczanie scoringu dla {ticker}...")
        self.lbl_subtitle.setText("Pobieranie danych fundamentalnych...")
        self.lbl_overall.setText("— / 100")
        self.lbl_coverage.setText("")
        self.table.setRowCount(0)

        run_in_background(
            lambda: self.api.get_fundamental_score(ticker),
            on_success=lambda data: self._render(ticker, data),
            on_error=lambda err: self._on_error(ticker, err),
        )

    def _on_error(self, ticker: str, err_msg: str):
        if ticker == self.ticker:
            self.lbl_title.setText(f"Błąd scoringu ({ticker})")
            self.lbl_subtitle.setText(str(err_msg))

    def _render(self, ticker: str, data: dict):
        if ticker != self.ticker:
            return
        self._loaded_ticker = ticker

        name = data.get("name") or ticker
        sector = data.get("sector") or "Brak sektora"
        size_tier = data.get("company_size") or "Unknown"
        currency = data.get("currency") or ""
        self.lbl_title.setText(f"{ticker} – {name}")
        self.lbl_subtitle.setText(
            f"Sektor: {sector}   |   Wielkość: {size_tier}" + (f"   |   Waluta: {currency}" if currency else "")
        )

        overall = data.get("overall_score")
        self.lbl_overall.setText(f"{overall:.1f} / 100" if overall is not None else "— / 100")

        verdict_pl, fg, bg = _VERDICT_META.get(data.get("verdict", "NEUTRAL"), ("NEUTRALNIE", "#37474F", "#ECEFF1"))
        self.lbl_verdict.setText(verdict_pl)
        self.lbl_verdict.setStyleSheet(
            f"background-color: {bg}; color: {fg}; font-weight: 700; padding: 6px 12px; border-radius: 6px; border: 1px solid {fg};"
        )

        pillars_map = {p["key"]: p for p in data.get("pillars", [])}
        pillar_parts = []
        for key, label_pl in _PILLAR_PL.items():
            p = pillars_map.get(key)
            sc = f"{p['score']:.1f}/100 ({p.get('available_metrics', 0)}/{p.get('total_metrics', 6)})" if p and p.get("score") is not None else "—"
            pillar_parts.append(f"{label_pl}: {sc}")
        self.lbl_pillars.setText("   |   ".join(pillar_parts))

        self._all_metrics = data.get("metrics", [])
        avail = sum(1 for m in self._all_metrics if m.get("score") is not None)
        self.lbl_coverage.setText(
            f"Pokrycie danych: {data.get('data_coverage_pct', 0.0):.1f}% ({avail}/{len(self._all_metrics)})"
        )
        self._apply_table_filter()

    def _apply_table_filter(self, *_):
        selected = self.combo_pillar.currentData()
        filtered = [m for m in self._all_metrics if not selected or selected == "all" or m.get("pillar") == selected]

        self.table.setRowCount(len(filtered))
        for row, item in enumerate(filtered):
            score_val = item.get("score")
            sig_pl, sig_color = _SIGNAL_META.get(item.get("verdict", "unavailable"), ("—", TEXT_MUTED))
            reason = item.get("reason", "")

            cells = [
                QTableWidgetItem(_PILLAR_PL.get(item.get("pillar", ""), item.get("pillar", ""))),
                QTableWidgetItem(item.get("label", "")),
                QTableWidgetItem(item.get("display_value") or "—"),
                QTableWidgetItem(f"{int(round(score_val))} / 100" if score_val is not None else "—"),
                QTableWidgetItem(sig_pl),
                QTableWidgetItem(reason),
            ]
            cells[2].setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            cells[3].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            cells[4].setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            cells[4].setForeground(QColor(sig_color))
            cells[5].setToolTip(reason)

            for col, cell in enumerate(cells):
                self.table.setItem(row, col, cell)