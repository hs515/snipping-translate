import os
import sys

if sys.platform == "win32":
    import ctypes


def _configure_windows_dpi_awareness() -> None:
    """Enable Per-Monitor DPI awareness on Windows before Qt starts.

    Mixed-DPI desktops (for example one screen at 125% and others at 100%) can
    produce inconsistent screen geometry unless the process explicitly opts into
    Per-Monitor V2 awareness before QApplication is created.
    """
    if sys.platform != "win32":
        return

    try:
        # -4 == DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
    except Exception:
        try:
            # Fallback for older Windows versions.
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

# ── Must be set BEFORE pystray is imported (happens transitively via app.py) ──
# On Linux, force the GTK backend so pystray does not try to load the
# AppIndicator3 / AyatanaAppIndicator3 GIR namespace which is rarely installed.
if sys.platform.startswith("linux"):
    os.environ.setdefault("PYSTRAY_BACKEND", "gtk")
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")
    # Suppress the harmless "gtk_widget_get_scale_factor: assertion 'GTK_IS_WIDGET'"
    # CRITICAL messages emitted by pystray's GTK backend during tray icon init.
    try:
        from gi.repository import GLib

        def _noop(_domain, _level, _message, _data):
            pass

        GLib.log_set_handler(
            "Gtk",
            GLib.LogLevelFlags.LEVEL_CRITICAL | GLib.LogLevelFlags.LEVEL_WARNING,
            _noop,
            None,
        )
    except Exception:
        pass

from PyQt6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from snipping_translate.app import App  # noqa: E402


def _check_platform() -> None:
    """Warn on Linux/Wayland where screen capture and overlays are restricted."""
    if sys.platform.startswith("linux"):
        session = os.environ.get("XDG_SESSION_TYPE", "").lower()
        if session == "wayland":
            # Must be called after QApplication is created
            QMessageBox.warning(
                None,
                "Wayland Detected",
                "Snipping Translate works best on an X11 session.\n\n"
                "Under Wayland, screen capture and always-on-top overlays may not "
                "function correctly due to compositor restrictions.\n\n"
                "To switch to X11, log out and select an 'Xorg' session at your "
                "login screen, or set the environment variable:\n"
                "    QT_QPA_PLATFORM=xcb",
            )


def main() -> None:
    _configure_windows_dpi_awareness()

    # On Linux with Qt6, force xcb (X11) platform if not already set so that
    # mss screen capture and always-on-top overlays work reliably.
    if sys.platform.startswith("linux") and "QT_QPA_PLATFORM" not in os.environ:
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

    app = QApplication(sys.argv)
    # Keep the app alive even when all windows are closed
    app.setQuitOnLastWindowClosed(False)

    _check_platform()

    # Create and wire up the application controller
    _controller = App(app)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
