# OCR & Local AI Model Evaluation

## 1. OCR Engine Selection: Tesseract vs. PaddleOCR
| Criterion | Tesseract 5 (`pytesseract`) | PaddleOCR |
| :--- | :--- | :--- |
| **License** | Apache 2.0 | Apache 2.0 |
| **Apple Silicon (`arm64`) Setup** | Native Homebrew (`tesseract 5.5.4`), zero heavy ML runtime | Requires PaddlePaddle framework wheels (often fragile on Python 3.14 arm64) |
| **Disk Footprint** | ~30 MB | >500 MB + downloaded inference weights |
| **Selected Default** | **Yes (`tesseract`)** paired with `pypdf` embedded text extraction | Optional future adapter for complex skewed tables |

Every extracted value is tagged `verification_status = "unverified_ocr"` with `document_source`, `page_number`, and `extraction_confidence`, and requires explicit user review before entering personal baselines.

## 2. Local AI Adapter & MedGemma 2 Compatibility
- **Default (`local_grounded`):** Works 100% offline with zero GPU/RAM overhead, structuring `user_provided_facts`, `extracted_unverified_values`, `reference_information`, and `citations` deterministically.
- **Optional Local LLM (`ollama` -> e.g., `medgemma:2b` or quantized medical-capable local GGUF):**
  - **Hardware requirements (16 GB MacBook Air M5):** 2B–4B Q4_K_M quantized models fit comfortably (~2–4 GB unified RAM); 27B+ models exceed comfortable interactive headroom on 16 GB RAM and should NOT be downloaded blindly.
  - **Licence notice:** Gemma/MedGemma weights carry Google's Gemma Terms of Use (free to run locally, subject to Gemma acceptable-use terms—always inspect model card before bundling/redistributing).
  - **Graceful degradation:** If Ollama is offline or unavailable, `ai_adapter.py` automatically falls back to `local_grounded_fallback` so the application never breaks.
