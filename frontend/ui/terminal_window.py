from PySide6.QtCore import Qt, Signal, QSize
from PySide6.QtGui import QKeySequence, QShortcut, QIcon, QPainter, QPen, QPixmap, QColor
from PySide6.QtWidgets import (
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QComboBox,
    QListWidget,
    QListWidgetItem,
    QInputDialog,
    QMessageBox,
    QFrame,
    QSplitter,
    QTabWidget,
)

from api.client import ApiClient
from ui.market_chart_widget import MarketChartWidget
from ui.fundamentals_widget import FundamentalsManager
from ui.scoring_widget import FundamentalScoringWidget
from ui.technical_widget import TechnicalAnalysisWidget
from ui.ticker_directory_dialog import TickerDirectoryDialog
from ui.styles import (
    NAVY,
    WHITE,
    LIGHT_GREY_BG,
    BORDER_GREY,
    TEXT_DARK,
    TEXT_MUTED,
    INPUT_STYLE,
    BUTTON_PRIMARY_STYLE,
    BUTTON_SECONDARY_STYLE,
    BUTTON_DANGER_STYLE,
    BUTTON_SMALL_STYLE,
    COMBOBOX_STYLE,
    LIST_STYLE,
    STATUS_ERROR_STYLE,
    STATUS_SUCCESS_STYLE,
)
from utils.worker import run_in_background


class TerminalWindow(QMainWindow):
    logout_requested = Signal()

    def __init__(self, api: ApiClient, username: str = "", parent=None):
        super().__init__(parent)
        self.api = api
        self.username = username

        self.categories = []
        self.current_category = None
        self.current_ticker = ""
        self.secondary_ticker = ""
        self.is_chart_fullscreen = False

        self.setWindowTitle("Stock Terminal – Pulpit inwestora")
        self.setMinimumSize(1050, 700)
        self.resize(1240, 780)

        self._build_ui()

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._exit_chart_fullscreen)

        self.load_watchlists()

    @staticmethod
    def _create_fullscreen_icon(exit_mode: bool = False, color: str = "#1A237E") -> QIcon:
        """Rysuje ikonę pełnego ekranu ([ ]) lub wyjścia z pełnego ekranu."""
        pixmap = QPixmap(18, 18)
        pixmap.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(color), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)

        if not exit_mode:
            # 4 narożniki zewnętrzne [ ]
            # Lewy górny
            painter.drawLine(3, 7, 3, 3)
            painter.drawLine(3, 3, 7, 3)
            # Prawy górny
            painter.drawLine(11, 3, 15, 3)
            painter.drawLine(15, 3, 15, 7)
            # Lewy dolny
            painter.drawLine(3, 11, 3, 15)
            painter.drawLine(3, 15, 7, 15)
            # Prawy dolny
            painter.drawLine(11, 15, 15, 15)
            painter.drawLine(15, 15, 15, 11)
        else:
            # 4 narożniki skierowane do środka (wyjście z pełnego ekranu)
            # Lewy górny
            painter.drawLine(3, 7, 7, 7)
            painter.drawLine(7, 7, 7, 3)
            # Prawy górny
            painter.drawLine(15, 7, 11, 7)
            painter.drawLine(11, 7, 11, 3)
            # Lewy dolny
            painter.drawLine(3, 11, 7, 11)
            painter.drawLine(7, 11, 7, 15)
            # Prawy dolny
            painter.drawLine(15, 11, 11, 11)
            painter.drawLine(11, 11, 11, 15)

        painter.end()
        return QIcon(pixmap)

    def _build_ui(self):
        root_widget = QWidget()
        root_widget.setStyleSheet(f"background-color: {LIGHT_GREY_BG};")
        self.setCentralWidget(root_widget)

        self.root_layout = QVBoxLayout(root_widget)
        self.root_layout.setContentsMargins(16, 12, 16, 16)
        self.root_layout.setSpacing(12)

        self.header = QFrame()
        self.header.setStyleSheet(
            f"background-color: {WHITE}; border-radius: 8px; border: 1px solid {BORDER_GREY};"
        )
        header_layout = QHBoxLayout(self.header)
        header_layout.setContentsMargins(16, 8, 16, 8)

        lbl_logo = QLabel("Stock Terminal")
        lbl_logo.setStyleSheet(
            f"font-size: 18px; font-weight: 700; color: {NAVY}; border: none;"
        )
        header_layout.addWidget(lbl_logo)

        header_layout.addStretch()

        self.lbl_user = QLabel(f"Zalogowano jako: <b>{self.username}</b>")
        self.lbl_user.setStyleSheet(f"color: {TEXT_DARK}; font-size: 13px; border: none;")
        header_layout.addWidget(self.lbl_user)

        header_layout.addSpacing(12)

        self.btn_fullscreen_header = QPushButton()
        self.btn_fullscreen_header.setIcon(self._create_fullscreen_icon(exit_mode=False, color=NAVY))
        self.btn_fullscreen_header.setIconSize(QSize(16, 16))
        self.btn_fullscreen_header.setFixedSize(32, 32)
        self.btn_fullscreen_header.setToolTip("Pełny ekran wykresu")
        self.btn_fullscreen_header.setStyleSheet(
            BUTTON_SECONDARY_STYLE + " QPushButton { padding: 0px; }"
        )
        self.btn_fullscreen_header.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_fullscreen_header.clicked.connect(lambda: self._set_chart_fullscreen(True))
        header_layout.addWidget(self.btn_fullscreen_header)

        header_layout.addSpacing(6)

        self.btn_logout = QPushButton("Wyloguj")
        self.btn_logout.setStyleSheet(BUTTON_SECONDARY_STYLE)
        self.btn_logout.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_logout.clicked.connect(self._on_logout_clicked)
        header_layout.addWidget(self.btn_logout)

        self.root_layout.addWidget(self.header)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setStyleSheet(
            "QSplitter::handle { background-color: #E0E0E0; width: 2px; }"
        )

        # --- Lewy panel: Watchlisty ---
        self.panel_watchlist = QFrame()
        self.panel_watchlist.setStyleSheet(
            f"background-color: {WHITE}; border-radius: 8px; border: 1px solid {BORDER_GREY};"
        )
        layout_wl = QVBoxLayout(self.panel_watchlist)
        layout_wl.setContentsMargins(16, 16, 16, 16)
        layout_wl.setSpacing(10)

        lbl_wl_title = QLabel("Twoje Watchlisty")
        lbl_wl_title.setStyleSheet(
            f"font-size: 16px; font-weight: 700; color: {NAVY}; border: none;"
        )
        layout_wl.addWidget(lbl_wl_title)

        lbl_cat = QLabel("Kategoria:")
        lbl_cat.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED}; border: none;")
        layout_wl.addWidget(lbl_cat)

        self.combo_categories = QComboBox()
        self.combo_categories.setStyleSheet(COMBOBOX_STYLE)
        self.combo_categories.currentIndexChanged.connect(self._on_category_changed)
        layout_wl.addWidget(self.combo_categories)

        row_cat_actions = QHBoxLayout()
        row_cat_actions.setSpacing(6)

        self.btn_add_cat = QPushButton("+ Nowa")
        self.btn_add_cat.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_add_cat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_cat.clicked.connect(self._on_create_category)
        row_cat_actions.addWidget(self.btn_add_cat)

        self.btn_edit_cat = QPushButton("Zmień nazwę")
        self.btn_edit_cat.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_edit_cat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_edit_cat.clicked.connect(self._on_rename_category)
        row_cat_actions.addWidget(self.btn_edit_cat)

        self.btn_del_cat = QPushButton("Usuń")
        self.btn_del_cat.setStyleSheet(BUTTON_DANGER_STYLE)
        self.btn_del_cat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_del_cat.clicked.connect(self._on_delete_category)
        row_cat_actions.addWidget(self.btn_del_cat)

        layout_wl.addLayout(row_cat_actions)

        lbl_tickers = QLabel("Akcje w kategorii:")
        lbl_tickers.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED}; border: none; margin-top: 6px;")
        layout_wl.addWidget(lbl_tickers)

        self.list_tickers = QListWidget()
        self.list_tickers.setStyleSheet(LIST_STYLE)
        self.list_tickers.itemClicked.connect(self._on_ticker_item_clicked)
        layout_wl.addWidget(self.list_tickers)

        lbl_add_t = QLabel("Dodaj ticker do kategorii:")
        lbl_add_t.setStyleSheet(f"font-size: 12px; color: {TEXT_MUTED}; border: none;")
        layout_wl.addWidget(lbl_add_t)

        row_add_ticker = QHBoxLayout()
        row_add_ticker.setSpacing(6)

        self.input_ticker = QLineEdit()
        self.input_ticker.setPlaceholderText("np. AAPL, TSLA")
        self.input_ticker.setStyleSheet(INPUT_STYLE)
        self.input_ticker.returnPressed.connect(self._on_add_ticker)
        row_add_ticker.addWidget(self.input_ticker)

        self.btn_add_ticker = QPushButton("+ Dodaj")
        self.btn_add_ticker.setStyleSheet(BUTTON_PRIMARY_STYLE)
        self.btn_add_ticker.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_add_ticker.clicked.connect(self._on_add_ticker)
        row_add_ticker.addWidget(self.btn_add_ticker)

        layout_wl.addLayout(row_add_ticker)

        self.btn_remove_ticker = QPushButton("Usuń zaznaczony ticker")
        self.btn_remove_ticker.setStyleSheet(BUTTON_DANGER_STYLE)
        self.btn_remove_ticker.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_remove_ticker.clicked.connect(self._on_remove_ticker)
        layout_wl.addWidget(self.btn_remove_ticker)

        self.lbl_wl_status = QLabel("")
        self.lbl_wl_status.setWordWrap(True)
        self.lbl_wl_status.setStyleSheet("border: none;")
        layout_wl.addWidget(self.lbl_wl_status)

        splitter.addWidget(self.panel_watchlist)

        # --- Prawy panel: Wykresy i moduły analityczne ---
        panel_chart = QFrame()
        panel_chart.setStyleSheet(
            f"background-color: {NAVY}; border-radius: 8px; border: 1px solid {BORDER_GREY};"
        )
        self.layout_chart_panel = QVBoxLayout(panel_chart)
        self.layout_chart_panel.setContentsMargins(16, 12, 16, 12)
        self.layout_chart_panel.setSpacing(10)

        controls_bar = QFrame()
        controls_bar.setStyleSheet("background: transparent; border: none;")
        controls_layout = QHBoxLayout(controls_bar)
        controls_layout.setContentsMargins(0, 0, 0, 0)
        controls_layout.setSpacing(8)

        lbl_select_ticker = QLabel("Akcja:")
        lbl_select_ticker.setStyleSheet("color: white; font-weight: 600; font-size: 13px;")
        controls_layout.addWidget(lbl_select_ticker)

        self.combo_ticker = QComboBox()
        self.combo_ticker.setEditable(True)
        self.combo_ticker.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo_ticker.setStyleSheet(COMBOBOX_STYLE)
        self.combo_ticker.setMinimumWidth(110)
        self.combo_ticker.currentTextChanged.connect(self._on_ticker_selection_changed)
        controls_layout.addWidget(self.combo_ticker)

        self.btn_ticker_list = QPushButton("Lista akcji")
        self.btn_ticker_list.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_ticker_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ticker_list.clicked.connect(self._open_ticker_directory)
        controls_layout.addWidget(self.btn_ticker_list)

        lbl_period = QLabel("Okres:")
        lbl_period.setStyleSheet("color: white; font-size: 13px;")
        controls_layout.addWidget(lbl_period)

        self.combo_period = QComboBox()
        self.combo_period.setStyleSheet(COMBOBOX_STYLE)
        self.combo_period.addItems(["1d", "5d", "1mo", "3mo", "6mo", "1y", "2y", "5y", "ytd", "max"])
        self.combo_period.setCurrentText("6mo")
        self.combo_period.currentTextChanged.connect(self._on_chart_params_changed)
        controls_layout.addWidget(self.combo_period)

        lbl_interval = QLabel("Interwał:")
        lbl_interval.setStyleSheet("color: white; font-size: 13px;")
        controls_layout.addWidget(lbl_interval)

        self.combo_interval = QComboBox()
        self.combo_interval.setStyleSheet(COMBOBOX_STYLE)
        self.combo_interval.addItems(["1m", "5m", "15m", "30m", "1h", "1d", "1wk", "1mo"])
        self.combo_interval.setCurrentText("1d")
        self.combo_interval.currentTextChanged.connect(self._on_chart_params_changed)
        controls_layout.addWidget(self.combo_interval)

        self.btn_refresh_chart = QPushButton("Odśwież")
        self.btn_refresh_chart.setStyleSheet(BUTTON_SECONDARY_STYLE)
        self.btn_refresh_chart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_chart.clicked.connect(self._on_refresh_clicked)
        controls_layout.addWidget(self.btn_refresh_chart)

        self.btn_quick_add = QPushButton("+ Dodaj do watchlisty")
        self.btn_quick_add.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_quick_add.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_quick_add.clicked.connect(self._on_quick_add_to_watchlist)
        controls_layout.addWidget(self.btn_quick_add)

        self.btn_compare_chart = QPushButton("+ Porównaj wykres")
        self.btn_compare_chart.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_compare_chart.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_compare_chart.clicked.connect(self._toggle_secondary_chart)
        controls_layout.addWidget(self.btn_compare_chart)

        controls_layout.addStretch()

        # Ikona wyjścia z pełnego ekranu w prawym górnym rogu widoku pełnoekranowego
        self.btn_exit_fullscreen = QPushButton()
        self.btn_exit_fullscreen.setIcon(
            self._create_fullscreen_icon(exit_mode=True, color="#FFFFFF")
        )
        self.btn_exit_fullscreen.setIconSize(QSize(16, 16))
        self.btn_exit_fullscreen.setFixedSize(30, 30)
        self.btn_exit_fullscreen.setToolTip("Wyjdź z pełnego ekranu (Esc)")
        self.btn_exit_fullscreen.setStyleSheet(
            """
            QPushButton {
                background-color: #283593;
                border: 1px solid #5C6BC0;
                border-radius: 5px;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: #3949AB;
            }
            """
        )
        self.btn_exit_fullscreen.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_exit_fullscreen.setVisible(False)
        self.btn_exit_fullscreen.clicked.connect(lambda: self._set_chart_fullscreen(False))
        controls_layout.addWidget(self.btn_exit_fullscreen)

        self.layout_chart_panel.addWidget(controls_bar)

        # --- Kontener zakładki wykresów (maks. 2 wykresy jeden pod drugim) ---
        self.charts_splitter = QSplitter(Qt.Orientation.Vertical)
        self.charts_splitter.setStyleSheet(
            "QSplitter::handle { background-color: #3949AB; height: 4px; }"
        )

        self.chart = MarketChartWidget()
        self.charts_splitter.addWidget(self.chart)

        self.panel_secondary_chart = QWidget()
        self.panel_secondary_chart.setVisible(False)
        sec_layout = QVBoxLayout(self.panel_secondary_chart)
        sec_layout.setContentsMargins(0, 0, 0, 0)
        sec_layout.setSpacing(6)

        sec_bar = QFrame()
        sec_bar.setStyleSheet(
            "background-color: #1E2057; border-radius: 6px; border: 1px solid #3949AB;"
        )
        sec_bar_layout = QHBoxLayout(sec_bar)
        sec_bar_layout.setContentsMargins(10, 4, 10, 4)
        sec_bar_layout.setSpacing(8)

        lbl_sec = QLabel("Porównaj z:")
        lbl_sec.setStyleSheet("color: #C5CAE9; font-weight: 600; font-size: 12px; border: none;")
        sec_bar_layout.addWidget(lbl_sec)

        self.combo_ticker_secondary = QComboBox()
        self.combo_ticker_secondary.setEditable(True)
        self.combo_ticker_secondary.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.combo_ticker_secondary.setStyleSheet(COMBOBOX_STYLE)
        self.combo_ticker_secondary.setMinimumWidth(110)
        self.combo_ticker_secondary.currentTextChanged.connect(self._on_secondary_ticker_changed)
        sec_bar_layout.addWidget(self.combo_ticker_secondary)

        self.btn_ticker_list_secondary = QPushButton("Lista akcji")
        self.btn_ticker_list_secondary.setStyleSheet(BUTTON_SMALL_STYLE)
        self.btn_ticker_list_secondary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ticker_list_secondary.clicked.connect(self._open_secondary_ticker_directory)
        sec_bar_layout.addWidget(self.btn_ticker_list_secondary)

        sec_bar_layout.addStretch()

        self.btn_close_secondary = QPushButton("✕")
        self.btn_close_secondary.setToolTip("Zamknij drugi wykres")
        self.btn_close_secondary.setStyleSheet(BUTTON_DANGER_STYLE)
        self.btn_close_secondary.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_secondary.clicked.connect(lambda: self._set_secondary_chart_visible(False))
        sec_bar_layout.addWidget(self.btn_close_secondary)

        sec_layout.addWidget(sec_bar)

        self.chart_secondary = MarketChartWidget()
        sec_layout.addWidget(self.chart_secondary, stretch=1)

        self.charts_splitter.addWidget(self.panel_secondary_chart)
        self.charts_splitter.setStretchFactor(0, 1)
        self.charts_splitter.setStretchFactor(1, 1)

        self.fundamentals = FundamentalsManager(self.api)
        self.scoring = FundamentalScoringWidget(self.api)
        self.technical = TechnicalAnalysisWidget(self.api)

        self.tabs = QTabWidget()
        self.tabs.setStyleSheet(
            f"""
            QTabWidget::pane {{ border: none; }}
            QTabBar::tab {{
                background: #1E2057;
                color: #C5CAE9;
                padding: 8px 14px;
                margin-right: 4px;
                border-top-left-radius: 6px;
                border-top-right-radius: 6px;
                font-size: 13px;
                font-weight: 600;
            }}
            QTabBar::tab:selected {{
                background: {WHITE};
                color: {NAVY};
            }}
            """
        )
        self.tabs.addTab(self.charts_splitter, "Wykres świecowy")
        self.tabs.addTab(self.fundamentals.tab_overview, "Przegląd")
        self.tabs.addTab(self.fundamentals.tab_financials, "Sprawozdania")
        self.tabs.addTab(self.fundamentals.tab_dividends, "Dywidendy")
        self.tabs.addTab(self.scoring, "Scoring")
        self.tabs.addTab(self.technical, "Analiza techniczna")
        self.tabs.currentChanged.connect(self._on_tab_changed)

        self.layout_chart_panel.addWidget(self.tabs, stretch=1)

        self.lbl_chart_status = QLabel("")
        self.lbl_chart_status.setStyleSheet("color: #C5CAE9; font-size: 12px; border: none;")
        self.layout_chart_panel.addWidget(self.lbl_chart_status)

        splitter.addWidget(panel_chart)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        self.root_layout.addWidget(splitter, stretch=1)

    def _exit_chart_fullscreen(self):
        if self.is_chart_fullscreen:
            self._set_chart_fullscreen(False)

    def _set_chart_fullscreen(self, enabled: bool):
        self.is_chart_fullscreen = enabled

        if enabled:
            self.tabs.setCurrentWidget(self.charts_splitter)
            self.header.setVisible(False)
            self.panel_watchlist.setVisible(False)
            self.tabs.tabBar().setVisible(False)
            self.lbl_chart_status.setVisible(False)
            self.btn_exit_fullscreen.setVisible(True)

            self.root_layout.setContentsMargins(4, 4, 4, 4)
            self.layout_chart_panel.setContentsMargins(8, 6, 8, 6)
            self.layout_chart_panel.setSpacing(6)

            if self.panel_secondary_chart.isVisible():
                self.charts_splitter.setSizes([450, 450])
        else:
            self.btn_exit_fullscreen.setVisible(False)
            self.header.setVisible(True)
            self.panel_watchlist.setVisible(True)
            self.tabs.tabBar().setVisible(True)
            self.lbl_chart_status.setVisible(True)

            self.root_layout.setContentsMargins(16, 12, 16, 16)
            self.layout_chart_panel.setContentsMargins(16, 12, 16, 12)
            self.layout_chart_panel.setSpacing(10)

            if self.panel_secondary_chart.isVisible():
                self.charts_splitter.setSizes([320, 320])

    def _toggle_secondary_chart(self):
        self._set_secondary_chart_visible(not self.panel_secondary_chart.isVisible())

    def _set_secondary_chart_visible(self, visible: bool):
        self.panel_secondary_chart.setVisible(visible)
        if visible:
            self.tabs.setCurrentWidget(self.charts_splitter)
            self.btn_compare_chart.setText("Zamknij 2. wykres")
            half = 450 if self.is_chart_fullscreen else 320
            self.charts_splitter.setSizes([half, half])
            sec = self.combo_ticker_secondary.currentText().strip().upper()
            if sec:
                self.secondary_ticker = sec
                self.load_secondary_candles()
            else:
                self.chart_secondary.show_message(
                    "Wybierz lub wpisz symbol spółki powyżej, aby porównać wykres."
                )
        else:
            self.btn_compare_chart.setText("+ Porównaj wykres")

    def _on_tab_changed(self, index: int):
        self.fundamentals.on_tab_changed(index)
        self.scoring.set_active(self.tabs.widget(index) is self.scoring)
        self.technical.set_active(self.tabs.widget(index) is self.technical)

    def _open_ticker_directory(self):
        dialog = TickerDirectoryDialog(parent=self)
        dialog.ticker_selected_for_chart.connect(self._apply_directory_ticker_to_chart)
        dialog.exec()

    def _open_secondary_ticker_directory(self):
        dialog = TickerDirectoryDialog(parent=self)
        dialog.ticker_selected_for_chart.connect(self._apply_directory_ticker_to_secondary_chart)
        dialog.exec()

    def _apply_directory_ticker_to_chart(self, ticker: str):
        clean_ticker = ticker.strip().upper()
        if not clean_ticker:
            return
        self.combo_ticker.blockSignals(True)
        self.combo_ticker.setCurrentText(clean_ticker)
        self.combo_ticker.blockSignals(False)
        self.current_ticker = clean_ticker
        self.load_candles()
        self.fundamentals.set_ticker(clean_ticker)
        self.scoring.set_ticker(clean_ticker)
        self.technical.set_params(
            clean_ticker,
            self.combo_interval.currentText(),
            self.combo_period.currentText(),
        )

    def _apply_directory_ticker_to_secondary_chart(self, ticker: str):
        clean_ticker = ticker.strip().upper()
        if not clean_ticker:
            return
        self.combo_ticker_secondary.blockSignals(True)
        self.combo_ticker_secondary.setCurrentText(clean_ticker)
        self.combo_ticker_secondary.blockSignals(False)
        self.secondary_ticker = clean_ticker
        if self.panel_secondary_chart.isVisible():
            self.load_secondary_candles()

    def _on_refresh_clicked(self):
        if self.tabs.currentWidget() is self.charts_splitter:
            self.load_candles()
            if self.panel_secondary_chart.isVisible() and self.secondary_ticker:
                self.load_secondary_candles()
        elif self.tabs.currentWidget() is self.scoring:
            self.scoring.load(force=True)
        elif self.tabs.currentWidget() is self.technical:
            self.technical.load(force=True)
        else:
            self.fundamentals.refresh_active_tab(force=True)

    def load_watchlists(self, select_category_id: int = None, select_ticker: str = None):
        def _fetch():
            return self.api.get_watchlists()

        def _on_success(categories):
            self.categories = categories or []
            self.combo_categories.blockSignals(True)
            self.combo_categories.clear()

            target_idx = 0
            for idx, cat in enumerate(self.categories):
                self.combo_categories.addItem(cat["name"], cat["id"])
                if select_category_id and cat["id"] == select_category_id:
                    target_idx = idx

            self.combo_categories.blockSignals(False)

            if self.categories:
                self.combo_categories.setCurrentIndex(target_idx)
                self._update_selected_category_ui(select_ticker)
            else:
                self.current_category = None
                self.list_tickers.clear()
                self._update_ticker_combo([])
                self.chart.show_message("Utwórz pierwszą kategorię watchlisty po lewej stronie.")

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd ładowania watchlisty: {err_msg}", is_error=True)

        run_in_background(_fetch, on_success=_on_success, on_error=_on_error)

    def _on_category_changed(self, index: int):
        if index < 0 or index >= len(self.categories):
            return
        self._update_selected_category_ui()

    def _update_selected_category_ui(self, select_ticker: str = None):
        cat_idx = self.combo_categories.currentIndex()
        if cat_idx < 0 or cat_idx >= len(self.categories):
            return

        self.current_category = self.categories[cat_idx]
        items = self.current_category.get("items", [])

        self.list_tickers.clear()
        ticker_names = []
        for item in items:
            t = item["ticker"]
            ticker_names.append(t)
            list_item = QListWidgetItem(f"  {t}")
            list_item.setData(Qt.ItemDataRole.UserRole, t)
            self.list_tickers.addItem(list_item)

        self._update_ticker_combo(ticker_names, select_ticker)

    def _update_ticker_combo(self, tickers: list[str], select_ticker: str = None):
        self.combo_ticker.blockSignals(True)
        current_text = select_ticker or self.combo_ticker.currentText().strip().upper()
        self.combo_ticker.clear()

        for t in tickers:
            self.combo_ticker.addItem(t)

        if select_ticker and select_ticker in tickers:
            self.combo_ticker.setCurrentText(select_ticker)
            chosen = select_ticker
        elif current_text and current_text in tickers:
            self.combo_ticker.setCurrentText(current_text)
            chosen = current_text
        elif tickers:
            self.combo_ticker.setCurrentIndex(0)
            chosen = tickers[0]
        else:
            if current_text:
                self.combo_ticker.setCurrentText(current_text)
                chosen = current_text
            else:
                chosen = ""

        self.combo_ticker.blockSignals(False)

        self.combo_ticker_secondary.blockSignals(True)
        prev_sec = self.combo_ticker_secondary.currentText().strip().upper()
        self.combo_ticker_secondary.clear()
        for t in tickers:
            self.combo_ticker_secondary.addItem(t)

        if prev_sec:
            self.combo_ticker_secondary.setCurrentText(prev_sec)
            sec_chosen = prev_sec
        elif len(tickers) > 1:
            self.combo_ticker_secondary.setCurrentIndex(1)
            sec_chosen = tickers[1]
        elif tickers:
            self.combo_ticker_secondary.setCurrentIndex(0)
            sec_chosen = tickers[0]
        else:
            sec_chosen = ""
        self.combo_ticker_secondary.blockSignals(False)
        self.secondary_ticker = sec_chosen

        if chosen:
            self.current_ticker = chosen
            self.load_candles()
            self.fundamentals.set_ticker(chosen)
            self.scoring.set_ticker(chosen)
            self.technical.set_params(
                chosen,
                self.combo_interval.currentText(),
                self.combo_period.currentText(),
            )

        if self.panel_secondary_chart.isVisible() and self.secondary_ticker:
            self.load_secondary_candles()

    def _on_create_category(self):
        name, ok = QInputDialog.getText(
            self,
            "Nowa kategoria",
            "Wprowadź nazwę nowej kategorii watchlisty (1-50 znaków):",
        )
        if not ok or not name.strip():
            return

        name = name.strip()

        def _create():
            return self.api.create_category(name)

        def _on_success(new_cat):
            self._show_wl_status(f"Utworzono kategorię '{new_cat['name']}'.", is_error=False)
            self.load_watchlists(select_category_id=new_cat["id"])

        def _on_error(err_msg):
            self._show_wl_status(f"Nie udało się utworzyć kategorii: {err_msg}", is_error=True)

        run_in_background(_create, on_success=_on_success, on_error=_on_error)

    def _on_rename_category(self):
        if not self.current_category:
            self._show_wl_status("Brak wybranej kategorii do edycji.", is_error=True)
            return

        cat_id = self.current_category["id"]
        current_name = self.current_category["name"]

        new_name, ok = QInputDialog.getText(
            self,
            "Zmień nazwę kategorii",
            f"Nowa nazwa dla '{current_name}':",
            text=current_name,
        )
        if not ok or not new_name.strip():
            return

        new_name = new_name.strip()
        if new_name == current_name:
            return

        def _rename():
            return self.api.rename_category(cat_id, new_name)

        def _on_success(updated_cat):
            self._show_wl_status(f"Zmieniono nazwę na '{updated_cat['name']}'.", is_error=False)
            self.load_watchlists(select_category_id=updated_cat["id"])

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd zmiany nazwy: {err_msg}", is_error=True)

        run_in_background(_rename, on_success=_on_success, on_error=_on_error)

    def _on_delete_category(self):
        if not self.current_category:
            return

        cat_id = self.current_category["id"]
        name = self.current_category["name"]

        reply = QMessageBox.question(
            self,
            "Potwierdzenie usunięcia",
            f"Czy na pewno chcesz usunąć kategorię '{name}' wraz z jej zawartością?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        def _delete():
            return self.api.delete_category(cat_id)

        def _on_success(_):
            self._show_wl_status(f"Kategoria '{name}' została usunięta.", is_error=False)
            self.load_watchlists()

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd usuwania kategorii: {err_msg}", is_error=True)

        run_in_background(_delete, on_success=_on_success, on_error=_on_error)

    def _on_add_ticker(self):
        ticker = self.input_ticker.text().strip().upper()
        if not ticker:
            self._show_wl_status("Wpisz symbol tickera.", is_error=True)
            return

        if not self.current_category:
            self._show_wl_status("Najpierw utwórz lub wybierz kategorię.", is_error=True)
            return

        cat_id = self.current_category["id"]
        self._show_wl_status(f"Weryfikacja i dodawanie '{ticker}'...", is_error=False)

        def _add():
            return self.api.add_ticker(cat_id, ticker)

        def _on_success(item):
            self.input_ticker.clear()
            self._show_wl_status(f"Dodano ticker '{item['ticker']}' do watchlisty.", is_error=False)
            self.load_watchlists(select_category_id=cat_id, select_ticker=item["ticker"])

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd dodawania tickera: {err_msg}", is_error=True)

        run_in_background(_add, on_success=_on_success, on_error=_on_error)

    def _on_quick_add_to_watchlist(self):
        ticker = self.combo_ticker.currentText().strip().upper()
        if not ticker:
            return
        if not self.current_category:
            self._show_wl_status("Najpierw wybierz kategorię po lewej stronie.", is_error=True)
            return

        cat_id = self.current_category["id"]
        self._show_wl_status(f"Dodawanie '{ticker}' do bieżącej kategorii...", is_error=False)

        def _add():
            return self.api.add_ticker(cat_id, ticker)

        def _on_success(item):
            self._show_wl_status(f"Dodano '{item['ticker']}' do '{self.current_category['name']}'.", is_error=False)
            self.load_watchlists(select_category_id=cat_id, select_ticker=item["ticker"])

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd: {err_msg}", is_error=True)

        run_in_background(_add, on_success=_on_success, on_error=_on_error)

    def _on_remove_ticker(self):
        current_item = self.list_tickers.currentItem()
        if not current_item or not self.current_category:
            self._show_wl_status("Wybierz ticker z listy do usunięcia.", is_error=True)
            return

        ticker = current_item.data(Qt.ItemDataRole.UserRole)
        cat_id = self.current_category["id"]

        def _remove():
            return self.api.remove_ticker(cat_id, ticker)

        def _on_success(_):
            self._show_wl_status(f"Usunięto '{ticker}' z watchlisty.", is_error=False)
            self.load_watchlists(select_category_id=cat_id)

        def _on_error(err_msg):
            self._show_wl_status(f"Błąd usuwania tickera: {err_msg}", is_error=True)

        run_in_background(_remove, on_success=_on_success, on_error=_on_error)

    def _on_ticker_item_clicked(self, item: QListWidgetItem):
        ticker = item.data(Qt.ItemDataRole.UserRole)
        if ticker:
            self.combo_ticker.setCurrentText(ticker)

    def _on_ticker_selection_changed(self, text: str):
        ticker = text.strip().upper()
        if ticker and ticker != self.current_ticker:
            self.current_ticker = ticker
            self.load_candles()
            self.fundamentals.set_ticker(ticker)
            self.scoring.set_ticker(ticker)
            self.technical.set_params(
                ticker,
                self.combo_interval.currentText(),
                self.combo_period.currentText(),
            )

    def _on_secondary_ticker_changed(self, text: str):
        ticker = text.strip().upper()
        if ticker and ticker != self.secondary_ticker:
            self.secondary_ticker = ticker
            if self.panel_secondary_chart.isVisible():
                self.load_secondary_candles()

    def _on_chart_params_changed(self, _):
        if self.current_ticker:
            self.load_candles()
            self.technical.set_params(
                self.current_ticker,
                self.combo_interval.currentText(),
                self.combo_period.currentText(),
            )
        if self.panel_secondary_chart.isVisible() and self.secondary_ticker:
            self.load_secondary_candles()

    def load_candles(self):
        ticker = self.combo_ticker.currentText().strip().upper()
        if not ticker:
            self.chart.show_message("Wybierz lub wpisz symbol tickera.")
            self.lbl_chart_status.setText("")
            return

        interval = self.combo_interval.currentText()
        period = self.combo_period.currentText()

        self.chart.clear_technical_data()
        self.chart.show_message(f"Pobieranie danych rynkowych dla {ticker} ({interval}, {period})...")
        self.lbl_chart_status.setText(f"Pobieranie świec dla {ticker}...")

        def _fetch_candles():
            return self.api.get_candles(ticker=ticker, interval=interval, period=period)

        def _on_candles_success(candle_series):
            if self.combo_ticker.currentText().strip().upper() != ticker:
                return
            count = candle_series.get("count", 0)
            self.chart.set_candle_data(candle_series)
            self.lbl_chart_status.setText(
                f"Pobrano {count} świec dla {ticker} (interwał: {interval}, okres: {period})."
            )

        def _on_candles_error(err_msg):
            self.chart.show_message(f"Nie udało się załadować danych dla {ticker}.\n{err_msg}")
            self.lbl_chart_status.setText(f"Błąd: {err_msg}")

        def _fetch_technical():
            return self.api.get_technical_analysis(ticker=ticker, interval=interval, period=period)

        def _on_technical_success(tech_data):
            if self.combo_ticker.currentText().strip().upper() != ticker:
                return
            self.chart.set_technical_data(tech_data)

        run_in_background(_fetch_candles, on_success=_on_candles_success, on_error=_on_candles_error)
        run_in_background(_fetch_technical, on_success=_on_technical_success, on_error=lambda _: None)

    def load_secondary_candles(self):
        ticker = self.combo_ticker_secondary.currentText().strip().upper()
        if not ticker:
            self.chart_secondary.show_message("Wybierz lub wpisz symbol tickera.")
            return

        interval = self.combo_interval.currentText()
        period = self.combo_period.currentText()

        self.chart_secondary.clear_technical_data()
        self.chart_secondary.show_message(
            f"Pobieranie danych rynkowych dla {ticker} ({interval}, {period})..."
        )

        def _fetch_candles():
            return self.api.get_candles(ticker=ticker, interval=interval, period=period)

        def _on_candles_success(candle_series):
            if self.combo_ticker_secondary.currentText().strip().upper() != ticker:
                return
            self.chart_secondary.set_candle_data(candle_series)

        def _on_candles_error(err_msg):
            self.chart_secondary.show_message(
                f"Nie udało się załadować danych dla {ticker}.\n{err_msg}"
            )

        def _fetch_technical():
            return self.api.get_technical_analysis(ticker=ticker, interval=interval, period=period)

        def _on_technical_success(tech_data):
            if self.combo_ticker_secondary.currentText().strip().upper() != ticker:
                return
            self.chart_secondary.set_technical_data(tech_data)

        run_in_background(_fetch_candles, on_success=_on_candles_success, on_error=_on_candles_error)
        run_in_background(_fetch_technical, on_success=_on_technical_success, on_error=lambda _: None)

    def _show_wl_status(self, text: str, is_error: bool = False):
        style = STATUS_ERROR_STYLE if is_error else STATUS_SUCCESS_STYLE
        self.lbl_wl_status.setStyleSheet(style)
        self.lbl_wl_status.setText(text)

    def _on_logout_clicked(self):
        reply = QMessageBox.question(
            self,
            "Wylogowanie",
            "Czy na pewno chcesz się wylogować?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.logout_requested.emit()