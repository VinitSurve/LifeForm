"""Local OCR extraction with mandatory user review, page traceability & confidence scoring."""

import io
import re
from uuid import uuid4
import warnings

from PIL import Image
from pypdf import PdfReader

# Guard against decompression-bomb image DoS attacks (caps image decoding strictly to 25 MP)
MAX_IMAGE_PIXELS = 25_000_000
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS


def _open_safe_image(raw_bytes: bytes) -> Image.Image:
    """Open an image and enforce the strict 25 MP dimension guard before RGB conversion."""
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        img = Image.open(io.BytesIO(raw_bytes))
        width, height = img.size
        if width * height > MAX_IMAGE_PIXELS:
            raise ValueError("Image exceeds 25 megapixel safety limit.")
        return img.convert("RGB")

try:
    import pytesseract
except ImportError:
    pytesseract = None  # type: ignore[assignment]

from app.core.errors import LifeFormError
from app.schemas.domain import ExtractedLabValue, OCRExtractionResponse

# Conservative pattern matchers for common lab markers & vitals
LAB_PATTERNS: list[tuple[str, re.Pattern[str], str]] = [
    (
        "Fasting Blood Glucose",
        re.compile(r"(?:fasting\s*(?:blood\s*)?(?:glucose|sugar)|fbs)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(mg/dL|mmol/L)?", re.I),
        "mg/dL",
    ),
    (
        "HbA1c",
        re.compile(r"(?:hba1c|glycated\s*hemoglobin|a1c)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(%)?", re.I),
        "%",
    ),
    (
        "Total Cholesterol",
        re.compile(r"(?:total\s*cholesterol)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(mg/dL|mmol/L)?", re.I),
        "mg/dL",
    ),
    (
        "Hemoglobin",
        re.compile(r"(?:hemoglobin|hb)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(g/dL|g/L)?", re.I),
        "g/dL",
    ),
    (
        "Heart Rate",
        re.compile(r"(?:heart\s*rate|pulse)\s*[:\-]?\s*(\d+(?:\.\d+)?)\s*(bpm)?", re.I),
        "bpm",
    ),
]

BP_PATTERN = re.compile(
    r"(?:blood\s*pressure|bp)\s*[:\-]?\s*(\d{2,3})\s*/\s*(\d{2,3})\s*(mmHg)?", re.I
)
REF_RANGE_PATTERN = re.compile(r"(?:ref(?:erence)?\s*(?:range)?\s*[:\-]?\s*)(\d+(?:\.\d+)?\s*[-–]\s*\d+(?:\.\d+)?)", re.I)


def _extract_values_from_text(
    text: str, document_name: str, page_number: int, base_confidence: float
) -> list[ExtractedLabValue]:
    items: list[ExtractedLabValue] = []
    for line in text.splitlines():
        clean = line.strip()
        if not clean:
            continue
        ref_match = REF_RANGE_PATTERN.search(clean)
        ref_range = ref_match.group(1) if ref_match else None

        bp_match = BP_PATTERN.search(clean)
        if bp_match:
            sys_val, dia_val, unit = bp_match.group(1), bp_match.group(2), bp_match.group(3) or "mmHg"
            items.append(
                ExtractedLabValue(
                    field_id=str(uuid4()),
                    name="Blood Pressure (Systolic)",
                    value=float(sys_val),
                    raw_value=f"{sys_val}/{dia_val}",
                    unit=unit,
                    reference_range=ref_range,
                    document_source=document_name,
                    page_number=page_number,
                    extraction_confidence=round(base_confidence, 2),
                )
            )
            items.append(
                ExtractedLabValue(
                    field_id=str(uuid4()),
                    name="Blood Pressure (Diastolic)",
                    value=float(dia_val),
                    raw_value=f"{sys_val}/{dia_val}",
                    unit=unit,
                    reference_range=ref_range,
                    document_source=document_name,
                    page_number=page_number,
                    extraction_confidence=round(base_confidence, 2),
                )
            )
            continue

        for label, pattern, default_unit in LAB_PATTERNS:
            m = pattern.search(clean)
            if m:
                raw_num = m.group(1)
                unit = m.group(2) or default_unit
                items.append(
                    ExtractedLabValue(
                        field_id=str(uuid4()),
                        name=label,
                        value=float(raw_num),
                        raw_value=m.group(0).strip(),
                        unit=unit,
                        reference_range=ref_range,
                        document_source=document_name,
                        page_number=page_number,
                        extraction_confidence=round(base_confidence, 2),
                    )
                )
    return items


def extract_medical_document(filename: str, content_bytes: bytes) -> OCRExtractionResponse:
    """Extract text and candidate values from PDF or image locally without uploading anywhere."""
    lower = filename.lower()
    if not content_bytes:
        raise LifeFormError(400, "VALIDATION_ERROR", "Uploaded file is empty.")

    if lower.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(content_bytes))
        except Exception as exc:
            raise LifeFormError(400, "VALIDATION_ERROR", "Invalid PDF document.") from exc

        all_text_parts: list[str] = []
        extracted: list[ExtractedLabValue] = []
        for idx, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                all_text_parts.append(page_text)
                extracted.extend(_extract_values_from_text(page_text, filename, idx, 0.88))
            else:
                # Try embedded image OCR if PDF page has raster images
                for img_obj in getattr(page, "images", []):
                    try:
                        img = _open_safe_image(img_obj.data)
                        ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                        confs = [int(c) for c in ocr_data.get("conf", []) if str(c).lstrip("-").isdigit() and int(c) >= 0]
                        avg_conf = (sum(confs) / len(confs) / 100.0) if confs else 0.65
                        txt = pytesseract.image_to_string(img)
                        all_text_parts.append(txt)
                        extracted.extend(_extract_values_from_text(txt, filename, idx, avg_conf))
                    except Exception:
                        continue

        full_text = "\n".join(all_text_parts).strip()
        return OCRExtractionResponse(
            document_name=filename,
            file_type="pdf",
            page_count=len(reader.pages),
            ocr_engine="pypdf+tesseract",
            raw_text_preview=full_text[:1200],
            extracted_values=extracted,
        )

    try:
        img = _open_safe_image(content_bytes)
    except Exception as exc:
        raise LifeFormError(400, "VALIDATION_ERROR", "Unsupported, oversized (>25 MP), or corrupted image file.") from exc

    if pytesseract is None:
        return OCRExtractionResponse(
            document_name=filename,
            file_type="image",
            page_count=1,
            ocr_engine="tesseract_unavailable",
            raw_text_preview="Server Tesseract OCR binary is unavailable in this serverless runtime; use client-side OCR or manual entry.",
            extracted_values=[],
        )

    try:
        ocr_data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
        confs = [int(c) for c in ocr_data.get("conf", []) if str(c).lstrip("-").isdigit() and int(c) >= 0]
        avg_conf = (sum(confs) / len(confs) / 100.0) if confs else 0.65
        txt = pytesseract.image_to_string(img).strip()
        engine = "tesseract"
    except Exception:
        txt = ""
        avg_conf = 0.0
        engine = "tesseract_unavailable"

    extracted = _extract_values_from_text(txt, filename, 1, avg_conf) if txt else []
    return OCRExtractionResponse(
        document_name=filename,
        file_type="image",
        page_count=1,
        ocr_engine=engine,
        raw_text_preview=txt[:1200] if txt else "Image uploaded; confirm or enter values manually below.",
        extracted_values=extracted,
    )
