import logging

from PyQt6.QtCore import QObject, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QCursor, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

logger = logging.getLogger(__name__)

_OVERLAY_DIM = QColor(0, 0, 0, 120)
_SEL_FILL = QColor(100, 149, 237, 40)
_SEL_BORDER = QColor(100, 149, 237, 220)


class _ScreenOverlayWindow(QWidget):
    """One overlay window per physical screen.

    This avoids mixed-DPI virtual desktop coordinate gaps on Windows. Each
    window paints only its own screen screenshot into its own logical geometry.
    """

    def __init__(self, controller: "SelectionOverlay", screen) -> None:
        super().__init__()
        self._controller = controller
        self._screen = screen
        self._screenshot: QPixmap | None = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setCursor(QCursor(Qt.CursorShape.CrossCursor))

    def prepare(self) -> None:
        geom = self._screen.geometry()
        self.setGeometry(geom)
        self._screenshot = self._screen.grabWindow(0)
        logger.info(
            "[TRACE] Screen overlay prepared: name=%s geom=%s dpr=%s grab_dpr=%s dip=%s",
            self._screen.name(),
            geom,
            self._screen.devicePixelRatio(),
            self._screenshot.devicePixelRatio() if self._screenshot else None,
            self._screenshot.deviceIndependentSize() if self._screenshot else None,
        )

    def _selection_local_rect(self) -> QRect | None:
        selection = self._controller.selection_rect()
        if selection is None:
            return None

        screen_rect = self.geometry()
        clipped = selection.intersected(screen_rect)
        if clipped.isNull() or clipped.width() <= 0 or clipped.height() <= 0:
            return None

        top_left = clipped.topLeft() - screen_rect.topLeft()
        return QRect(top_left, clipped.size())

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._controller.begin_selection(event.globalPosition().toPoint(), self)

    def mouseMoveEvent(self, event) -> None:
        if self._controller.is_selecting:
            self._controller.update_selection(event.globalPosition().toPoint())

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._controller.is_selecting:
            self._controller.finish_selection(event.globalPosition().toPoint())

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            logger.info("[TRACE] Selection cancelled via Escape")
            self._controller.cancelled.emit()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self.raise_()
        self.setFocus()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        if self._screenshot:
            painter.drawPixmap(0, 0, self._screenshot)
        else:
            painter.fillRect(self.rect(), Qt.GlobalColor.black)

        painter.fillRect(self.rect(), _OVERLAY_DIM)

        local_sel = self._selection_local_rect()
        if not local_sel:
            return

        if self._screenshot:
            # Redraw the full screenshot under a clip rect. This avoids source
            # rect sampling errors with DPR-tagged pixmaps on mixed-DPI setups.
            painter.save()
            painter.setClipRect(local_sel)
            painter.drawPixmap(0, 0, self._screenshot)
            painter.restore()

        painter.fillRect(local_sel, _SEL_FILL)
        painter.setPen(QPen(_SEL_BORDER, 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(local_sel)


class SelectionOverlay(QObject):
    """Full-screen selection overlay implemented as one window per screen."""

    selection_complete = pyqtSignal(QRect)
    cancelled = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self._start = QPoint()
        self._end = QPoint()
        self._selecting = False
        self._windows: list[_ScreenOverlayWindow] = []
        self._input_window: _ScreenOverlayWindow | None = None

    @property
    def is_selecting(self) -> bool:
        return self._selecting

    def selection_rect(self) -> QRect | None:
        if self._start.isNull() or self._end.isNull():
            return None
        return QRect(self._start, self._end).normalized()

    def _rebuild_windows(self) -> None:
        for window in self._windows:
            window.hide()
            window.deleteLater()
        self._windows = [
            _ScreenOverlayWindow(self, screen)
            for screen in QApplication.screens()
        ]

    def capture_and_prepare(self) -> None:
        self._rebuild_windows()
        self._start = QPoint()
        self._end = QPoint()
        self._selecting = False
        self._input_window = None

        for window in self._windows:
            window.prepare()

        logger.info("[TRACE] Overlay prepare: screens=%d geometry=%s", len(self._windows), self.geometry())

    def show(self) -> None:
        for window in self._windows:
            window.show()

    def hide(self) -> None:
        self._release_input_capture()
        for window in self._windows:
            window.hide()

    def raise_(self) -> None:
        for window in self._windows:
            window.raise_()

    def activateWindow(self) -> None:
        if not self._windows:
            return

        cursor_pos = QCursor.pos()
        cursor_screen = QApplication.screenAt(cursor_pos)
        for window in self._windows:
            if window.geometry() == (cursor_screen.geometry() if cursor_screen else QRect()):
                window.activateWindow()
                window.setFocus()
                return

        self._windows[0].activateWindow()
        self._windows[0].setFocus()

    def isVisible(self) -> bool:
        return any(window.isVisible() for window in self._windows)

    def geometry(self) -> QRect:
        geometries = [window.geometry() for window in self._windows]
        if not geometries:
            return QRect()

        result = QRect(geometries[0])
        for geom in geometries[1:]:
            result = result.united(geom)
        return result

    def _release_input_capture(self) -> None:
        if self._input_window is None:
            return
        self._input_window.releaseMouse()
        self._input_window.releaseKeyboard()
        self._input_window = None

    def _update_all(self) -> None:
        for window in self._windows:
            window.update()

    def begin_selection(self, global_pos: QPoint, window: _ScreenOverlayWindow) -> None:
        self._start = global_pos
        self._end = global_pos
        self._selecting = True
        self._input_window = window
        window.grabMouse()
        window.grabKeyboard()
        logger.info("[TRACE] Selection start: global=%s", self._start)
        self._update_all()

    def update_selection(self, global_pos: QPoint) -> None:
        if not self._selecting:
            return
        self._end = global_pos
        self._update_all()

    def finish_selection(self, global_pos: QPoint) -> None:
        if not self._selecting:
            return

        self._end = global_pos
        self._selecting = False
        self._release_input_capture()
        rect = QRect(self._start, self._end).normalized()
        logger.info("[TRACE] Selection end: global=%s rect=%s", self._end, rect)
        if rect.width() > 5 and rect.height() > 5:
            logger.info("[TRACE] Selection accepted: %s", rect)
            self.selection_complete.emit(rect)
            return

        logger.info("[TRACE] Selection rejected as too small: %s", rect)
        self._start = QPoint()
        self._end = QPoint()
        self._update_all()
