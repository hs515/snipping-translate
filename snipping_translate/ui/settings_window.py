import logging
import sys
from math import cos, pi, sin
from pathlib import Path

from PyQt6.QtCore import Qt, QPointF, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from snipping_translate.core.settings_manager import SettingsManager
from snipping_translate.core.translation_service import TranslationService

logger = logging.getLogger(__name__)

# (display label, BCP-47 / ISO 639-1 code for deep-translator)
_LANGUAGES = [
    ("English", "en"),
    ("Simplified Chinese", "zh-CN"),
    ("Traditional Chinese", "zh-TW"),
    ("Japanese", "ja"),
    ("Korean", "ko"),
    ("French", "fr"),
    ("German", "de"),
    ("Spanish", "es"),
    ("Portuguese", "pt"),
    ("Russian", "ru"),
    ("Arabic", "ar"),
    ("Italian", "it"),
]

# (display label, Tesseract lang code)
_OCR_LANGUAGES = [
    ("English", "eng"),
    ("Simplified Chinese", "chi_sim"),
    ("Traditional Chinese", "chi_tra"),
    ("Japanese", "jpn"),
    ("Korean", "kor"),
    ("French", "fra"),
    ("German", "deu"),
    ("Spanish", "spa"),
    ("Portuguese", "por"),
    ("Russian", "rus"),
    ("Arabic", "ara"),
    ("Italian", "ita"),
]

_TRANSLATION_BACKENDS = [
    ("Argos (Local / Offline)", "argos"),
    ("Google (Online)", "google"),
]

_OVERLAY_FONTS = [
    ("Microsoft YaHei", "Microsoft YaHei"),
    ("SimHei", "SimHei"),
    ("Noto Sans CJK SC", "Noto Sans CJK SC"),
    ("PingFang SC (macOS)", "PingFang SC"),
    ("System Default", ""),
]

_FONT_MATCH_STRENGTHS = [
    ("80% (Smaller)", 80),
    ("100% (Default)", 100),
    ("120% (Larger)", 120),
    ("150% (Much Larger)", 150),
    ("200% (2x)", 200),
]


def _make_settings_gear_icon() -> QIcon:
    """Create a small gear icon for the settings window title bar."""
    size = 24
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    center = QPointF(size / 2, size / 2)
    color = QColor(90, 90, 90)

    # Gear teeth
    teeth_pen = QPen(color, 2)
    painter.setPen(teeth_pen)
    for i in range(8):
        angle = i * (pi / 4)
        inner = QPointF(center.x() + cos(angle) * 6.0, center.y() + sin(angle) * 6.0)
        outer = QPointF(center.x() + cos(angle) * 9.0, center.y() + sin(angle) * 9.0)
        painter.drawLine(inner, outer)

    # Gear body + center hole
    painter.setPen(QPen(color, 2))
    painter.setBrush(QColor(240, 240, 240))
    painter.drawEllipse(center, 5.5, 5.5)
    painter.setBrush(QColor(255, 255, 255))
    painter.drawEllipse(center, 2.0, 2.0)

    painter.end()
    return QIcon(pixmap)


def _get_app_icon_pixmap(size: int = 72) -> QPixmap:
    """Load the app icon from assets or fallback to the programmatic logo."""
    icon_path = Path(__file__).parents[2] / "assets" / "icon.png"
    if icon_path.exists():
        pixmap = QPixmap(str(icon_path))
        if not pixmap.isNull():
            return pixmap.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    return _make_app_logo_pixmap(size)

def _make_app_logo_pixmap(size: int = 72) -> QPixmap:
    """Create a larger app logo for the settings window body."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(0, 0, 0, 0))

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    # Rounded blue badge background.
    painter.setPen(QPen(QColor(230, 240, 255, 190), max(1, size // 32)))
    painter.setBrush(QColor(56, 132, 222))
    margin = max(3, size // 10)
    rect = pixmap.rect().adjusted(margin, margin, -margin, -margin)
    painter.drawRoundedRect(rect, size * 0.22, size * 0.22)

    # Crop corner marks.
    mark_pen = QPen(QColor(250, 252, 255), max(2, size // 14))
    painter.setPen(mark_pen)
    cx, cy = size / 2, size / 2
    painter.drawLine(QPointF(cx - size * 0.24, cy - size * 0.10), QPointF(cx - size * 0.24, cy - size * 0.23))
    painter.drawLine(QPointF(cx - size * 0.24, cy - size * 0.23), QPointF(cx - size * 0.11, cy - size * 0.23))
    painter.drawLine(QPointF(cx + size * 0.24, cy + size * 0.10), QPointF(cx + size * 0.24, cy + size * 0.23))
    painter.drawLine(QPointF(cx + size * 0.24, cy + size * 0.23), QPointF(cx + size * 0.11, cy + size * 0.23))

    # Translation glyph ("文" and "A").
    painter.save()
    painter.translate(cx, cy)

    glyph_pen = QPen(
        QColor(255, 255, 255), 
        max(2.0, size * 0.05), 
        Qt.PenStyle.SolidLine, 
        Qt.PenCapStyle.RoundCap, 
        Qt.PenJoinStyle.RoundJoin
    )
    painter.setPen(glyph_pen)

    # Draw "文" (top-left)
    w_cx, w_cy = -size * 0.10, -size * 0.10
    # Top vertical dot/stroke
    painter.drawLine(QPointF(w_cx, w_cy - size * 0.11), QPointF(w_cx, w_cy - size * 0.05))
    # Horizontal stroke
    painter.drawLine(QPointF(w_cx - size * 0.14, w_cy - size * 0.05), QPointF(w_cx + size * 0.14, w_cy - size * 0.05))
    # Left sweeping stroke
    painter.drawLine(QPointF(w_cx, w_cy - size * 0.05), QPointF(w_cx - size * 0.12, w_cy + size * 0.13))
    # Right sweeping stroke
    painter.drawLine(QPointF(w_cx - size * 0.04, w_cy), QPointF(w_cx + size * 0.12, w_cy + size * 0.13))

    # Draw "A" (bottom-right)
    a_cx, a_cy = size * 0.12, size * 0.12
    # Apex to bottom-left
    painter.drawLine(QPointF(a_cx, a_cy - size * 0.11), QPointF(a_cx - size * 0.09, a_cy + size * 0.13))
    # Apex to bottom-right
    painter.drawLine(QPointF(a_cx, a_cy - size * 0.11), QPointF(a_cx + size * 0.09, a_cy + size * 0.13))
    # Crossbar
    painter.drawLine(QPointF(a_cx - size * 0.045, a_cy + size * 0.03), QPointF(a_cx + size * 0.045, a_cy + size * 0.03))

    painter.restore()

    painter.end()
    return pixmap


class SettingsWindow(QDialog):
    """Modeless settings dialog opened from the system-tray menu."""

    settings_saved = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._settings = SettingsManager()
        self._setup_ui()
        self._load_values()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _setup_ui(self) -> None:
        self.setWindowTitle("Snipping Translate — Settings")
        
        # Use the new app icon if available, otherwise the programmatic gear for the window title
        icon_path = Path(__file__).parents[2] / "assets" / "icon.png"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        else:
            self.setWindowIcon(_make_settings_gear_icon())
            
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(16)

        # App branding header (large icon + title).
        branding = QHBoxLayout()
        self._app_logo = QLabel()
        self._app_logo.setPixmap(_get_app_icon_pixmap(72))
        self._app_logo.setFixedSize(72, 72)
        self._app_logo.setScaledContents(True)

        app_title = QLabel("Snipping Translate")
        app_title.setStyleSheet("QLabel { font-size: 20px; font-weight: 600; }")
        branding.addWidget(self._app_logo)
        branding.addWidget(app_title)
        branding.addStretch()
        root.addLayout(branding)

        form = QFormLayout()
        form.setSpacing(10)

        # Target translation language
        self._target_lang_combo = QComboBox()
        for label, code in _LANGUAGES:
            self._target_lang_combo.addItem(label, code)
        form.addRow("Target Language:", self._target_lang_combo)

        # OCR source language
        self._ocr_lang_combo = QComboBox()
        for label, code in _OCR_LANGUAGES:
            self._ocr_lang_combo.addItem(label, code)
        ocr_label = QLabel("OCR Language:")
        ocr_label.setToolTip(
            "The language of text you will be capturing.\n"
            "Tesseract language packs must be installed separately."
        )
        form.addRow(ocr_label, self._ocr_lang_combo)

        # Translation backend
        self._backend_combo = QComboBox()
        for label, code in _TRANSLATION_BACKENDS:
            self._backend_combo.addItem(label, code)
        backend_label = QLabel("Translation Backend:")
        backend_label.setToolTip(
            "Argos runs locally and works offline once language models are installed.\n"
            "Google requires internet access."
        )
        form.addRow(backend_label, self._backend_combo)

        # Argos strict offline enforcement toggle
        self._argos_strict_offline_check = QCheckBox("Enforce strict offline for Argos")
        self._argos_strict_offline_check.setToolTip(
            "When enabled, Argos runs with no runtime network access and uses "
            "a local rule-based sentence splitter."
        )
        form.addRow("Argos Mode:", self._argos_strict_offline_check)

        # Argos diagnostics
        diag_row = QHBoxLayout()
        diag_btn = QPushButton("Run Argos Diagnostics")
        diag_btn.clicked.connect(self._run_argos_diagnostics)
        diag_row.addWidget(diag_btn)
        diag_row.addStretch()
        form.addRow("Diagnostics:", diag_row)

        # Overlay display font
        self._overlay_font_combo = QComboBox()
        for label, code in _OVERLAY_FONTS:
            self._overlay_font_combo.addItem(label, code)
        font_label = QLabel("Overlay Font:")
        font_label.setToolTip(
            "Font used to display translated text overlay.\n"
            "Choose a CJK-friendly font for better Chinese/Japanese/Korean rendering."
        )
        form.addRow(font_label, self._overlay_font_combo)

        # Source font-size match strength
        self._font_match_strength_combo = QComboBox()
        for label, value in _FONT_MATCH_STRENGTHS:
            self._font_match_strength_combo.addItem(label, value)
        strength_label = QLabel("Font Size Match Strength:")
        strength_label.setToolTip(
            "Multiplier applied to OCR-estimated source text height.\n"
            "Use this to fine-tune visual size matching in the overlay."
        )
        form.addRow(strength_label, self._font_match_strength_combo)

        # Hotkey
        self._hotkey_edit = QLineEdit()
        self._hotkey_edit.setPlaceholderText("e.g. <ctrl>+<shift>+t")
        form.addRow("Hotkey:", self._hotkey_edit)

        # Tesseract executable path
        tess_row = QHBoxLayout()
        self._tess_edit = QLineEdit()
        tess_placeholder = (
            "Path to tesseract.exe" if sys.platform == "win32" else "Path to tesseract binary"
        )
        self._tess_edit.setPlaceholderText(tess_placeholder)
        browse_btn = QPushButton("Browse…")
        browse_btn.clicked.connect(self._browse_tesseract)
        tess_row.addWidget(self._tess_edit)
        tess_row.addWidget(browse_btn)
        form.addRow("Tesseract Path:", tess_row)

        root.addLayout(form)

        # ── Buttons ───────────────────────────────────────────────────
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        save_btn = QPushButton("Save")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(cancel_btn)
        root.addLayout(btn_row)

    # ------------------------------------------------------------------
    # Load / save
    # ------------------------------------------------------------------

    def _load_values(self) -> None:
        s = self._settings

        for i, (_, code) in enumerate(_LANGUAGES):
            if code == s.target_language:
                self._target_lang_combo.setCurrentIndex(i)
                break

        for i, (_, code) in enumerate(_OCR_LANGUAGES):
            if code == s.ocr_language:
                self._ocr_lang_combo.setCurrentIndex(i)
                break

        for i, (_, code) in enumerate(_TRANSLATION_BACKENDS):
            if code == s.translation_backend:
                self._backend_combo.setCurrentIndex(i)
                break

        for i, (_, code) in enumerate(_OVERLAY_FONTS):
            if code == s.overlay_font:
                self._overlay_font_combo.setCurrentIndex(i)
                break

        for i, (_, value) in enumerate(_FONT_MATCH_STRENGTHS):
            if value == s.font_match_strength:
                self._font_match_strength_combo.setCurrentIndex(i)
                break

        self._hotkey_edit.setText(s.hotkey)
        self._tess_edit.setText(s.tesseract_path)
        self._argos_strict_offline_check.setChecked(s.argos_strict_offline)

    def _browse_tesseract(self) -> None:
        if sys.platform == "win32":
            file_filter = "Executable (*.exe);;All Files (*)"
        else:
            file_filter = "All Files (*)"
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Tesseract Executable",
            self._tess_edit.text(),
            file_filter,
        )
        if path:
            self._tess_edit.setText(path)

    def _save(self) -> None:
        s = self._settings
        s.target_language = self._target_lang_combo.currentData()
        s.ocr_language = self._ocr_lang_combo.currentData()
        s.translation_backend = self._backend_combo.currentData()
        s.argos_strict_offline = self._argos_strict_offline_check.isChecked()
        s.overlay_font = self._overlay_font_combo.currentData()
        s.font_match_strength = self._font_match_strength_combo.currentData()
        s.hotkey = self._hotkey_edit.text().strip()
        s.tesseract_path = self._tess_edit.text().strip()
        s.save()
        logger.info("Settings saved")
        self.settings_saved.emit()
        self.accept()

    def _run_argos_diagnostics(self) -> None:
        service = TranslationService(
            backend="argos",
            strict_offline=self._argos_strict_offline_check.isChecked(),
        )
        ok, report = service.diagnose_argos_runtime(
            self._ocr_lang_combo.currentData(),
            self._target_lang_combo.currentData(),
        )
        if ok:
            QMessageBox.information(self, "Argos Diagnostics", report)
        else:
            QMessageBox.warning(self, "Argos Diagnostics", report)
