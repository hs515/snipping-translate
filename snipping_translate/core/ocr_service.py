import logging
import os
import shutil
from pathlib import Path

import mss
import pytesseract
from PIL import Image, ImageEnhance, ImageFilter
from PyQt6.QtCore import QRect
from PyQt6.QtWidgets import QApplication
from pytesseract import Output

from collections import defaultdict

logger = logging.getLogger(__name__)


class OcrService:
    """Captures a screen region and extracts text with Tesseract."""

    def __init__(self, tesseract_path: str) -> None:
        self._configured_path = tesseract_path
        self._resolved_path: str | None = None
        self.set_tesseract_path(tesseract_path)

    def set_tesseract_path(self, path: str) -> None:
        self._configured_path = path
        resolved = self._resolve_tesseract_path(path)
        self._resolved_path = resolved
        pytesseract.pytesseract.tesseract_cmd = resolved
        logger.info(
            "[TRACE] Tesseract command configured: configured=%s resolved=%s",
            path,
            resolved,
        )

    def _resolve_tesseract_path(self, configured_path: str) -> str:
        """Return the best available tesseract executable path.

        Resolution order:
        1) Explicit configured path if it exists.
        2) Executable from system PATH.
        3) Common Windows install locations.
        4) Original configured value (for downstream error reporting).
        """

        def _is_valid_exe(value: str) -> bool:
            if not value:
                return False
            p = Path(value)
            return p.is_file()

        # 1) user-configured absolute path
        if _is_valid_exe(configured_path):
            return configured_path

        # 2) PATH lookup
        from_path = shutil.which("tesseract")
        if from_path and _is_valid_exe(from_path):
            logger.info("[TRACE] Tesseract found via PATH: %s", from_path)
            return from_path

        # 3) Common Windows locations
        if os.name == "nt":
            candidates = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]
            local_app_data = os.environ.get("LOCALAPPDATA")
            if local_app_data:
                candidates.append(
                    str(Path(local_app_data) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
                )

            for candidate in candidates:
                if _is_valid_exe(candidate):
                    logger.info("[TRACE] Tesseract found in common location: %s", candidate)
                    return candidate

        # 4) fallback to configured value for explicit downstream error
        return configured_path

    def verify_tesseract(self) -> bool:
        try:
            pytesseract.get_tesseract_version()
            logger.info("[TRACE] Tesseract verification: OK (%s)", pytesseract.pytesseract.tesseract_cmd)
            return True
        except Exception:
            logger.exception(
                "[TRACE] Tesseract verification: FAILED (configured=%s resolved=%s)",
                self._configured_path,
                self._resolved_path,
            )
            return False

    def _preprocess_image(self, img: Image.Image) -> Image.Image:
        """Enhance image for better OCR recognition.
        
        Applies aggressive preprocessing:
        - Convert to grayscale for better contrast
        - Enhance contrast significantly
        - Apply adaptive sharpening
        - Resize up if image is small (improves OCR accuracy)
        """
        # Convert to grayscale for better contrast and consistency
        if img.mode != 'L':
            img = img.convert('L')
        
        # Aggressive contrast enhancement (2x)
        enhancer = ImageEnhance.Contrast(img)
        img = enhancer.enhance(2.0)
        
        # Brightness adjustment if needed
        brightness_enhancer = ImageEnhance.Brightness(img)
        img = brightness_enhancer.enhance(1.1)
        
        # Sharpening pass
        img = img.filter(ImageFilter.SHARPEN)
        img = img.filter(ImageFilter.SHARPEN)  # Double sharpen
        
        # Upscale small images (Tesseract works better with larger text)
        width, height = img.size
        if width < 200 or height < 80:
            scale_factor = max(2, min(600 // width, 300 // height)) if width > 0 and height > 0 else 2
            new_width = width * scale_factor
            new_height = height * scale_factor
            img = img.resize((new_width, new_height), Image.Resampling.LANCZOS)
            logger.info(f"[TRACE] Image upscaled: {width}x{height} -> {new_width}x{new_height}")
        
        logger.info("[TRACE] Image preprocessed: grayscale, 2x contrast, brightness, double sharpen")
        return img

    def _logical_to_physical_monitor(self, rect: QRect) -> dict:
        """Convert a Qt logical-pixel rect to physical pixel coords for mss.

        On multi-monitor setups, each screen can have a different DPR.  Qt
        reports the selection rect in logical pixels; mss captures in physical
        pixels.  The mapping is:

            physical_x = screen_origin_x + (rect_x - screen_origin_x) * dpr
            physical_y = screen_origin_y + (rect_y - screen_origin_y) * dpr
            physical_w = rect_width  * dpr
            physical_h = rect_height * dpr

        This preserves the screen's physical origin (which Windows places at
        the same position as the Qt logical origin for each screen).
        """
        screen = QApplication.screenAt(rect.topLeft())
        if screen is None:
            screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio()
        sg = screen.geometry()
        return {
            "left":   round(sg.x() + (rect.left()   - sg.x()) * dpr),
            "top":    round(sg.y() + (rect.top()    - sg.y()) * dpr),
            "width":  round(rect.width()  * dpr),
            "height": round(rect.height() * dpr),
        }

    def capture_and_recognize(self, rect: QRect, ocr_lang: str = "eng") -> tuple[str, int]:
        """Capture the given screen rectangle and return OCR text + source font height.

        Args:
            rect: Region in absolute screen coordinates.
            ocr_lang: Tesseract language code(s), e.g. ``"eng"`` or
                ``"eng+chi_sim"``.
        """
        screen = QApplication.screenAt(rect.topLeft())
        if screen is None:
            screen = QApplication.primaryScreen()
        dpr = screen.devicePixelRatio()

        monitor = self._logical_to_physical_monitor(rect)
        logger.info("[TRACE] OCR capture request: monitor=%s lang=%s", monitor, ocr_lang)

        with mss.mss() as sct:
            screenshot = sct.grab(monitor)
            # mss returns raw BGRA bytes; convert to RGB for Tesseract
            img: Image.Image = Image.frombytes(
                "RGB",
                screenshot.size,
                screenshot.bgra,
                "raw",
                "BGRX",
            )
        
        # Enhance image for better OCR
        img = self._preprocess_image(img)

        data = pytesseract.image_to_data(img, lang=ocr_lang, output_type=Output.DICT)
        
        # Group valid words by their line. 
        # A line's visual font size is best represented by its tallest word.  
        # This prevents tiny words (like commas) from pulling down the median, 
        # and avoids giant multi-line block bounding boxes from inflating it. 
        words_per_line = defaultdict(list)
        for lvl, b, p, l, txt, conf, h in zip(
            data.get("level", []),
            data.get("block_num", []),
            data.get("par_num", []),
            data.get("line_num", []),
            data.get("text", []),
            data.get("conf", []),
            data.get("height", []),
        ):
            try:
                lvl_i = int(lvl)
                if lvl_i != 5:  # Only word-level bounding boxes
                    continue
                conf_v = float(conf)
            except (ValueError, TypeError):
                continue
            if conf_v < 20:  # Lower threshold to capture more text
                continue
            if not str(txt).strip():
                continue
            
            try:
                h_i = int(h)
                if h_i > 0:
                    line_key = (int(b), int(p), int(l))
                    words_per_line[line_key].append(h_i)
            except (ValueError, TypeError):
                pass
                
        heights: list[int] = [max(hw) for hw in words_per_line.values() if hw]

        source_font_px = 0
        if heights:
            heights.sort()
            median_h = heights[len(heights) // 2]
            source_font_px = max(1, round(median_h / max(dpr, 0.1)))

        text: str = pytesseract.image_to_string(
            img, 
            lang=ocr_lang,
            config='--psm 6'  # psm 6: Assume a single uniform block of text
        )
        cleaned = text.strip()
        logger.info(
            "[TRACE] OCR complete: chars=%d source_font_px=%d samples=%d median_physical=%d dpr=%.2f raw_text_len=%d",
            len(cleaned),
            source_font_px,
            len(heights),
            heights[len(heights) // 2] if heights else 0,
            dpr,
            len(text) if text else 0,
        )
        if not cleaned:
            logger.warning(
                "[TRACE] OCR returned no text. Raw: %r. Data entries: %d",
                text[:200] if text else "",
                len(data.get("text", []))
            )
        return cleaned, source_font_px
