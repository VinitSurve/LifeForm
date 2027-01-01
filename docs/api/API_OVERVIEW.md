# LIFEFORM Versioned API Contract (`/api/v1`)

OpenAPI schema is served dynamically at `/api/v1/openapi.json` (Swagger UI at `/api/v1/docs`).  
All error responses conform to [`packages/contracts/lifeform-domain.json`](../../packages/contracts/lifeform-domain.json):
```json
{
  "error_code": "UNAUTHORIZED | FORBIDDEN | VALIDATION_ERROR | NOT_FOUND | UNPROCESSABLE_ENTITY | ENCRYPTION_REQUIRED | INTERNAL_ERROR",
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
| `GET /api/v1/cloud/status` | No | Public capability summary (zero DB probes or hostname leaks) |
| `GET /api/v1/cloud/diagnostics` | Cognito JWT | Authenticated RDS PostgreSQL pool connectivity check |
| `POST /api/v1/cloud/backup/presign-upload` | Cognito JWT | Size- & SHA256-bound presigned S3 upload for client-encrypted backups |
| `POST /api/v1/cloud/backup/presign-download` | Cognito JWT | User-scoped presigned S3 download for encrypted backups |
| `GET /api/v1/cloud/backups` | Cognito JWT | List authenticated user's S3 encrypted backup objects |
| `DELETE /api/v1/cloud/backups/{backup_id}` | Cognito JWT | Delete authenticated user's S3 encrypted backup object |
| `GET/PUT/DELETE /api/v1/account/profile` | Cognito JWT | Ownership-enforced RDS profile & consent CRUD + deletion |
| `GET/POST/DELETE /api/v1/account/records` | Cognito JWT | Ownership-enforced medical record metadata (SHA-256 provenance only) |
| `GET/POST /api/v1/account/timeline` | Cognito JWT | Ownership-enforced timeline index entries |
| `GET/POST /api/v1/account/observations` | Cognito JWT | Ownership-enforced observation records |
| `POST /api/v1/analytics/baselines` | Cognito JWT | Deterministic BMI context, mean/median/min/max & SciPy linear trend (requires >=3 dated points) |
| `POST /api/v1/records/extract-ocr` | Cognito JWT | Local PDF/Image OCR returning `unverified_ocr` candidates with page & confidence |
| `POST /api/v1/simulator/what-if` | Cognito JWT | Deterministic Two-Mode (`evidence_based` / `exploratory`) lifestyle calculations |
| `POST /api/v1/ai/explain` | Cognito JWT | Grounded educational explanation distinguishing user facts, unverified OCR, references & interpretation |
