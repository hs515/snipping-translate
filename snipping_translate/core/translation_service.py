import logging
import re
import socket
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import requests
from deep_translator import GoogleTranslator

logger = logging.getLogger(__name__)

_TARGET_CODE_MAP = {
    "zh-cn": "zh",
    "zh-tw": "zh",
}

_OCR_TO_ISO = {
    "eng": "en",
    "chi_sim": "zh",
    "chi_tra": "zh",
    "jpn": "ja",
    "kor": "ko",
    "fra": "fr",
    "deu": "de",
    "spa": "es",
    "por": "pt",
    "rus": "ru",
    "ara": "ar",
    "ita": "it",
}

_OFFLINE_NETWORK_BLOCK_ERROR = "Network access attempted while running Argos in offline-only mode."
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。！？])\s+")


class _RuleBasedSentencizer:
    """Simple local sentence splitter used when SBD models are unavailable."""

    def split_sentences(self, text: str) -> list[str]:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return [""]

        out: list[str] = []
        for line in lines:
            chunks = [chunk.strip() for chunk in _SENTENCE_SPLIT_RE.split(line) if chunk.strip()]
            if chunks:
                out.extend(chunks)
            else:
                out.append(line)
        return out or [text]


@contextmanager
def _block_network_access() -> Iterator[None]:
    """Temporarily block outbound socket connections for the current thread only."""
    original_create_connection = socket.create_connection
    original_socket_connect = socket.socket.connect
    blocked_thread_id = threading.get_ident()

    def _blocked_create_connection(*args, **kwargs):
        if threading.get_ident() != blocked_thread_id:
            return original_create_connection(*args, **kwargs)
        raise RuntimeError(_OFFLINE_NETWORK_BLOCK_ERROR)

    def _blocked_socket_connect(self, *args, **kwargs):
        if threading.get_ident() != blocked_thread_id:
            return original_socket_connect(self, *args, **kwargs)
        raise RuntimeError(_OFFLINE_NETWORK_BLOCK_ERROR)

    socket.create_connection = _blocked_create_connection
    socket.socket.connect = _blocked_socket_connect
    try:
        yield
    finally:
        socket.create_connection = original_create_connection
        socket.socket.connect = original_socket_connect


class TranslationService:
    """Translation facade supporting online and local backends."""

    def __init__(self, backend: str = "google", strict_offline: bool = True) -> None:
        self._backend = (backend or "google").strip().lower()
        self._strict_offline = bool(strict_offline)

    def _normalize_target_code(self, target_language: str) -> str:
        code = (target_language or "").strip().lower()
        return _TARGET_CODE_MAP.get(code, code)

    def _normalize_source_code(self, source_hint: str | None) -> str:
        if not source_hint:
            return "en"
        code = source_hint.strip().lower()
        return _OCR_TO_ISO.get(code, _TARGET_CODE_MAP.get(code, code))

    def _try_google(self, text: str, target_language: str) -> str:
        translator = GoogleTranslator(source="auto", target=target_language)
        result = translator.translate(text)
        if result is None:
            logger.warning("Translator returned None for input: %r", text[:80])
            return text
        return result

    def _resolve_argos_package_translation(self, translation):
        """Return underlying PackageTranslation-like object if wrapped by caches/composites."""
        seen = set()
        node = translation
        while node is not None and id(node) not in seen:
            seen.add(id(node))
            if hasattr(node, "pkg") and hasattr(node, "sentencizer"):
                return node
            if hasattr(node, "underlying"):
                node = getattr(node, "underlying")
                continue
            if hasattr(node, "t1"):
                node = getattr(node, "t1")
                continue
            return None
        return None

    def _ensure_argos_offline_sbd_ready(self, translation, source_code: str) -> None:
        """Ensure Argos has a local sentence splitter without runtime downloads."""
        package_translation = self._resolve_argos_package_translation(translation)
        if package_translation is None:
            return

        pkg = getattr(package_translation, "pkg", None)
        packaged_sbd_path = getattr(pkg, "packaged_sbd_path", None)

        if packaged_sbd_path is not None:
            sbd_path = Path(packaged_sbd_path)
            sbd_name = sbd_path.name.lower()
            if "minisbd" in sbd_name:
                if any(sbd_path.glob("*.onnx")):
                    return
            elif sbd_path.exists():
                return

        try:
            from argostranslate import settings as argos_settings
            from minisbd import models as minisbd_models
        except Exception:
            package_translation.sentencizer = _RuleBasedSentencizer()
            logger.warning(
                "[TRACE] Argos SBD dependency unavailable; using built-in rule-based splitter"
            )
            return

        model_lang_map = {
            "zt": "zh-hant",
            "zh": "zh-hans",
            "pb": "pt",
            "az": "tr",
            "bn": "hi",
            "eo": "en",
            "ms": "en",
            "tl": "en",
        }
        model_lang = model_lang_map.get(source_code, source_code)
        if model_lang not in minisbd_models.list_models():
            model_lang = "en"

        model_file = minisbd_models.MODELS.get(model_lang)
        if not model_file:
            package_translation.sentencizer = _RuleBasedSentencizer()
            logger.warning(
                "[TRACE] No MiniSBD model mapping for source=%s; using rule-based splitter",
                source_code,
            )
            return

        model_path = Path(argos_settings.data_dir) / "minisbd" / model_file
        if model_path.exists():
            return

        package_translation.sentencizer = _RuleBasedSentencizer()
        logger.warning(
            "[TRACE] MiniSBD model missing at %s; using rule-based splitter for offline mode",
            model_path,
        )

    def _force_offline_rule_based_sentencizer(self, translation) -> None:
        """Force a deterministic local sentence splitter for strict offline mode."""
        package_translation = self._resolve_argos_package_translation(translation)
        if package_translation is None:
            return

        current = getattr(package_translation, "sentencizer", None)
        if isinstance(current, _RuleBasedSentencizer):
            return
        package_translation.sentencizer = _RuleBasedSentencizer()
        logger.info("[TRACE] Argos offline mode: using built-in rule-based sentencizer")

    def _get_argos_translation(self, source_code: str, target_code: str):
        import argostranslate.translate

        installed_languages = argostranslate.translate.get_installed_languages()
        source_lang = next((lang for lang in installed_languages if lang.code == source_code), None)
        target_lang = next((lang for lang in installed_languages if lang.code == target_code), None)

        if source_lang is None or target_lang is None:
            raise RuntimeError(
                "Argos language model is missing. Install Argos packages for "
                f"{source_code} -> {target_code} and try again."
            )

        translation = source_lang.get_translation(target_lang)
        if translation is None:
            raise RuntimeError(
                "Argos translation pair is not installed. Install Argos packages for "
                f"{source_code} -> {target_code} and try again."
            )
        return translation

    def diagnose_argos_runtime(self, source_hint: str | None, target_language: str) -> tuple[bool, str]:
        """Return a human-readable Argos runtime diagnostics report."""
        source_code = self._normalize_source_code(source_hint)
        target_code = self._normalize_target_code(target_language)

        lines = [
            f"Argos pair: {source_code} -> {target_code}",
            f"Strict offline: {'ON' if self._strict_offline else 'OFF'}",
        ]

        try:
            translation = self._get_argos_translation(source_code, target_code)
        except ModuleNotFoundError:
            lines.append("Status: argostranslate package is not installed.")
            return False, "\n".join(lines)
        except RuntimeError as exc:
            lines.append(f"Status: {exc}")
            return False, "\n".join(lines)

        package_translation = self._resolve_argos_package_translation(translation)
        if package_translation is None:
            lines.append("Status: translation wrapper found but package translation object was not resolved.")
            return False, "\n".join(lines)

        pkg = getattr(package_translation, "pkg", None)
        package_path = getattr(pkg, "package_path", None)
        packaged_sbd_path = getattr(pkg, "packaged_sbd_path", None)
        lines.append(f"Model package: {package_path}")
        lines.append(f"Packaged SBD path: {packaged_sbd_path}")

        current_sentencizer = getattr(package_translation, "sentencizer", None)
        lines.append(f"Current sentencizer: {type(current_sentencizer).__name__}")

        if self._strict_offline:
            lines.append(
                "Runtime policy: built-in rule-based sentencizer + network block in translation thread."
            )
            lines.append("Status: ready for strict offline runtime.")
            return True, "\n".join(lines)

        lines.append("Runtime policy: Argos default sentencizer behavior (may use Stanza/MiniSBD).")
        lines.append("Status: translation pair is installed.")
        return True, "\n".join(lines)

    def _try_argos(self, text: str, target_language: str, source_hint: str | None) -> str:
        try:
            import argostranslate.translate
        except ModuleNotFoundError:
            raise RuntimeError(
                "Argos Translate Python package is not installed. "
                "Run: pip install argostranslate"
            ) from None

        source_code = self._normalize_source_code(source_hint)
        target_code = self._normalize_target_code(target_language)

        translation = self._get_argos_translation(source_code, target_code)

        if self._strict_offline:
            self._ensure_argos_offline_sbd_ready(translation, source_code)
            self._force_offline_rule_based_sentencizer(translation)

            # Enforce local-only Argos behavior by preventing any runtime socket usage.
            try:
                with _block_network_access():
                    result = translation.translate(text)
            except RuntimeError as exc:
                if str(exc) == _OFFLINE_NETWORK_BLOCK_ERROR:
                    raise RuntimeError(
                        "Argos attempted a network call at runtime, but offline-only mode is enabled. "
                        "Install all required Argos language packages and resources locally, then retry."
                    ) from None
                raise
        else:
            result = translation.translate(text)

        if result is None:
            logger.warning("Argos returned None for input: %r", text[:80])
            return text
        return result

    def translate(self, text: str, target_language: str, source_hint: str | None = None) -> str:
        """Translate *text* to *target_language* (BCP-47 or ISO 639-1 code).

        Returns the translated string.  Raises on network or quota errors so
        callers can handle and display the message appropriately.
        """
        if not text.strip():
            logger.info("[TRACE] Translation skipped: empty input")
            return ""

        logger.info(
            "[TRACE] Translation request: backend=%s strict_offline=%s source_hint=%s target=%s input_chars=%d",
            self._backend,
            self._strict_offline,
            source_hint,
            target_language,
            len(text),
        )

        if self._backend == "argos":
            try:
                result = self._try_argos(text, target_language, source_hint)
                logger.info("[TRACE] Translation success via Argos: output_chars=%d", len(result))
                return result
            except RuntimeError:
                raise
            except Exception:
                logger.exception("[TRACE] Argos translation failed")
                raise RuntimeError(
                    "Local Argos translation failed. "
                    "Please ensure Argos Translate is installed with the correct language model."
                ) from None

        try:
            result = self._try_google(text, target_language)
            logger.info("[TRACE] Translation success via Google: output_chars=%d", len(result))
            return result
        except requests.exceptions.SSLError as exc:
            logger.warning("[TRACE] Google translation SSL handshake failed: %s", exc.__class__.__name__)
            raise RuntimeError(
                "Translation failed due to SSL/TLS handshake issues. "
                "Please check VPN/proxy/corporate SSL inspection settings, "
                "or try again on another network."
            ) from None
        except requests.exceptions.RequestException as exc:
            logger.warning("[TRACE] Google translation network error: %s", exc.__class__.__name__)
            raise RuntimeError(
                "Translation service is unreachable right now. "
                "Please check your internet connection or proxy settings."
            ) from None
        except Exception:
            logger.exception("[TRACE] Google translation failed with non-network error")
            raise
