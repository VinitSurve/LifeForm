"""Local OCR extraction endpoint with source, page & confidence traceability."""

from pathlib import Path
from fastapi import APIRouter, Depends, File, UploadFile

from app.core.auth import AuthenticatedUser, get_current_user
from app.core.errors import LifeFormError
from app.schemas.domain import OCRExtractionResponse
from app.services.ocr import extract_medical_document

router = APIRouter(prefix="/records", tags=["records"])

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
ALLOWED_EXTENSIONS = (".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif")


@router.post("/extract-ocr", response_model=OCRExtractionResponse)
async def extract_ocr_document(
    file: UploadFile = File(...),
    _user: AuthenticatedUser = Depends(get_current_user),
) -> OCRExtractionResponse:
    raw_name = (file.filename or "upload").replace("\\", "/")
    filename = Path(raw_name).name.strip() or "upload"
    if not filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise LifeFormError(
            400,
            "VALIDATION_ERROR",
            f"Unsupported file type. Allowed: {', '.join(ALLOWED_EXTENSIONS)}",
        )
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise LifeFormError(400, "VALIDATION_ERROR", "File exceeds maximum 15 MB limit.")
    return extract_medical_document(filename, content)
