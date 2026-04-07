import logging
import threading
from pathlib import Path

import pystray
from PIL import Image, ImageDraw
from PyQt6.QtCore import QObject, pyqtSignal

logger = logging.getLogger(__name__)


def _build_default_icon() -> Image.Image:
    """Generate a crisp snipping-themed icon when *assets/icon.png* is absent."""
    canvas = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # Rounded blue badge background with subtle vertical gradient.
    for y in range(8, 56):
        t = (y - 8) / 48.0
        r = int(38 + 20 * (1.0 - t))
        g = int(116 + 30 * (1.0 - t))
        b = int(205 + 22 * (1.0 - t))
        draw.line([(8, y), (56, y)], fill=(r, g, b, 255), width=1)
    draw.rounded_rectangle([8, 8, 56, 56], radius=12, outline=(230, 240, 255, 180), width=2)

    # Crop-corner marks (snipping visual language).
    white = (250, 252, 255, 255)
    w = 4
    draw.line([(18, 22), (18, 16)], fill=white, width=w)
    draw.line([(18, 16), (24, 16)], fill=white, width=w)
    draw.line([(46, 42), (46, 48)], fill=white, width=w)
    draw.line([(46, 48), (40, 48)], fill=white, width=w)

    # Scissors glyph in center.
    draw.ellipse([23, 30, 30, 37], outline=white, width=3)
    draw.ellipse([31, 30, 38, 37], outline=white, width=3)
    draw.line([(28, 34), (42, 22)], fill=white, width=3)
    draw.line([(34, 34), (44, 44)], fill=white, width=3)

    # Tiny sparkle accent for "translate" polish.
    accent = (140, 255, 220, 255)
    draw.line([(42, 14), (42, 20)], fill=accent, width=2)
    draw.line([(39, 17), (45, 17)], fill=accent, width=2)

    return canvas.resize((32, 32), Image.Resampling.LANCZOS)


class TrayIcon(QObject):
    """Wraps a :class:`pystray.Icon` and exposes Qt signals for menu actions.

    The pystray event loop runs in a dedicated daemon thread so it does not
    block the Qt main thread.  Menu callbacks emit Qt signals, which are
    forwarded to the main thread via PyQt6's queued connection mechanism.
    """

    open_settings_requested = pyqtSignal()
    exit_requested = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._icon: object | None = None
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def start(self) -> None:
        icon_path = Path(__file__).parents[2] / "assets" / "icon.png"
        image = Image.open(icon_path) if icon_path.exists() else _build_default_icon()

        menu = pystray.Menu(
            pystray.MenuItem("Open Settings", self._on_open_settings),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self._on_exit),
        )
        self._icon = pystray.Icon(
            "SnippingTranslate",
            image,
            "Snipping Translate",
            menu,
        )
        self._thread = threading.Thread(target=self._icon.run, daemon=True, name="pystray")
        self._thread.start()
        logger.info("System tray icon started")

    def stop(self) -> None:
        if self._icon:
            self._icon.stop()
            self._icon = None
        logger.info("System tray icon stopped")

    # ------------------------------------------------------------------
    # pystray callbacks (run in pystray's thread)
    # ------------------------------------------------------------------

    def _on_open_settings(self, icon, item) -> None:
        self.open_settings_requested.emit()

    def _on_exit(self, icon, item) -> None:
        self.exit_requested.emit()
