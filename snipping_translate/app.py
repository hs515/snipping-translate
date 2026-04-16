import logging
import sys

from PyQt6.QtCore import QObject, QRect, pyqtSlot
from PyQt6.QtWidgets import QApplication, QMessageBox

from snipping_translate.core.hotkey_listener import HotkeyListener
from snipping_translate.ui.selection_overlay import SelectionOverlay
from snipping_translate.core.settings_manager import SettingsManager
from snipping_translate.ui.settings_window import SettingsWindow
from snipping_translate.ui.tray_icon import TrayIcon
from snipping_translate.ui.translation_overlay import TranslationOverlay
from snipping_translate.core.worker import TranslationWorker

logger = logging.getLogger(__name__)


class App(QObject):
    """Central application controller.

    Owns all components, wires their signals together, and manages the
    application lifecycle.
    """

    def __init__(self, qt_app: QApplication) -> None:
        super().__init__()
        self._qt_app = qt_app
        self._settings = SettingsManager()
        self._selection_rect: QRect | None = None
        self._worker: TranslationWorker | None = None
        self._settings_window: SettingsWindow | None = None

        self._setup_logging()
        self._create_components()
        self._connect_signals()

        logger.info("Application ready")

    # ------------------------------------------------------------------
    # Initialisation helpers
    # ------------------------------------------------------------------

    def _setup_logging(self) -> None:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s  %(levelname)-8s  %(name)s: %(message)s",
            handlers=[
                logging.FileHandler(self._settings.log_path, encoding="utf-8"),
                logging.StreamHandler(sys.stdout),
            ],
        )

    def _create_components(self) -> None:
        self._hotkey_listener = HotkeyListener(self._settings.hotkey)
        self._selection_overlay = SelectionOverlay()
        self._translation_overlay = TranslationOverlay(self._settings)
        self._tray_icon = TrayIcon()

        self._hotkey_listener.start()
        self._tray_icon.start()

    def _connect_signals(self) -> None:
        # Hotkey
        self._hotkey_listener.hotkey_pressed.connect(self._on_hotkey_pressed)
        self._hotkey_listener.hotkey_released.connect(self._on_hotkey_released)

        # Selection overlay
        self._selection_overlay.selection_complete.connect(self._on_selection_complete)
        self._selection_overlay.cancelled.connect(self._on_capture_cancelled)

        # Tray
        self._tray_icon.open_settings_requested.connect(self._open_settings)
        self._tray_icon.exit_requested.connect(self._exit)

    # ------------------------------------------------------------------
    # Hotkey handlers
    # ------------------------------------------------------------------

    @pyqtSlot()
    def _on_hotkey_pressed(self) -> None:
        logger.info("Hotkey pressed — opening capture overlay")
        self._cancel_pending_work()
        self._translation_overlay.hide()
        # Freeze the screen before the overlay appears (Snipping Tool behaviour)
        self._selection_overlay.capture_and_prepare()
        self._selection_overlay.show()
        self._selection_overlay.raise_()
        self._selection_overlay.activateWindow()
        logger.info(
            "Overlay visible=%s geom=%s",
            self._selection_overlay.isVisible(),
            self._selection_overlay.geometry(),
        )

    @pyqtSlot()
    def _on_hotkey_released(self) -> None:
        # Keys released — the overlay stays visible so the user can draw a selection or press Esc.
        logger.info("[TRACE] Hotkey released — overlay remains visible for selection or Esc")
        pass

    # ------------------------------------------------------------------
    # Selection → idle → translate pipeline
    # ------------------------------------------------------------------

    @pyqtSlot(QRect)
    def _on_selection_complete(self, rect: QRect) -> None:
        logger.info("Selection complete: %s", rect)
        self._selection_rect = rect
        self._selection_overlay.hide()
        # Start OCR + translation immediately (no idle wait)
        self._start_worker(rect)

    @pyqtSlot()
    def _on_capture_cancelled(self) -> None:
        logger.info("[TRACE] Capture cancelled via Esc — overlay hidden, ready for next hotkey")
        self._cancel_pending_work()
        self._selection_overlay.hide()

    def _start_worker(self, rect: QRect) -> None:
        self._cancel_pending_work()
        self._worker = TranslationWorker(
            rect=rect,
            tesseract_path=self._settings.tesseract_path,
            ocr_language=self._settings.ocr_language,
            target_language=self._settings.target_language,
            translation_backend=self._settings.translation_backend,
            argos_strict_offline=self._settings.argos_strict_offline,
        )
        self._worker.translation_ready.connect(self._on_translation_ready)
        self._worker.error_occurred.connect(self._on_translation_error)
        self._worker.work_started.connect(self._on_work_started)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _cancel_pending_work(self) -> None:
        if self._worker and self._worker.isRunning():
            self._worker.cancel()
            self._worker.wait(200)  # brief wait; worker checks cancelled flag

    # ------------------------------------------------------------------
    # Worker result handlers
    # ------------------------------------------------------------------

    @pyqtSlot(str, QRect, int)
    def _on_translation_ready(self, text: str, rect: QRect, source_font_px: int) -> None:
        logger.info("Translation received (%d chars)", len(text))
        self._translation_overlay.show_translation(text, rect, source_font_px)

    @pyqtSlot(QRect)
    def _on_work_started(self, rect: QRect) -> None:
        logger.info("Translation work started — showing loading overlay")
        self._translation_overlay.show_loading(rect)

    @pyqtSlot(str)
    def _on_translation_error(self, message: str) -> None:
        logger.error("Translation error: %s", message)
        if "Tesseract not found" in message:
            QMessageBox.warning(
                None,
                "Tesseract Not Found",
                f"{message}\n\nOpening Settings so you can set the correct path.",
            )
            self._open_settings()
        elif self._selection_rect:
            self._translation_overlay.show_translation(f"⚠ {message}", self._selection_rect)

    @pyqtSlot()
    def _on_worker_finished(self) -> None:
        self._worker = None

    # ------------------------------------------------------------------
    # Settings
    # ------------------------------------------------------------------

    @pyqtSlot()
    def _open_settings(self) -> None:
        if self._settings_window and self._settings_window.isVisible():
            self._settings_window.raise_()
            self._settings_window.activateWindow()
            return
        self._settings_window = SettingsWindow()
        self._settings_window.settings_saved.connect(self._on_settings_saved)
        self._settings_window.show()

    @pyqtSlot()
    def _on_settings_saved(self) -> None:
        logger.info("Settings reloaded — updating hotkey listener")
        self._hotkey_listener.update_hotkey(self._settings.hotkey)

    # ------------------------------------------------------------------
    # Exit
    # ------------------------------------------------------------------

    @pyqtSlot()
    def _exit(self) -> None:
        logger.info("Exit requested via tray")
        self._cancel_pending_work()
        self._hotkey_listener.stop()
        self._tray_icon.stop()
        self._qt_app.quit()
