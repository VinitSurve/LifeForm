"""Synthetic OCR extraction, traceability, and validation tests."""

import io
from PIL import Image, ImageDraw, ImageFont


def _make_synthetic_lab_png() -> bytes:
    img = Image.new("RGB", (900, 320), color="white")
    draw = ImageDraw.Draw(img)
    font = ImageFont.load_default(size=24)
    lines = [
        "SYNTHETIC LAB REPORT",
        "Fasting Blood Glucose: 94 mg/dL Ref: 70-99",
        "HbA1c: 5.4 % Ref: 4.0-5.6",
        "Blood Pressure: 118/76 mmHg",
    ]
    y = 25
    for line in lines:
        draw.text((25, y), line, fill="black", font=font)
        y += 60
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_ocr_extracts_unverified_values_with_traceability(auth_client):
    png_bytes = _make_synthetic_lab_png()
    res = auth_client.post(
        "/api/v1/records/extract-ocr",
        files={"file": ("synthetic_lab.png", png_bytes, "image/png")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["requires_user_review"] is True
    assert body["page_count"] == 1
    assert len(body["extracted_values"]) >= 2
    for item in body["extracted_values"]:
        assert item["verification_status"] == "unverified_ocr"
        assert item["document_source"] == "synthetic_lab.png"
        assert item["page_number"] == 1
        assert 0.0 <= item["extraction_confidence"] <= 1.0


def test_ocr_rejects_unsupported_extension(auth_client):
    res = auth_client.post(
        "/api/v1/records/extract-ocr",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert res.status_code == 400
    assert res.json()["error_code"] == "VALIDATION_ERROR"
