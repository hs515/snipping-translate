import logging

from PyQt6.QtCore import Qt, QRect, QTimer
from PyQt6.QtGui import QPainter, QColor, QFont
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger(__name__)

_BG_COLOR = QColor(0, 0, 0, 180)
_RADIUS = 6


class TranslationOverlay(QWidget):
    """Borderless, always-on-top widget that displays translated text.

    Appears over the original selection area with a semi-transparent dark
    background and white text.  A small '×' button dismisses it manually;
    it is also hidden programmatically when the hotkey is released.
    """

    def __init__(self, settings=None) -> None:
        super().__init__()
        self._settings = settings
        self._spinner_rotation = 0
        self._spinner_timer = QTimer()
        self._spinner_timer.timeout.connect(self._update_spinner)
        self._setup_ui()

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 10)
        layout.setSpacing(4)

        # ── Header row with close button ──────────────────────────────
        header = QHBoxLayout()
        header.addStretch()

        self._close_btn = QPushButton("×")
        self._close_btn.setFixedSize(22, 22)
        self._close_btn.setCursor(Qt.CursorShape.ArrowCursor)
        self._close_btn.setStyleSheet(
            """
            QPushButton {
                background: rgba(255, 255, 255, 60);
                color: white;
                border: none;
                border-radius: 11px;
                font-size: 15px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: rgba(220, 50, 50, 200);
            }
            """
        )
        self._close_btn.clicked.connect(self.hide)
        header.addWidget(self._close_btn)
        layout.addLayout(header)

        # ── Translation text ──────────────────────────────────────────
        self._label = QLabel()
        self._label.setWordWrap(True)
        self._label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self._label.setStyleSheet("QLabel { color: white; background: transparent; }")
        layout.addWidget(self._label)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def show_translation(self, text: str, rect: QRect, source_font_px: int = 0) -> None:
        """Display *text* positioned over *rect* (global screen coordinates)."""
        # Stop spinner if it was running
        self._spinner_timer.stop()
        
        self._label.setText(text)
        self._label.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)

        # Apply font from settings (with graceful fallback)
        font = QFont()
        if self._settings:
            font_name = self._settings.overlay_font
            if font_name:
                font.setFamily(font_name)

        # Prefer OCR-estimated source text height so translated text matches
        # the original in the vertical direction. Fall back to region-based sizing.
        if source_font_px > 0:
            strength = 100
            if self._settings:
                strength = self._settings.font_match_strength
            adjusted = round(source_font_px * (strength / 100.0))
            final_px = max(7, min(72, adjusted))
            font.setPixelSize(final_px)
            logger.info(
                "[TRACE] Overlay font sizing: source_font_px=%d strength=%d%% "
                "adjusted=%d final_px=%d (clamped 7-72)",
                source_font_px, strength, adjusted, final_px
            )
        else:
            fallback_px = max(10, rect.height() // 4)
            font.setPixelSize(fallback_px)
            logger.info(
                "[TRACE] Overlay font fallback: rect_height=%d fallback_px=%d (no OCR font data)",
                rect.height(), fallback_px
            )
        self._label.setFont(font)

        # Layout constants (must match _setup_ui margins/spacing)
        h_margins = 20   # 10 px left + 10 px right
        header_h  = 28   # close-button row height + spacing

        label_w = rect.width() - h_margins
        # heightForWidth respects the current font and word-wrap setting
        label_h = self._label.heightForWidth(label_w)
        if label_h < 0:          # widget doesn't support it (shouldn't happen for QLabel)
            label_h = self._label.sizeHint().height()

        v_margins = 16   # 6 px top + 10 px bottom
        needed_h  = header_h + label_h + v_margins
        final_h   = max(rect.height(), needed_h)

        # Fix the width to the selection; let height grow to fit content
        self.setFixedWidth(rect.width())
        self.setFixedHeight(final_h)
        self.move(rect.topLeft())
        self.show()
        self.raise_()
        logger.info(
            "[TRACE] Overlay display: position=%s size=%dx%d font_family=%s font_pixel_size=%d",
            rect.topLeft(), rect.width(), final_h, font.family(), font.pixelSize()
        )
        logger.debug(
            "Translation overlay at %s, size=%dx%d, font=%s source_font_px=%d strength=%s",
            rect.topLeft(), rect.width(), final_h, font.family(), source_font_px,
            (self._settings.font_match_strength if self._settings else 100),
        )

    def show_loading(self, rect: QRect) -> None:
        """Display a loading spinner positioned over *rect* (global screen coordinates)."""
        self._label.setText("⟳")
        
        font = QFont()
        if self._settings:
            font_name = self._settings.overlay_font
            if font_name:
                font.setFamily(font_name)
        font.setPixelSize(32)
        self._label.setFont(font)
        self._label.setAlignment(Qt.AlignmentFlag.AlignCenter | Qt.AlignmentFlag.AlignVCenter)

        # Show a minimal loading overlay
        h_margins = 20
        header_h = 28
        v_margins = 16
        
        self.setFixedWidth(rect.width())
        self.setFixedHeight(rect.height())
        self.move(rect.topLeft())
        self.show()
        self.raise_()
        
        logger.info("[TRACE] Loading overlay shown at %s", rect.topLeft())
        
        # Start spinner animation
        self._spinner_rotation = 0
        self._spinner_timer.start(50)  # Update every 50ms
    
    def _update_spinner(self) -> None:
        """Rotate the spinner character for visual feedback."""
        spinner_chars = ["⟲", "⟳"]
        self._spinner_rotation = (self._spinner_rotation + 1) % 20
        idx = (self._spinner_rotation // 10) % len(spinner_chars)
        self._label.setText(spinner_chars[idx])

    def hide(self) -> None:
        """Stop spinner animation when hiding."""
        self._spinner_timer.stop()
        super().hide()

    # ------------------------------------------------------------------
    # Painting — rounded semi-transparent background
    # ------------------------------------------------------------------

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setBrush(_BG_COLOR)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(self.rect(), _RADIUS, _RADIUS)
