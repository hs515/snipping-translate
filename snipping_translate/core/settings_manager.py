import json
import os
import sys
import shutil
from pathlib import Path


_APP_DIR_NAME = "SnippingTranslate"
_LEGACY_APP_DIR_NAME = "InstantTranslation"


def _default_config_dir() -> Path:
    """Return the platform-appropriate configuration directory.

    If legacy InstantTranslation settings exist, migrate them once to the new
    SnippingTranslate folder.
    """
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        # XDG_CONFIG_HOME (defaults to ~/.config) on Linux / macOS
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))

    new_dir = base / _APP_DIR_NAME
    legacy_dir = base / _LEGACY_APP_DIR_NAME

    if not new_dir.exists() and legacy_dir.exists():
        try:
            shutil.copytree(legacy_dir, new_dir)
        except Exception:
            # Fallback: ignore migration errors and continue with new path.
            pass

    return new_dir


def _default_tesseract_path() -> str:
    if sys.platform == "win32":
        return "C:\\Program Files\\Tesseract-OCR\\tesseract.exe"
    return "/usr/bin/tesseract"


def _default_overlay_font() -> str:
    """Return a CJK-friendly font name for the current platform."""
    if sys.platform == "win32":
        return "Microsoft YaHei"
    elif sys.platform == "darwin":
        return "PingFang SC"
    else:  # Linux
        return "Noto Sans CJK SC"


class SettingsManager:
    """Singleton that loads/saves settings to the platform config directory."""

    _instance = None

    DEFAULTS = {
        "target_language": "en",
        "ocr_language": "eng",
        "translation_backend": "argos",
        "argos_strict_offline": True,
        "hotkey": "<ctrl>+<alt>+x",
        "tesseract_path": _default_tesseract_path(),
        "overlay_font": _default_overlay_font(),
        "font_match_strength": 100,
    }

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._config_dir = _default_config_dir()
        self._config_dir.mkdir(parents=True, exist_ok=True)
        self._config_path = self._config_dir / "settings.json"
        self._settings: dict = {}
        self.load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------

    def load(self) -> None:
        if self._config_path.exists():
            try:
                with open(self._config_path, "r", encoding="utf-8") as f:
                    self._settings = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._settings = {}
        # Remove deprecated key from older versions.
        self._settings.pop("idle_timeout_ms", None)
        # Fill missing keys with defaults
        for key, value in self.DEFAULTS.items():
            if key not in self._settings:
                self._settings[key] = value
        self.save()

    def save(self) -> None:
        with open(self._config_path, "w", encoding="utf-8") as f:
            json.dump(self._settings, f, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # Typed accessors
    # ------------------------------------------------------------------

    @property
    def target_language(self) -> str:
        return self._settings.get("target_language", self.DEFAULTS["target_language"])

    @target_language.setter
    def target_language(self, value: str) -> None:
        self._settings["target_language"] = value

    @property
    def ocr_language(self) -> str:
        return self._settings.get("ocr_language", self.DEFAULTS["ocr_language"])

    @ocr_language.setter
    def ocr_language(self, value: str) -> None:
        self._settings["ocr_language"] = value

    @property
    def hotkey(self) -> str:
        return self._settings.get("hotkey", self.DEFAULTS["hotkey"])

    @hotkey.setter
    def hotkey(self, value: str) -> None:
        self._settings["hotkey"] = value

    @property
    def translation_backend(self) -> str:
        return self._settings.get("translation_backend", self.DEFAULTS["translation_backend"])

    @translation_backend.setter
    def translation_backend(self, value: str) -> None:
        self._settings["translation_backend"] = value

    @property
    def argos_strict_offline(self) -> bool:
        return bool(self._settings.get("argos_strict_offline", self.DEFAULTS["argos_strict_offline"]))

    @argos_strict_offline.setter
    def argos_strict_offline(self, value: bool) -> None:
        self._settings["argos_strict_offline"] = bool(value)

    @property
    def tesseract_path(self) -> str:
        return self._settings.get("tesseract_path", self.DEFAULTS["tesseract_path"])

    @tesseract_path.setter
    def tesseract_path(self, value: str) -> None:
        self._settings["tesseract_path"] = value

    @property
    def overlay_font(self) -> str:
        return self._settings.get("overlay_font", self.DEFAULTS["overlay_font"])

    @overlay_font.setter
    def overlay_font(self, value: str) -> None:
        self._settings["overlay_font"] = value

    @property
    def font_match_strength(self) -> int:
        value = int(self._settings.get("font_match_strength", self.DEFAULTS["font_match_strength"]))
        if value not in (80, 100, 120, 150, 200):
            return self.DEFAULTS["font_match_strength"]
        return value

    @font_match_strength.setter
    def font_match_strength(self, value: int) -> None:
        self._settings["font_match_strength"] = int(value)

    @property
    def log_path(self) -> Path:
        return self._config_dir / "app.log"
