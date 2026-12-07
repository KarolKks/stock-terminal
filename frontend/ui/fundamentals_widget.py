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
from ui.styles import (
    NAVY,
    WHITE,
    BORDER_GREY,
    TEXT_DARK,
    TEXT_MUTED,
    COMBOBOX_STYLE,
    ERROR_RED,
    SUCCESS_GREEN,
)
from utils.worker import run_in_background


def _fmt_num(val, suffix: str = "", decimals: int = 2) -> str:
    if val is None:
        return "—"
    return f"{val:,.{decimals}f}{suffix}".replace(",", " ")


def _fmt_big(val, currency: str = "") -> str:
    if val is None:
        return "—"
    abs_v = abs(val)
    cur = f" {currency}" if currency else ""
    if abs_v >= 1_000_000_000_000:
        return f"{val / 1_000_000_000_000:,.2f} bln{cur}".replace(",", " ")
    if abs_v >= 1_000_000_000:
        return f"{val / 1_000_000_000:,.2f} mld{cur}".replace(",", " ")
    if abs_v >= 1_000_000:
        return f"{val / 1_000_000:,.2f} mln{cur}".replace(",", " ")
    return f"{val:,.2f}{cur}".replace(",", " ")


def _pct(num, den) -> float | None:
    if num is None or den is None or den == 0:
        return None
    return round((num / den) * 100.0, 2)


def _make_table(columns: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(columns))
    table.setHorizontalHeaderLabels(columns)
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    table.setAlternatingRowColors(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    table.setStyleSheet(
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
    return table


class FundamentalsManager:
    """Zarządza 3 prostymi zakładkami danych fundamentalnych."""

    def __init__(self, api: ApiClient):
        self.api = api
        self.ticker = ""
        self.active_tab = 0  # 0 = wykres, 1 = przegląd, 2 = sprawozdania, 3 = dywidendy
        self._loaded: dict[str, bool] = {}
        self._overview_data: dict = {}
        self._annual_by_year: dict[str, dict] = {}

        self.tab_overview = self._build_overview_tab()
        self.tab_financials = self._build_financials_tab()
        self.tab_dividends = self._build_dividends_tab()

    # --- Budowa zakładek ---

    def _build_overview_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background-color: {WHITE}; border-radius: 6px;")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        self.lbl_ov_header = QLabel("Wybierz spółkę, aby zobaczyć dane fundamentalne.")
        self.lbl_ov_header.setStyleSheet(f"font-size: 16px; font-weight: 700; color: {NAVY};")
        top.addWidget(self.lbl_ov_header)
        top.addStretch()

        lbl_yr = QLabel("Rok:")
        lbl_yr.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_DARK};")
        top.addWidget(lbl_yr)

        self.combo_ov_year = QComboBox()
        self.combo_ov_year.setStyleSheet(COMBOBOX_STYLE)
        self.combo_ov_year.setMinimumWidth(110)
        self.combo_ov_year.currentIndexChanged.connect(self._render_overview_table)
        top.addWidget(self.combo_ov_year)
        layout.addLayout(top)

        self.lbl_ov_meta = QLabel("")
        self.lbl_ov_meta.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED};")
        layout.addWidget(self.lbl_ov_meta)

        self.lbl_ov_desc = QLabel("")
        self.lbl_ov_desc.setWordWrap(True)
        self.lbl_ov_desc.setMaximumHeight(80)
        self.lbl_ov_desc.setStyleSheet(f"font-size: 12px; color: {TEXT_DARK};")
        layout.addWidget(self.lbl_ov_desc)

        self.tbl_overview = _make_table(["Wskaźnik", "Wartość", "Wskaźnik", "Wartość"])
        layout.addWidget(self.tbl_overview, stretch=1)
        return w

    def _build_financials_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background-color: {WHITE}; border-radius: 6px;")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        top = QHBoxLayout()
        lbl = QLabel("Okres raportowania:")
        lbl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {TEXT_DARK};")
        top.addWidget(lbl)

        self.combo_fin_period = QComboBox()
        self.combo_fin_period.setStyleSheet(COMBOBOX_STYLE)
        self.combo_fin_period.addItem("Roczne", "annual")
        self.combo_fin_period.addItem("Kwartalne", "quarterly")
        self.combo_fin_period.currentIndexChanged.connect(self._on_fin_period_changed)
        top.addWidget(self.combo_fin_period)

        self.lbl_fin_status = QLabel("")
        self.lbl_fin_status.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED}; margin-left: 10px;")
        top.addWidget(self.lbl_fin_status)
        top.addStretch()
        layout.addLayout(top)

        self.tbl_financials = _make_table(["Pozycja"])
        layout.addWidget(self.tbl_financials, stretch=1)
        return w

    def _build_dividends_tab(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet(f"background-color: {WHITE}; border-radius: 6px;")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.lbl_div_status = QLabel("Wybierz spółkę, aby zobaczyć historię dywidend.")
        self.lbl_div_status.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {NAVY};")
        layout.addWidget(self.lbl_div_status)

        self.tbl_dividends = _make_table(
            ["Rok", "Dywidenda na akcję", "Liczba wypłat", "Zmiana r/r"]
        )
        layout.addWidget(self.tbl_dividends, stretch=1)
        return w

    # --- Sterowanie i ładowanie danych ---

    def set_ticker(self, ticker: str):
        clean = ticker.strip().upper()
        if clean != self.ticker:
            self.ticker = clean
            self._loaded.clear()
            self._overview_data = {}
            self._annual_by_year.clear()
        self.refresh_active_tab()

    def on_tab_changed(self, tab_index: int):
        self.active_tab = tab_index
        self.refresh_active_tab()

    def refresh_active_tab(self, force: bool = False):
        if not self.ticker or self.active_tab == 0:
            return
        if self.active_tab == 1:
            self._load_overview(force=force)
        elif self.active_tab == 2:
            self._load_financials(force=force)
        elif self.active_tab == 3:
            self._load_dividends(force=force)

    def _on_fin_period_changed(self, _):
        self._load_financials(force=True)

    # --- Zakładka 1: Przegląd ---

    def _load_overview(self, force: bool = False):
        key = f"ov:{self.ticker}"
        if not force and self._loaded.get(key):
            return

        ticker = self.ticker
        self.lbl_ov_header.setText(f"Ładowanie danych dla {ticker}...")
        self.lbl_ov_meta.setText("")
        self.lbl_ov_desc.setText("")
        self.tbl_overview.setRowCount(0)
        self.combo_ov_year.blockSignals(True)
        self.combo_ov_year.clear()
        self.combo_ov_year.blockSignals(False)

        def _fetch():
            overview = self.api.get_company_overview(ticker)
            try:
                fin = self.api.get_financial_statements(ticker, period="annual")
                statements = fin.get("statements", [])
            except Exception:
                statements = []
            return overview, statements

        run_in_background(
            _fetch,
            on_success=lambda res: self._render_overview(ticker, res[0], res[1]),
            on_error=lambda err: self.lbl_ov_header.setText(f"Błąd ({ticker}): {err}"),
        )

    def _render_overview(self, ticker: str, d: dict, statements: list[dict]):
        if ticker != self.ticker:
            return
        self._loaded[f"ov:{ticker}"] = True
        self._overview_data = d

        cur = d.get("currency") or ""
        name = d.get("name") or ticker
        self.lbl_ov_header.setText(f"{name} ({ticker})")

        meta_parts = [
            f"Giełda: {d['exchange']}" if d.get("exchange") else "",
            f"Waluta: {cur}" if cur else "",
            f"Sektor: {d['sector']}" if d.get("sector") else "",
            f"Branża: {d['industry']}" if d.get("industry") else "",
            f"Pracownicy: {d['employees']:,}".replace(",", " ") if d.get("employees") else "",
        ]
        self.lbl_ov_meta.setText("  •  ".join(p for p in meta_parts if p))

        desc = (d.get("description") or "").strip()
        self.lbl_ov_desc.setText(desc[:360] + ("..." if len(desc) > 360 else ""))

        self._annual_by_year = {}
        for s in statements:
            yr = str(s.get("period_end", ""))[:4]
            if yr and yr not in self._annual_by_year:
                self._annual_by_year[yr] = s

        self.combo_ov_year.blockSignals(True)
        self.combo_ov_year.clear()
        self.combo_ov_year.addItem("Bieżący", "current")
        for yr in sorted(self._annual_by_year.keys(), reverse=True):
            self.combo_ov_year.addItem(yr, yr)
        self.combo_ov_year.setCurrentIndex(0)
        self.combo_ov_year.blockSignals(False)

        self._render_overview_table()

    def _render_overview_table(self, *_args):
        d = self._overview_data
        if not d:
            return

        cur = d.get("currency") or ""
        selected = self.combo_ov_year.currentData() or "current"

        if selected == "current":
            metrics = [
                ("Kapitalizacja", _fmt_big(d.get("market_cap"), cur)),
                ("ROE", _fmt_num(d.get("roe"), " %")),
                ("C/Z (P/E)", _fmt_num(d.get("pe_ratio"))),
                ("ROA", _fmt_num(d.get("roa"), " %")),
                ("Forward P/E", _fmt_num(d.get("forward_pe"))),
                ("Marża netto", _fmt_num(d.get("profit_margin"), " %")),
                ("C/WK (P/B)", _fmt_num(d.get("pb_ratio"))),
                ("Marża operacyjna", _fmt_num(d.get("operating_margin"), " %")),
                ("C/P (P/S)", _fmt_num(d.get("ps_ratio"))),
                ("Stopa dywidendy", _fmt_num(d.get("dividend_yield"), " %")),
                ("EV / EBITDA", _fmt_num(d.get("ev_to_ebitda"))),
                ("Dług / Kapitał", _fmt_num(d.get("debt_to_equity"))),
                ("EPS (zysk/akcję)", _fmt_num(d.get("eps"), f" {cur}" if cur else "")),
                ("Płynność bieżąca", _fmt_num(d.get("current_ratio"))),
            ]
        else:
            s = self._annual_by_year.get(selected, {})
            rev = s.get("total_revenue")
            net = s.get("net_income")
            op = s.get("operating_income")
            eq = s.get("total_equity")
            assets = s.get("total_assets")
            debt = s.get("total_debt")

            metrics = [
                ("Przychody ogółem", _fmt_big(rev, cur)),
                ("ROE", _fmt_num(_pct(net, eq), " %")),
                ("Zysk brutto", _fmt_big(s.get("gross_profit"), cur)),
                ("ROA", _fmt_num(_pct(net, assets), " %")),
                ("Zysk operacyjny (EBIT)", _fmt_big(op, cur)),
                ("Marża netto", _fmt_num(_pct(net, rev), " %")),
                ("EBITDA", _fmt_big(s.get("ebitda"), cur)),
                ("Marża operacyjna", _fmt_num(_pct(op, rev), " %")),
                ("Zysk netto", _fmt_big(net, cur)),
                ("Dług / Kapitał", _fmt_num(_pct(debt, eq))),
                ("EPS (zysk/akcję)", _fmt_num(s.get("eps"), f" {cur}" if cur else "")),
                ("Wolne przepływy (FCF)", _fmt_big(s.get("free_cash_flow"), cur)),
                ("Aktywa razem", _fmt_big(assets, cur)),
                ("Kapitał własny", _fmt_big(eq, cur)),
            ]

        rows = len(metrics) // 2
        self.tbl_overview.setRowCount(rows)
        for r in range(rows):
            left_k, left_v = metrics[r * 2]
            right_k, right_v = metrics[r * 2 + 1]
            self.tbl_overview.setItem(r, 0, QTableWidgetItem(left_k))
            self.tbl_overview.setItem(r, 1, QTableWidgetItem(left_v))
            self.tbl_overview.setItem(r, 2, QTableWidgetItem(right_k))
            self.tbl_overview.setItem(r, 3, QTableWidgetItem(right_v))

    # --- Zakładka 2: Sprawozdania ---

    def _load_financials(self, force: bool = False):
        period = self.combo_fin_period.currentData()
        key = f"fin:{self.ticker}:{period}"
        if not force and self._loaded.get(key):
            return

        ticker = self.ticker
        self.lbl_fin_status.setText(f"Pobieranie sprawozdań dla {ticker}...")
        self.tbl_financials.setRowCount(0)

        run_in_background(
            lambda: self.api.get_financial_statements(ticker, period=period),
            on_success=lambda data: self._render_financials(ticker, period, data),
            on_error=lambda err: self.lbl_fin_status.setText(f"Błąd: {err}"),
        )

    def _render_financials(self, ticker: str, period: str, data: dict):
        if ticker != self.ticker:
            return
        self._loaded[f"fin:{ticker}:{period}"] = True

        statements = data.get("statements", [])
        cur = data.get("currency") or ""
        if not statements:
            self.lbl_fin_status.setText("Brak dostępnych sprawozdań.")
            return

        self.lbl_fin_status.setText(f"Spółka: {ticker}  |  Waluta: {cur or '—'}")

        headers = ["Pozycja"] + [s["period_end"] for s in statements]
        self.tbl_financials.setColumnCount(len(headers))
        self.tbl_financials.setHorizontalHeaderLabels(headers)
        self.tbl_financials.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)

        fields = [
            ("Przychody ogółem", "total_revenue", False),
            ("Zysk brutto", "gross_profit", False),
            ("Zysk operacyjny (EBIT)", "operating_income", False),
            ("EBITDA", "ebitda", False),
            ("Zysk netto", "net_income", False),
            ("EPS (zysk na akcję)", "eps", True),
            ("Aktywa razem", "total_assets", False),
            ("Zobowiązania razem", "total_liabilities", False),
            ("Kapitał własny", "total_equity", False),
            ("Gotówka i ekwiwalenty", "cash_and_equivalents", False),
            ("Dług całkowity", "total_debt", False),
            ("Przepływy operacyjne", "operating_cash_flow", False),
            ("Nakłady inwestycyjne (CAPEX)", "capital_expenditure", False),
            ("Wolne przepływy (FCF)", "free_cash_flow", False),
            ("Wypłacone dywidendy", "dividends_paid", False),
        ]

        self.tbl_financials.setRowCount(len(fields))
        for r, (label, field_key, is_eps) in enumerate(fields):
            self.tbl_financials.setItem(r, 0, QTableWidgetItem(label))
            for c, stmt in enumerate(statements, start=1):
                val = stmt.get(field_key)
                txt = _fmt_num(val) if is_eps else _fmt_big(val)
                item = QTableWidgetItem(txt)
                item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self.tbl_financials.setItem(r, c, item)

    # --- Zakładka 3: Dywidendy ---

    def _load_dividends(self, force: bool = False):
        key = f"div:{self.ticker}"
        if not force and self._loaded.get(key):
            return

        ticker = self.ticker
        self.lbl_div_status.setText(f"Pobieranie dywidend dla {ticker}...")
        self.tbl_dividends.setRowCount(0)

        run_in_background(
            lambda: self.api.get_dividend_history(ticker),
            on_success=lambda data: self._render_dividends(ticker, data),
            on_error=lambda err: self.lbl_div_status.setText(f"Błąd: {err}"),
        )

    def _render_dividends(self, ticker: str, data: dict):
        if ticker != self.ticker:
            return
        self._loaded[f"div:{ticker}"] = True

        history = data.get("history", [])
        cur = data.get("currency") or ""
        if not history:
            self.lbl_div_status.setText(f"{ticker}: Spółka nie wypłacała dywidendy w dostępnym okresie.")
            return

        self.lbl_div_status.setText(f"Historia dywidend – {ticker} ({cur})")
        self.tbl_dividends.setRowCount(len(history))

        for r, row in enumerate(history):
            self.tbl_dividends.setItem(r, 0, QTableWidgetItem(str(row["year"])))

            dps = _fmt_num(row.get("total_dividend_per_share"), f" {cur}" if cur else "", decimals=4)
            self.tbl_dividends.setItem(r, 1, QTableWidgetItem(dps))
            self.tbl_dividends.setItem(r, 2, QTableWidgetItem(str(row.get("payouts_count", "—"))))

            yoy = row.get("yoy_change_pct")
            if yoy is None:
                yoy_item = QTableWidgetItem("—")
            else:
                sign = "+" if yoy >= 0 else ""
                yoy_item = QTableWidgetItem(f"{sign}{yoy:.2f} %")
                yoy_item.setForeground(QColor(SUCCESS_GREEN if yoy >= 0 else ERROR_RED))
            self.tbl_dividends.setItem(r, 3, yoy_item)