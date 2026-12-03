from datetime import datetime, timezone
import numpy as np

from PySide6.QtWidgets import QWidget, QVBoxLayout
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter, MaxNLocator
import matplotlib


class MarketChartWidget(QWidget):

    BULL_COLOR = "#26A69A"
    BEAR_COLOR = "#EF5350"
    BG_OUTER = "#2B2D6E"
    BG_PLOT = "#1E2057"

    def __init__(self, parent=None):
        super().__init__(parent)

        matplotlib.rcParams["font.sans-serif"] = ["Inter", "Segoe UI", "DejaVu Sans"]
        matplotlib.rcParams["font.family"] = "sans-serif"

        self.figure = Figure(facecolor=self.BG_OUTER)
        self.canvas = FigureCanvas(self.figure)
        self.ax = self.figure.add_subplot(111)
        self.ax_vol = None

        self.dates: list[datetime] = []
        self.x_idx = np.array([])
        self.prices = np.array([])
        self.opens = np.array([])
        self.highs = np.array([])
        self.lows = np.array([])
        self.volumes = np.array([])
        self.ticker = ""
        self.interval = ""
        self.period = ""

        self._background = None
        self._last_idx = -1

        self.annotation = None
        self.vline_price = None
        self.vline_vol = None
        self.hline_price = None

        self.canvas.mpl_connect("motion_notify_event", self._on_mouse_move)
        self.canvas.mpl_connect("draw_event", self._on_draw)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.canvas)

        self.show_message("Wybierz akcję z listy, aby wyświetlić wykres.")

    def show_message(self, text: str):
        self.figure.clear()
        self.ax = self.figure.add_subplot(111)
        self.ax_vol = None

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
        self.x_idx = np.array([])
        self.prices = np.array([])
        self._background = None
        self._last_idx = -1
        self.annotation = None
        self.vline_price = None
        self.vline_vol = None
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

        self.dates = [
            datetime.fromtimestamp(c["timestamp"], tz=timezone.utc).replace(tzinfo=None)
            for c in candles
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
        gs = self.figure.add_gridspec(2, 1, height_ratios=[3.6, 1.0], hspace=0.08)
        self.ax = self.figure.add_subplot(gs[0])
        self.ax_vol = self.figure.add_subplot(gs[1], sharex=self.ax)

        ax = self.ax
        ax_vol = self.ax_vol

        ax.set_facecolor(self.BG_PLOT)
        ax_vol.set_facecolor(self.BG_PLOT)

        n = len(self.x_idx)
        bullish = self.prices >= self.opens
        colors = np.where(bullish, self.BULL_COLOR, self.BEAR_COLOR)

        price_min = float(self.lows.min())
        price_max = float(self.highs.max())
        price_range = max(price_max - price_min, 0.01)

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
        min_body_height = max(price_range * 0.0025, 1e-6)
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

        # Zakres osi Y dla ceny
        padding = price_range * 0.12
        ax.set_ylim(price_min - padding, price_max + padding)
        ax.set_xlim(-1.0, max(float(n), 1.0))

        # Słupki wolumenu
        ax_vol.bar(
            self.x_idx,
            self.volumes,
            width=candle_width,
            color=colors,
            alpha=0.75,
            zorder=2,
        )
        max_vol = float(self.volumes.max()) if len(self.volumes) > 0 else 0.0
        ax_vol.set_ylim(0, max(max_vol * 1.25, 1.0))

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
            pad=12,
        )
        ax.set_ylabel("Cena", color="white", fontsize=10)
        ax_vol.set_ylabel("Wolumen", color="white", fontsize=9)
        ax_vol.set_xlabel("Data / Czas", color="white", fontsize=10)

        # Formatowanie osi X (bez luk weekendowych i nocnych)
        ax_vol.xaxis.set_major_locator(MaxNLocator(nbins=8, integer=True))
        ax_vol.xaxis.set_major_formatter(FuncFormatter(self._format_x_tick))
        ax.tick_params(labelbottom=False)

        # Stylizacja osi i siatki
        for axis in (ax, ax_vol):
            axis.tick_params(colors="white", labelsize=9)
            axis.spines["bottom"].set_color("#5C6BC0")
            axis.spines["left"].set_color("#5C6BC0")
            axis.spines["top"].set_visible(False)
            axis.spines["right"].set_visible(False)
            axis.grid(color="white", alpha=0.08, linestyle="-")

        # Formatowanie dużych liczb wolumenu (np. 1.5M, 250K)
        ax_vol.yaxis.set_major_locator(MaxNLocator(nbins=3))
        ax_vol.yaxis.set_major_formatter(
            FuncFormatter(
                lambda v, _: (
                    f"{v / 1_000_000:.1f}M"
                    if v >= 1_000_000
                    else (f"{v / 1_000:.0f}K" if v >= 1_000 else f"{int(v)}")
                )
            )
        )

        # Elementy interaktywnego celownika (crosshair + tooltip)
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
        self.vline_vol = ax_vol.axvline(
            x=0, color="white", linewidth=0.8, alpha=0.55, linestyle="--", visible=False, zorder=5
        )
        self.hline_price = ax.axhline(
            y=self.prices[0], color="white", linewidth=0.8, alpha=0.45, linestyle="--", visible=False, zorder=5
        )

        self.figure.subplots_adjust(left=0.08, right=0.97, top=0.91, bottom=0.11, hspace=0.08)

        self._last_idx = -1
        self.canvas.draw()
        self._background = self.canvas.copy_from_bbox(self.figure.bbox)

    def _on_draw(self, _event):
        if len(self.prices) > 0:
            self._background = self.canvas.copy_from_bbox(self.figure.bbox)

    def _hide_crosshair(self):
        if self.annotation is not None and self.annotation.get_visible():
            self.annotation.set_visible(False)
            self.vline_price.set_visible(False)
            if self.vline_vol is not None:
                self.vline_vol.set_visible(False)
            self.hline_price.set_visible(False)
            self._restore_and_blit()

    def _on_mouse_move(self, event):
        if (
            len(self.prices) == 0
            or event.inaxes not in (self.ax, self.ax_vol)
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
        vol_val = self.volumes[idx]

        x_pos = self.x_idx[idx]
        self.annotation.xy = (x_pos, close_val)

        # Automatyczne dopasowanie pozycji dymka względem krawędzi wykresu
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

        text = (
            f"{self.ticker}  ({time_str})\n"
            f"O: {open_val:,.2f}   H: {high_val:,.2f}\n"
            f"L: {low_val:,.2f}   C: {close_val:,.2f} ({diff_sign}{candle_pct:.2f}%)\n"
            f"Wolumen: {vol_val:,}"
        )
        self.annotation.set_text(text)
        self.annotation.set_visible(True)

        self.vline_price.set_xdata([x_pos])
        self.vline_price.set_visible(True)
        if self.vline_vol is not None:
            self.vline_vol.set_xdata([x_pos])
            self.vline_vol.set_visible(True)
        self.hline_price.set_ydata([close_val])
        self.hline_price.set_visible(True)

        self._restore_and_blit()

    def _restore_and_blit(self):
        if self._background is None or self.annotation is None:
            return
        self.canvas.restore_region(self._background)
        self.ax.draw_artist(self.vline_price)
        self.ax.draw_artist(self.hline_price)
        if self.ax_vol is not None and self.vline_vol is not None:
            self.ax_vol.draw_artist(self.vline_vol)
        self.ax.draw_artist(self.annotation)
        self.canvas.blit(self.figure.bbox)