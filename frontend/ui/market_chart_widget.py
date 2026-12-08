from datetime import datetime, timezone
import numpy as np

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QCheckBox,
    QComboBox,
    QLabel,
    QFrame,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator
import matplotlib

from ui.styles import COMBOBOX_STYLE


class MarketChartWidget(QWidget):

    BULL_COLOR = "#26A69A"
    BEAR_COLOR = "#EF5350"
    BG_OUTER = "#2B2D6E"
    BG_PLOT = "#1E2057"

    def __init__(self, parent=None):
        super().__init__(parent)

        matplotlib.rcParams["font.sans-serif"] = ["Inter", "Segoe UI", "DejaVu Sans"]
        matplotlib.rcParams["font.family"] = "sans-serif"

        self.dates: list[datetime] = []
        self.timestamps: list[int] = []
        self.x_idx = np.array([])
        self.prices = np.array([])
        self.opens = np.array([])
        self.highs = np.array([])
        self.lows = np.array([])
        self.volumes = np.array([])
        self.tech_by_ts: dict[int, dict] = {}

        self.ticker = ""
        self.interval = ""
        self.period = ""

        self._background = None
        self._last_idx = -1

        self.annotation = None
        self.vline_price = None
        self.vline_osc = None
        self.hline_price = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        # Pasek wyboru nakładek na wykres oraz dolnego oscylatora
        toolbar = QFrame()
        toolbar.setStyleSheet(
            f"background-color: {self.BG_PLOT}; border-radius: 6px; border: 1px solid #3949AB;"
        )
        tb_layout = QHBoxLayout(toolbar)
        tb_layout.setContentsMargins(12, 6, 12, 6)
        tb_layout.setSpacing(14)

        lbl_overlays = QLabel("Na wykresie:")
        lbl_overlays.setStyleSheet("color: #C5CAE9; font-size: 12px; font-weight: 600; border: none;")
        tb_layout.addWidget(lbl_overlays)

        checkbox_style = """
            QCheckBox {
                color: white;
                font-size: 12px;
                font-weight: 500;
                spacing: 6px;
                border: none;
            }
            QCheckBox::indicator {
                width: 15px;
                height: 15px;
                border-radius: 3px;
                border: 1px solid #7986CB;
                background: #283593;
            }
            QCheckBox::indicator:checked {
                background: #26A69A;
                border-color: #26A69A;
            }
        """

        self.chk_sma = QCheckBox("SMA (20/50/200)")
        self.chk_sma.setStyleSheet(checkbox_style)
        self.chk_sma.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_sma.toggled.connect(self._redraw_if_ready)
        tb_layout.addWidget(self.chk_sma)

        self.chk_ema = QCheckBox("EMA (12/26)")
        self.chk_ema.setStyleSheet(checkbox_style)
        self.chk_ema.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_ema.toggled.connect(self._redraw_if_ready)
        tb_layout.addWidget(self.chk_ema)

        self.chk_bb = QCheckBox("Bollinger Bands")
        self.chk_bb.setStyleSheet(checkbox_style)
        self.chk_bb.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chk_bb.toggled.connect(self._redraw_if_ready)
        tb_layout.addWidget(self.chk_bb)

        tb_layout.addStretch()

        lbl_osc = QLabel("Panel dolny:")
        lbl_osc.setStyleSheet("color: #C5CAE9; font-size: 12px; font-weight: 600; border: none;")
        tb_layout.addWidget(lbl_osc)

        self.combo_oscillator = QComboBox()
        self.combo_oscillator.setStyleSheet(COMBOBOX_STYLE)
        self.combo_oscillator.addItems([
            "RSI (14)",
            "MACD (12, 26, 9)",
            "Stochastic (14, 3, 3)",
            "ATR (14)",
            "OBV",
            "Brak (tylko świece)",
        ])
        self.combo_oscillator.setCurrentText("RSI (14)")
        self.combo_oscillator.currentTextChanged.connect(self._redraw_if_ready)
        tb_layout.addWidget(self.combo_oscillator)

        layout.addWidget(toolbar)

        self.figure = Figure(facecolor=self.BG_OUTER)
        self.canvas = FigureCanvas(self.figure)
        self.ax = self.figure.add_subplot(111)
        self.ax_osc = None

        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("draw_event", self._on_draw)

        layout.addWidget(self.canvas, stretch=1)

        self.show_message("Wybierz akcję z listy, aby wyświetlić wykres.")

    def _redraw_if_ready(self, *_):
        if len(self.prices) > 0:
            self._draw_chart()

    def clear_technical_data(self):
        self.tech_by_ts = {}

    def set_technical_data(self, tech_data: dict):
        series = tech_data.get("series", []) if tech_data else []
        self.tech_by_ts = {int(pt["timestamp"]): pt for pt in series if "timestamp" in pt}
        if len(self.prices) > 0:
            self._draw_chart()

    def _extract_series(self, field: str) -> np.ndarray:
        vals = []
        for ts in self.timestamps:
            pt = self.tech_by_ts.get(ts)
            raw = pt.get(field) if pt else None
            vals.append(float(raw) if raw is not None else np.nan)
        return np.array(vals, dtype=float)

    def show_message(self, text: str):
        self.figure.clear()
        self.ax = self.figure.add_subplot(111)
        self.ax_osc = None

        self.ax.set_facecolor(self.BG_PLOT)
        self.ax.set_xticks([])
        self.ax.set_yticks([])
        for spine in self.ax.spines.values():
            spine.set_visible(False)

        self.ax.text(
            0.5,
            0.5,
            text,
            color="#C5CAE9",
            fontsize=13,
            ha="center",
            va="center",
            transform=self.ax.transAxes,
        )

        self.dates = []
        self.timestamps = []
        self.x_idx = np.array([])
        self.prices = np.array([])
        self._background = None
        self._last_idx = -1
        self.annotation = None
        self.vline_price = None
        self.vline_osc = None
        self.hline_price = None

        self.figure.subplots_adjust(left=0.05, right=0.95, top=0.95, bottom=0.05)
        self.canvas.draw_idle()

    def set_candle_data(self, candle_series: dict):
        candles = candle_series.get("candles", [])
        if not candles:
            self.show_message("Brak danych świecowych dla wybranego zakresu.")
            return

        self.ticker = candle_series.get("ticker", "")
        self.interval = candle_series.get("interval", "1d")
        self.period = candle_series.get("period", "6mo")

        self.timestamps = [int(c["timestamp"]) for c in candles]
        self.dates = [
            datetime.fromtimestamp(ts, tz=timezone.utc).replace(tzinfo=None)
            for ts in self.timestamps
        ]
        n = len(candles)
        self.x_idx = np.arange(n, dtype=float)
        self.opens = np.array([c["open"] for c in candles], dtype=float)
        self.highs = np.array([c["high"] for c in candles], dtype=float)
        self.lows = np.array([c["low"] for c in candles], dtype=float)
        self.prices = np.array([c["close"] for c in candles], dtype=float)
        self.volumes = np.array([c["volume"] for c in candles], dtype=np.int64)

        self._draw_chart()

    def _format_x_tick(self, val, _pos=None) -> str:
        idx = int(round(val))
        if 0 <= idx < len(self.dates):
            dt = self.dates[idx]
            if self.interval in ("1m", "5m", "15m", "30m", "1h"):
                return dt.strftime("%d.%m %H:%M")
            return dt.strftime("%d.%m.%Y")
        return ""

    def _draw_chart(self):
        self.figure.clear()
        osc_mode = self.combo_oscillator.currentText()
        show_osc = osc_mode != "Brak (tylko świece)"

        if show_osc:
            gs = self.figure.add_gridspec(2, 1, height_ratios=[3.1, 1.25], hspace=0.08)
            self.ax = self.figure.add_subplot(gs[0])
            self.ax_osc = self.figure.add_subplot(gs[1], sharex=self.ax)
        else:
            self.ax = self.figure.add_subplot(111)
            self.ax_osc = None

        ax = self.ax
        ax_osc = self.ax_osc

        ax.set_facecolor(self.BG_PLOT)
        if ax_osc is not None:
            ax_osc.set_facecolor(self.BG_PLOT)

        n = len(self.x_idx)
        bullish = self.prices >= self.opens
        colors = np.where(bullish, self.BULL_COLOR, self.BEAR_COLOR)

        y_min_candidates = [float(self.lows.min())]
        y_max_candidates = [float(self.highs.max())]
        raw_price_range = max(y_max_candidates[0] - y_min_candidates[0], 0.01)

        # Knoty (High - Low)
        ax.vlines(
            self.x_idx,
            self.lows,
            self.highs,
            color=colors,
            linewidth=1.1,
            zorder=2,
        )

        # Korpusy świec (Open - Close)
        body_bottoms = np.minimum(self.opens, self.prices)
        raw_heights = np.abs(self.prices - self.opens)
        min_body_height = max(raw_price_range * 0.0025, 1e-6)
        body_heights = np.maximum(raw_heights, min_body_height)

        candle_width = 0.62 if n <= 160 else 0.72
        ax.bar(
            self.x_idx,
            body_heights,
            bottom=body_bottoms,
            width=candle_width,
            color=colors,
            edgecolor=colors,
            linewidth=0.6,
            zorder=3,
        )

        # --- Nakładki techniczne na wykresie świecowym ---
        has_legend = False

        if self.chk_sma.isChecked() and self.tech_by_ts:
            sma_specs = [
                ("sma_20", "SMA 20", "#FFD54F"),
                ("sma_50", "SMA 50", "#4FC3F7"),
                ("sma_200", "SMA 200", "#E040FB"),
            ]
            for field, label, color in sma_specs:
                arr = self._extract_series(field)
                if np.any(~np.isnan(arr)):
                    ax.plot(self.x_idx, arr, color=color, linewidth=1.3, label=label, zorder=4)
                    y_min_candidates.append(float(np.nanmin(arr)))
                    y_max_candidates.append(float(np.nanmax(arr)))
                    has_legend = True

        if self.chk_ema.isChecked() and self.tech_by_ts:
            ema_specs = [
                ("ema_12", "EMA 12", "#FF8A65"),
                ("ema_26", "EMA 26", "#81C784"),
            ]
            for field, label, color in ema_specs:
                arr = self._extract_series(field)
                if np.any(~np.isnan(arr)):
                    ax.plot(
                        self.x_idx,
                        arr,
                        color=color,
                        linewidth=1.3,
                        linestyle="--",
                        label=label,
                        zorder=4,
                    )
                    y_min_candidates.append(float(np.nanmin(arr)))
                    y_max_candidates.append(float(np.nanmax(arr)))
                    has_legend = True

        if self.chk_bb.isChecked() and self.tech_by_ts:
            bb_u = self._extract_series("bb_upper")
            bb_m = self._extract_series("bb_middle")
            bb_l = self._extract_series("bb_lower")
            if np.any(~np.isnan(bb_u)) and np.any(~np.isnan(bb_l)):
                ax.plot(self.x_idx, bb_u, color="#90CAF9", linewidth=1.0, alpha=0.85, label="BB (20, 2)", zorder=4)
                ax.plot(self.x_idx, bb_m, color="#90CAF9", linewidth=0.9, linestyle=":", alpha=0.75, zorder=4)
                ax.plot(self.x_idx, bb_l, color="#90CAF9", linewidth=1.0, alpha=0.85, zorder=4)
                ax.fill_between(self.x_idx, bb_l, bb_u, color="#90CAF9", alpha=0.08, zorder=1)
                y_min_candidates.append(float(np.nanmin(bb_l)))
                y_max_candidates.append(float(np.nanmax(bb_u)))
                has_legend = True

        if has_legend:
            leg = ax.legend(
                loc="upper left",
                frameon=True,
                facecolor="#283593",
                edgecolor="#5C6BC0",
                fontsize=8,
                ncol=4,
            )
            for txt in leg.get_texts():
                txt.set_color("white")

        price_min = min(y_min_candidates)
        price_max = max(y_max_candidates)
        price_range = max(price_max - price_min, 0.01)
        padding = price_range * 0.10
        ax.set_ylim(price_min - padding, price_max + padding)
        ax.set_xlim(-1.0, max(float(n), 1.0))

        # --- Dolny wykres wskaźnika technicznego (zamiast wolumenu) ---
        if ax_osc is not None:
            self._draw_oscillator_subplot(ax_osc, osc_mode, candle_width)

        # Tytuł i opisy osi
        last_close = self.prices[-1]
        first_open = self.opens[0]
        change_pct = ((last_close - first_open) / first_open * 100.0) if first_open else 0.0
        sign = "+" if change_pct >= 0 else ""

        ax.set_title(
            f"{self.ticker} – Wykres świecowy ({self.interval}, {self.period})   "
            f"|   Ostatnia: {last_close:,.2f} ({sign}{change_pct:.2f}%)",
            color="white",
            fontsize=13,
            fontweight="bold",
            pad=10,
        )
        ax.set_ylabel("Cena", color="white", fontsize=10)

        bottom_ax = ax_osc if ax_osc is not None else ax
        bottom_ax.set_xlabel("Data / Czas", color="white", fontsize=10)
        bottom_ax.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
        bottom_ax.xaxis.set_major_formatter(FuncFormatter(self._format_x_tick))
        if ax_osc is not None:
            ax.tick_params(labelbottom=False)

        axes_to_style = (ax, ax_osc) if ax_osc is not None else (ax,)
        for axis in axes_to_style:
            axis.tick_params(colors="white", labelsize=9)
            axis.spines["bottom"].set_color("#5C6BC0")
            axis.spines["left"].set_color("#5C6BC0")
            axis.spines["top"].set_visible(False)
            axis.spines["right"].set_visible(False)
            axis.grid(color="white", alpha=0.08, linestyle="-")

        # Celownik (crosshair) + dymek
        self.annotation = ax.annotate(
            "",
            xy=(0, 0),
            xytext=(16, 16),
            textcoords="offset points",
            fontsize=9,
            color="white",
            bbox=dict(boxstyle="round,pad=0.5", fc="#283593", ec="#9FA8DA", alpha=0.96),
            arrowprops=dict(arrowstyle="->", color="#9FA8DA", lw=1.0),
            zorder=10,
        )
        self.annotation.set_visible(False)

        self.vline_price = ax.axvline(
            x=0, color="white", linewidth=0.8, alpha=0.55, linestyle="--", visible=False, zorder=5
        )
        self.vline_osc = (
            ax_osc.axvline(
                x=0, color="white", linewidth=0.8, alpha=0.55, linestyle="--", visible=False, zorder=5
            )
            if ax_osc is not None
            else None
        )
        self.hline_price = ax.axhline(
            y=self.prices[0], color="white", linewidth=0.8, alpha=0.45, linestyle="--", visible=False, zorder=5
        )

        self.figure.subplots_adjust(left=0.08, right=0.97, top=0.92, bottom=0.10, hspace=0.08)

        self._last_idx = -1
        self.canvas.draw()
        self._background = self.canvas.copy_from_bbox(self.figure.bbox)

    def _draw_oscillator_subplot(self, ax_osc, mode: str, bar_width: float):
        if not self.tech_by_ts:
            ax_osc.text(
                0.5,
                0.5,
                "Ładowanie wskaźników technicznych...",
                color="#C5CAE9",
                fontsize=10,
                ha="center",
                va="center",
                transform=ax_osc.transAxes,
            )
            ax_osc.set_ylabel(mode.split(" ")[0], color="white", fontsize=9)
            return

        if mode == "RSI (14)":
            rsi = self._extract_series("rsi_14")
            ax_osc.plot(self.x_idx, rsi, color="#CE93D8", linewidth=1.4, label="RSI (14)", zorder=3)
            ax_osc.axhline(70, color=self.BEAR_COLOR, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_osc.axhline(50, color="white", linestyle=":", linewidth=0.7, alpha=0.3)
            ax_osc.axhline(30, color=self.BULL_COLOR, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_osc.axhspan(30, 70, color="#9FA8DA", alpha=0.05)
            ax_osc.set_ylim(0, 100)
            ax_osc.set_yticks([30, 50, 70])
            ax_osc.set_ylabel("RSI (14)", color="white", fontsize=9)

        elif mode == "MACD (12, 26, 9)":
            macd_line = self._extract_series("macd_line")
            macd_sig = self._extract_series("macd_signal")
            macd_hist = self._extract_series("macd_histogram")

            hist_colors = np.where(
                np.nan_to_num(macd_hist, nan=0.0) >= 0,
                self.BULL_COLOR,
                self.BEAR_COLOR,
            )
            ax_osc.bar(self.x_idx, macd_hist, width=bar_width, color=hist_colors, alpha=0.75, zorder=2)
            ax_osc.axhline(0, color="white", linewidth=0.7, alpha=0.3)
            ax_osc.plot(self.x_idx, macd_line, color="#448AFF", linewidth=1.35, label="MACD", zorder=3)
            ax_osc.plot(self.x_idx, macd_sig, color="#FF9800", linewidth=1.35, label="Signal", zorder=4)
            ax_osc.set_ylabel("MACD", color="white", fontsize=9)
            leg = ax_osc.legend(
                loc="upper left",
                frameon=True,
                facecolor="#283593",
                edgecolor="#5C6BC0",
                fontsize=7.5,
                ncol=2,
            )
            for txt in leg.get_texts():
                txt.set_color("white")

        elif mode == "Stochastic (14, 3, 3)":
            k_line = self._extract_series("stoch_k")
            d_line = self._extract_series("stoch_d")
            ax_osc.plot(self.x_idx, k_line, color="#4FC3F7", linewidth=1.35, label="%K", zorder=3)
            ax_osc.plot(self.x_idx, d_line, color="#FF9800", linewidth=1.35, label="%D", zorder=4)
            ax_osc.axhline(80, color=self.BEAR_COLOR, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_osc.axhline(20, color=self.BULL_COLOR, linestyle="--", linewidth=0.9, alpha=0.7)
            ax_osc.set_ylim(0, 100)
            ax_osc.set_yticks([20, 50, 80])
            ax_osc.set_ylabel("Stoch", color="white", fontsize=9)
            leg = ax_osc.legend(
                loc="upper left",
                frameon=True,
                facecolor="#283593",
                edgecolor="#5C6BC0",
                fontsize=7.5,
                ncol=2,
            )
            for txt in leg.get_texts():
                txt.set_color("white")

        elif mode == "ATR (14)":
            atr = self._extract_series("atr_14")
            ax_osc.plot(self.x_idx, atr, color="#FFB74D", linewidth=1.4, zorder=3)
            ax_osc.set_ylabel("ATR (14)", color="white", fontsize=9)
            ax_osc.yaxis.set_major_locator(MaxNLocator(nbins=3))

        elif mode == "OBV":
            obv = self._extract_series("obv")
            ax_osc.plot(self.x_idx, obv, color="#80CBC4", linewidth=1.4, zorder=3)
            ax_osc.set_ylabel("OBV", color="white", fontsize=9)
            ax_osc.yaxis.set_major_locator(MaxNLocator(nbins=3))
            ax_osc.yaxis.set_major_formatter(
                FuncFormatter(
                    lambda v, _: (
                        f"{v / 1_000_000:.1f}M"
                        if abs(v) >= 1_000_000
                        else (f"{v / 1_000:.0f}K" if abs(v) >= 1_000 else f"{int(v)}")
                    )
                )
            )

    def _on_draw(self, _event):
        if len(self.prices) > 0:
            self._background = self.canvas.copy_from_bbox(self.figure.bbox)

    def _hide_crosshair(self):
        if self.annotation is not None and self.annotation.get_visible():
            self.annotation.set_visible(False)
            self.vline_price.set_visible(False)
            if self.vline_osc is not None:
                self.vline_osc.set_visible(False)
            self.hline_price.set_visible(False)
            self._restore_and_blit()

    def _format_oscillator_tooltip(self, ts: int) -> str:
        pt = self.tech_by_ts.get(ts)
        if not pt:
            return ""
        mode = self.combo_oscillator.currentText()
        if mode == "RSI (14)" and pt.get("rsi_14") is not None:
            return f"\nRSI (14): {pt['rsi_14']:.2f}"
        if mode == "MACD (12, 26, 9)" and pt.get("macd_line") is not None:
            sig = pt.get("macd_signal")
            hist = pt.get("macd_histogram")
            sig_s = f"{sig:.2f}" if sig is not None else "—"
            hist_s = f"{hist:+.2f}" if hist is not None else "—"
            return f"\nMACD: {pt['macd_line']:.2f} | Sig: {sig_s} | Hist: {hist_s}"
        if mode == "Stochastic (14, 3, 3)" and pt.get("stoch_k") is not None:
            d_val = pt.get("stoch_d")
            d_s = f"{d_val:.2f}" if d_val is not None else "—"
            return f"\nStoch %K: {pt['stoch_k']:.2f} | %D: {d_s}"
        if mode == "ATR (14)" and pt.get("atr_14") is not None:
            return f"\nATR (14): {pt['atr_14']:.2f}"
        if mode == "OBV" and pt.get("obv") is not None:
            return f"\nOBV: {int(pt['obv']):,}"
        return ""

    def _on_mouse_move(self, event):
        valid_axes = (self.ax, self.ax_osc) if self.ax_osc is not None else (self.ax,)
        if (
            len(self.prices) == 0
            or event.inaxes not in valid_axes
            or event.xdata is None
            or self._background is None
            or self.annotation is None
        ):
            self._hide_crosshair()
            return

        n = len(self.x_idx)
        idx = int(np.clip(round(event.xdata), 0, n - 1))
        if idx == self._last_idx:
            return
        self._last_idx = idx

        date_val = self.dates[idx]
        open_val = self.opens[idx]
        high_val = self.highs[idx]
        low_val = self.lows[idx]
        close_val = self.prices[idx]
        ts = self.timestamps[idx]

        x_pos = self.x_idx[idx]
        self.annotation.xy = (x_pos, close_val)

        x_offset = -16 if idx >= int(n * 0.65) else 16
        ha_align = "right" if idx >= int(n * 0.65) else "left"

        y_min, y_max = self.ax.get_ylim()
        is_upper_half = close_val > (y_min + y_max) / 2.0
        y_offset = -16 if is_upper_half else 16
        va_align = "top" if is_upper_half else "bottom"

        self.annotation.set_position((x_offset, y_offset))
        self.annotation.set_ha(ha_align)
        self.annotation.set_va(va_align)

        time_str = (
            date_val.strftime("%d.%m.%Y %H:%M")
            if self.interval in ("1m", "5m", "15m", "30m", "1h")
            else date_val.strftime("%d.%m.%Y")
        )

        candle_diff = close_val - open_val
        candle_pct = (candle_diff / open_val * 100.0) if open_val else 0.0
        diff_sign = "+" if candle_diff >= 0 else ""
        osc_line = self._format_oscillator_tooltip(ts)

        text = (
            f"{self.ticker}  ({time_str})\n"
            f"O: {open_val:,.2f}   H: {high_val:,.2f}\n"
            f"L: {low_val:,.2f}   C: {close_val:,.2f} ({diff_sign}{candle_pct:.2f}%)"
            f"{osc_line}"
        )
        self.annotation.set_text(text)
        self.annotation.set_visible(True)

        self.vline_price.set_xdata([x_pos])
        self.vline_price.set_visible(True)
        if self.vline_osc is not None:
            self.vline_osc.set_xdata([x_pos])
            self.vline_osc.set_visible(True)
        self.hline_price.set_ydata([close_val])
        self.hline_price.set_visible(True)

        self._restore_and_blit()

    def _restore_and_blit(self):
        if self._background is None or self.annotation is None:
            return
        self.canvas.restore_region(self._background)
        self.ax.draw_artist(self.vline_price)
        self.ax.draw_artist(self.hline_price)
        if self.ax_osc is not None and self.vline_osc is not None:
            self.ax_osc.draw_artist(self.vline_osc)
        self.ax.draw_artist(self.annotation)
        self.canvas.blit(self.figure.bbox)