from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QListWidget,
    QListWidgetItem,
)

from ui.styles import (
    WHITE,
    LIGHT_GREY_BG,
    BORDER_GREY,
    TEXT_DARK,
    BUTTON_PRIMARY_STYLE,
    LIST_STYLE,
)

STOCK_CATALOG: list[tuple[str, str]] = [
    # GPW (Polska)
    ("PKO.WA", "PKO Bank Polski S.A."),
    ("PKN.WA", "ORLEN S.A."),
    ("PZU.WA", "Powszechny Zakład Ubezpieczeń S.A."),
    ("PEO.WA", "Bank Polska Kasa Opieki S.A. (Pekao)"),
    ("CDR.WA", "CD PROJEKT S.A."),
    ("DNP.WA", "Dino Polska S.A."),
    ("KGH.WA", "KGHM Polska Miedź S.A."),
    ("LPP.WA", "LPP S.A."),
    ("ALE.WA", "Allegro.eu S.A."),
    ("SPL.WA", "Santander Bank Polska S.A."),
    ("MBK.WA", "mBank S.A."),
    ("ING.WA", "ING Bank Śląski S.A."),
    ("ALR.WA", "Alior Bank S.A."),
    ("BDX.WA", "Budimex S.A."),
    ("KRU.WA", "KRUK S.A."),
    ("KTY.WA", "Grupa Kęty S.A."),
    ("OPL.WA", "Orange Polska S.A."),
    ("CPS.WA", "Cyfrowy Polsat S.A."),
    ("PGE.WA", "PGE Polska Grupa Energetyczna S.A."),
    ("TPE.WA", "TAURON Polska Energia S.A."),
    ("ENA.WA", "ENEA S.A."),
    ("JSW.WA", "Jastrzębska Spółka Węglowa S.A."),
    ("CCC.WA", "CCC S.A."),
    ("ACP.WA", "Asseco Poland S.A."),
    ("XTB.WA", "XTB S.A."),
    ("11B.WA", "11 bit studios S.A."),
    ("TXT.WA", "Text S.A."),
    ("GPW.WA", "Giełda Papierów Wartościowych w Warszawie S.A."),
    ("BFT.WA", "Benefit Systems S.A."),
    ("ZAB.WA", "Żabka Group S.A."),

    # USA (NASDAQ / NYSE)
    ("AAPL", "Apple Inc."),
    ("MSFT", "Microsoft Corporation"),
    ("NVDA", "NVIDIA Corporation"),
    ("GOOGL", "Alphabet Inc. (Class A)"),
    ("GOOG", "Alphabet Inc. (Class C)"),
    ("AMZN", "Amazon.com, Inc."),
    ("META", "Meta Platforms, Inc."),
    ("TSLA", "Tesla, Inc."),
    ("BRK-B", "Berkshire Hathaway Inc. (Class B)"),
    ("AVGO", "Broadcom Inc."),
    ("TSM", "Taiwan Semiconductor Manufacturing Co."),
    ("LLY", "Eli Lilly and Company"),
    ("JPM", "JPMorgan Chase & Co."),
    ("V", "Visa Inc."),
    ("MA", "Mastercard Incorporated"),
    ("WMT", "Walmart Inc."),
    ("UNH", "UnitedHealth Group Incorporated"),
    ("XOM", "Exxon Mobil Corporation"),
    ("COST", "Costco Wholesale Corporation"),
    ("PG", "The Procter & Gamble Company"),
    ("JNJ", "Johnson & Johnson"),
    ("HD", "The Home Depot, Inc."),
    ("BAC", "Bank of America Corporation"),
    ("NFLX", "Netflix, Inc."),
    ("AMD", "Advanced Micro Devices, Inc."),
    ("INTC", "Intel Corporation"),
    ("QCOM", "QUALCOMM Incorporated"),
    ("CRM", "Salesforce, Inc."),
    ("ORCL", "Oracle Corporation"),
    ("ADBE", "Adobe Inc."),
    ("CSCO", "Cisco Systems, Inc."),
    ("ACN", "Accenture plc"),
    ("PEP", "PepsiCo, Inc."),
    ("KO", "The Coca-Cola Company"),
    ("MCD", "McDonald's Corporation"),
    ("DIS", "The Walt Disney Company"),
    ("NKE", "NIKE, Inc."),
    ("SBUX", "Starbucks Corporation"),
    ("PYPL", "PayPal Holdings, Inc."),
    ("UBER", "Uber Technologies, Inc."),
    ("SPOT", "Spotify Technology S.A."),
    ("SHOP", "Shopify Inc."),
    ("PLTR", "Palantir Technologies Inc."),
    ("SNOW", "Snowflake Inc."),
    ("COIN", "Coinbase Global, Inc."),
    ("BA", "The Boeing Company"),
    ("CAT", "Caterpillar Inc."),
    ("GE", "GE Aerospace"),
    ("F", "Ford Motor Company"),
    ("GM", "General Motors Company"),

    # Indeksy / ETF / Krypto
    ("WIG20.WA", "Indeks WIG20 (GPW)"),
    ("^GSPC", "S&P 500 Index"),
    ("^IXIC", "NASDAQ Composite Index"),
    ("^DJI", "Dow Jones Industrial Average"),
    ("^GDAXI", "DAX Performance Index (Niemcy)"),
    ("SPY", "SPDR S&P 500 ETF Trust"),
    ("QQQ", "Invesco QQQ Trust (NASDAQ-100)"),
    ("VOO", "Vanguard S&P 500 ETF"),
    ("GLD", "SPDR Gold Shares ETF (Złoto)"),
    ("BTC-USD", "Bitcoin USD"),
    ("ETH-USD", "Ethereum USD"),
    ("SOL-USD", "Solana USD"),
]


class TickerDirectoryDialog(QDialog):

    ticker_selected_for_chart = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Lista akcji")
        self.setMinimumSize(480, 460)
        self.resize(520, 520)
        self.setStyleSheet(f"background-color: {LIGHT_GREY_BG};")

        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(12)

        self.list_stocks = QListWidget()
        self.list_stocks.setStyleSheet(LIST_STYLE)
        for ticker, name in STOCK_CATALOG:
            item = QListWidgetItem(f"{ticker} - {name}")
            item.setData(Qt.ItemDataRole.UserRole, ticker)
            self.list_stocks.addItem(item)

        if self.list_stocks.count() > 0:
            self.list_stocks.setCurrentRow(0)

        self.list_stocks.itemDoubleClicked.connect(self._on_open_chart)
        root.addWidget(self.list_stocks, stretch=1)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)

        self.btn_open_chart = QPushButton("Pokaż wykres")
        self.btn_open_chart.setStyleSheet(BUTTON_PRIMARY_STYLE)
        self.btn_open_chart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open_chart.clicked.connect(self._on_open_chart)
        btn_row.addWidget(self.btn_open_chart)

        btn_row.addStretch()

        self.btn_close = QPushButton("Zamknij")
        self.btn_close.setStyleSheet(
            f"QPushButton {{ background: {WHITE}; color: {TEXT_DARK}; border: 1px solid {BORDER_GREY}; "
            f"border-radius: 6px; padding: 8px 14px; font-size: 13px; }}"
            f"QPushButton:hover {{ background: #EEEEEE; }}"
        )
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.clicked.connect(self.reject)
        btn_row.addWidget(self.btn_close)

        root.addLayout(btn_row)

    def _on_open_chart(self, *_args):
        item = self.list_stocks.currentItem()
        if not item:
            return
        ticker = item.data(Qt.ItemDataRole.UserRole) or ""
        if ticker:
            self.ticker_selected_for_chart.emit(ticker)
            self.accept()