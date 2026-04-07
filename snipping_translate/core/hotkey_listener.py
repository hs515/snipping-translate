import logging

from pynput import keyboard
from PyQt6.QtCore import QObject, pyqtSignal

logger = logging.getLogger(__name__)


class HotkeyListener(QObject):
    """Listens for a global hotkey combination in a background thread.

    Emits :attr:`hotkey_pressed` when all keys in the combination are held and
    :attr:`hotkey_released` when any key is lifted while the shortcut is active.
    Signals are safely delivered to the Qt main thread via queued connections.
    """

    hotkey_pressed = pyqtSignal()
    hotkey_released = pyqtSignal()

    _TOKEN_ALIASES = {
        "ctrl": "<ctrl>",
        "control": "<ctrl>",
        "alt": "<alt>",
        "shift": "<shift>",
        "cmd": "<cmd>",
        "win": "<cmd>",
        "super": "<cmd>",
    }

    def __init__(self, hotkey_str: str) -> None:
        super().__init__()
        self._hotkey_str = hotkey_str
        self._normalized_hotkey = self._normalize_hotkey_string(hotkey_str)
        self._required_keys = set(keyboard.HotKey.parse(self._normalized_hotkey))
        self._hotkey = keyboard.HotKey(
            keyboard.HotKey.parse(self._normalized_hotkey),
            self._on_activate,
        )
        self._pressed_keys: set = set()
        self._active = False
        self._listener: keyboard.Listener | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def start(self) -> None:
        try:
            self._listener = keyboard.Listener(
                on_press=self._on_press,
                on_release=self._on_release,
            )
            self._listener.daemon = True
            self._listener.start()
            logger.info(
                "Hotkey listener started — shortcut: %s (normalized: %s)",
                self._hotkey_str,
                self._normalized_hotkey,
            )
        except Exception:
            logger.exception("Failed to start global hotkey listener")

    def stop(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None
        self._pressed_keys.clear()
        self._active = False
        logger.info("Hotkey listener stopped")

    def update_hotkey(self, new_hotkey_str: str) -> None:
        """Swap the active hotkey without restarting the whole listener."""
        self.stop()
        self._hotkey_str = new_hotkey_str
        self._normalized_hotkey = self._normalize_hotkey_string(new_hotkey_str)
        parsed = keyboard.HotKey.parse(self._normalized_hotkey)
        self._required_keys = set(parsed)
        self._hotkey = keyboard.HotKey(parsed, self._on_activate)
        self.start()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _normalize_hotkey_string(self, hotkey_str: str) -> str:
        tokens: list[str] = []
        for raw in hotkey_str.lower().split("+"):
            part = raw.strip()
            if not part:
                continue
            if part in self._TOKEN_ALIASES:
                tokens.append(self._TOKEN_ALIASES[part])
                continue
            if part.startswith("<") and part.endswith(">"):
                inner = part[1:-1].strip()
                tokens.append(self._TOKEN_ALIASES.get(inner, f"<{inner}>"))
                continue
            if len(part) == 1:
                tokens.append(part)
                continue
            tokens.append(f"<{part}>")

        # Fallback to default if parsing input would become empty.
        if not tokens:
            tokens = ["<ctrl>", "<alt>", "x"]
        return "+".join(tokens)

    def _canonical_key(self, key):
        if not self._listener:
            return key
        try:
            return self._listener.canonical(key)
        except Exception:
            return key

    def _on_activate(self) -> None:
        if not self._active:
            self._active = True
            logger.info("[TRACE] Hotkey matched; emitting hotkey_pressed")
            self.hotkey_pressed.emit()

    # ------------------------------------------------------------------
    # pynput callbacks (run in pynput's thread)
    # ------------------------------------------------------------------

    def _on_press(self, key) -> None:
        try:
            canonical = self._canonical_key(key)
            self._pressed_keys.add(canonical)
            self._hotkey.press(canonical)
        except Exception:
            logger.exception("Error in hotkey press handler")

    def _on_release(self, key) -> None:
        try:
            canonical = self._canonical_key(key)
            self._pressed_keys.discard(canonical)
            self._hotkey.release(canonical)
            if self._active and not self._required_keys.issubset(self._pressed_keys):
                self._active = False
                logger.info("[TRACE] Hotkey combo released; emitting hotkey_released")
                self.hotkey_released.emit()
        except Exception:
            logger.exception("Error in hotkey release handler")
