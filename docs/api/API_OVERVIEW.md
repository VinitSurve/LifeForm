# LIFEFORM Versioned API Contract (`/api/v1`)

OpenAPI schema is served dynamically at `/api/v1/openapi.json` (Swagger UI at `/api/v1/docs`).  
All error responses conform to [`packages/contracts/lifeform-domain.json`](../../packages/contracts/lifeform-domain.json):
```json
{
  "error_code": "UNAUTHORIZED | VALIDATION_ERROR | NOT_FOUND | UNPROCESSABLE_ENTITY | INTERNAL_ERROR",
  "message": "Human-readable explanation",
  "details": null,
  "request_id": "uuid"
}
```

## Endpoints
| Method & Path | Auth Required | Purpose |
| :--- | :---: | :--- |
| `GET /api/v1/health` | No | Service health status |
| `GET /api/v1/meta/contracts` | No | Shared domain enums and validation bounds |
| `GET /api/v1/anatomy/catalog` | No | Licensed CC BY 4.0 3D anatomy manifest (`assets/anatomy/manifest.json`) |
| `GET /api/v1/anatomy/systems/{system_id}` | No | Per-system organ list & GLB metadata |
| `POST /api/v1/analytics/baselines` | Bearer JWT | Deterministic BMI context, mean/median/min/max & SciPy linear trend (requires ≥3 dated points) |
| `POST /api/v1/records/extract-ocr` | Bearer JWT | Local PDF/Image OCR returning `unverified_ocr` candidates with page & confidence |
| `POST /api/v1/simulator/what-if` | Bearer JWT | Deterministic Two-Mode (`evidence_based` / `exploratory`) lifestyle calculations |
| `POST /api/v1/ai/explain` | Bearer JWT | Grounded educational explanation distinguishing user facts, unverified OCR, references & interpretation |
