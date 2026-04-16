import logging
import re

import pytesseract
from PyQt6.QtCore import QRect, QThread, pyqtSignal

from snipping_translate.core.ocr_service import OcrService
from snipping_translate.core.translation_service import TranslationService

logger = logging.getLogger(__name__)

_END_PUNCTUATION = set(".!?;:。！？；：")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]")
_BULLET_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")


class TranslationWorker(QThread):
    """Background thread that runs OCR and translation for a screen region.

    Emits :attr:`translation_ready` on success or :attr:`error_occurred` on
    failure.  Call :meth:`cancel` to suppress signal delivery if the hotkey is
    released before the work completes.
    """

    translation_ready = pyqtSignal(str, QRect, int)
    error_occurred = pyqtSignal(str)
    work_started = pyqtSignal(QRect)

    def __init__(
        self,
        rect: QRect,
        tesseract_path: str,
        ocr_language: str,
        target_language: str,
        translation_backend: str,
        argos_strict_offline: bool,
    ) -> None:
        super().__init__()
        self._rect = rect
        self._tesseract_path = tesseract_path
        self._ocr_language = ocr_language
        self._target_language = target_language
        self._translation_backend = translation_backend
        self._argos_strict_offline = argos_strict_offline
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        logger.info("[TRACE] Worker cancel requested")

    def _is_likely_wrapped_paragraph(self, lines: list[str]) -> bool:
        """Heuristic: detect soft-wrapped OCR lines from one paragraph."""
        if len(lines) < 2:
            return False

        if any(_BULLET_RE.match(line) for line in lines):
            return False

        stripped = [line.strip() for line in lines if line.strip()]
        if len(stripped) < 2:
            return False

        lengths = [len(line) for line in stripped]
        mean_len = sum(lengths) / len(lengths)
        last_len = lengths[-1]

        non_terminal = 0
        for line in stripped[:-1]:
            if line and line[-1] not in _END_PUNCTUATION:
                non_terminal += 1
        non_terminal_ratio = non_terminal / max(1, len(stripped) - 1)

        # Typical wrapped paragraph pattern:
        # - lines are reasonably long
        # - most intermediate lines do not end in sentence punctuation
        # - final line is shorter
        return mean_len >= 14 and non_terminal_ratio >= 0.6 and last_len < mean_len * 0.9

    def _join_wrapped_lines(self, lines: list[str]) -> str:
        """Join wrapped lines while preserving language-appropriate spacing."""
        stripped = [line.strip() for line in lines if line.strip()]
        if not stripped:
            return ""

        text_for_lang = "".join(stripped)
        is_cjk = bool(_CJK_RE.search(text_for_lang))

        if is_cjk:
            return "".join(stripped)

        merged: list[str] = [stripped[0]]
        for line in stripped[1:]:
            prev = merged[-1]
            if prev.endswith("-"):
                merged[-1] = prev[:-1] + line
            else:
                merged[-1] = prev + " " + line
        return merged[-1]

    def _normalize_ocr_text(self, text: str) -> str:
        """Merge OCR soft-wrapped lines into paragraph text when appropriate."""
        if "\n" not in text:
            return text.strip()

        raw_lines = text.splitlines()
        paragraphs: list[list[str]] = []
        current: list[str] = []

        for line in raw_lines:
            if line.strip():
                current.append(line)
            else:
                if current:
                    paragraphs.append(current)
                    current = []
        if current:
            paragraphs.append(current)

        merged_count = 0
        out_parts: list[str] = []
        for para in paragraphs:
            if self._is_likely_wrapped_paragraph(para):
                out_parts.append(self._join_wrapped_lines(para))
                merged_count += 1
            else:
                out_parts.append("\n".join(line.strip() for line in para))

        normalized = "\n\n".join(part for part in out_parts if part.strip()).strip()
        if merged_count:
            logger.info(
                "[TRACE] OCR wrapped-line merge: merged_paragraphs=%d original_lines=%d output_chars=%d",
                merged_count,
                len(raw_lines),
                len(normalized),
            )
        return normalized

    def run(self) -> None:
        try:
            logger.info(
                "[TRACE] Worker start: rect=%s ocr_lang=%s target_lang=%s backend=%s",
                self._rect,
                self._ocr_language,
                self._target_language,
                self._translation_backend,
            )
            if self._cancelled:
                logger.info("[TRACE] Worker exit before start: cancelled")
                return

            # Emit signal to show loading overlay immediately
            if not self._cancelled:
                self.work_started.emit(self._rect)

            # ── Step 1: verify Tesseract ──────────────────────────────
            ocr = OcrService(self._tesseract_path)
            if not ocr.verify_tesseract():
                if not self._cancelled:
                    current_cmd = getattr(pytesseract.pytesseract, "tesseract_cmd", self._tesseract_path)
                    self.error_occurred.emit(
                        f"Tesseract not found. Current path: {current_cmd}. Please check Settings."
                    )
                logger.info("[TRACE] Worker exit: tesseract verification failed")
                return

            # ── Step 2: OCR ───────────────────────────────────────────
            text, source_font_px = ocr.capture_and_recognize(self._rect, self._ocr_language)
            logger.debug("OCR result: %r", text[:120])
            logger.info("[TRACE] Worker OCR text length=%d", len(text))
            text = self._normalize_ocr_text(text)
            logger.info("[TRACE] Worker OCR normalized text length=%d", len(text))

            if self._cancelled:
                logger.info("[TRACE] Worker exit after OCR: cancelled")
                return

            if not text.strip():
                if not self._cancelled:
                    self.error_occurred.emit("No text detected in the selected area.")
                logger.info("[TRACE] Worker exit: no OCR text")
                return

            # ── Step 3: translate ─────────────────────────────────────
            translator = TranslationService(
                self._translation_backend,
                strict_offline=self._argos_strict_offline,
            )
            logger.info("[TRACE] Worker translation start")
            translated = translator.translate(text, self._target_language, self._ocr_language)
            logger.info("[TRACE] Worker translation complete: chars=%d", len(translated))

            if not self._cancelled:
                logger.info("[TRACE] Worker emit translation_ready source_font_px=%d", source_font_px)
                self.translation_ready.emit(translated, self._rect, source_font_px)

        except RuntimeError as exc:
            logger.warning("[TRACE] Worker translation runtime error: %s", exc)
            if not self._cancelled:
                self.error_occurred.emit(str(exc))
        except Exception as exc:
            logger.exception("TranslationWorker error")
            if not self._cancelled:
                self.error_occurred.emit(str(exc))
