# LIFEFORM — Cross-Platform Ownership & Synchronization Model

## 1. Identity & Ownership Boundary
- **Shared Identity:** Web, Android, and iOS authenticate users against one Amazon Cognito User Pool (`ap-south-1`).
- **API Authorization:** All authenticated FastAPI endpoints verify Cognito OAuth 2.0 **access tokens** (`token_use="access"`, RS256 JWKS, `iss`, `client_id`, `exp`, `scope`). ID tokens (`token_use="id"`) remain strictly on client apps for identity/email UI display.
- **Row Ownership:** Every PostgreSQL record in `account_preferences`, `user_profiles`, `medical_record_metadata`, `timeline_entries`, `extracted_observations`, and `encrypted_backup_objects`, plus every S3 prefix (`backups/{cognito_sub}/...`), is scoped exclusively to the verified Cognito `sub` UUID. Cross-user queries or mutations return `403`/`404`.

## 2. Local-First Privacy & Sync Payload Separation
| Client Storage (Encrypted at Rest) | Cloud Sync (`RDS PostgreSQL`) | Cloud Backup (`Private S3`) |
| :--- | :--- | :--- |
| Full medical PDFs, images, OCR raw previews, file names, clinical free-text notes (IndexedDB AES-GCM / Android Keystore / iOS CryptoKit) | De-identified metadata only (`category`, `document_sha256`, `page_count`, `recorded_at`), numeric observations/units/verification status, timeline categories, and consent preferences | Full encrypted snapshot bundle (`LIFEFORM_ENCRYPTED_BACKUP_V1`, PBKDF2-SHA256 + AES-256-GCM, passphrases kept strictly on client) |

## 3. Deduplication & Conflict Handling
- **Idempotent Writes:** Every client-originated record, timeline entry, and observation assigns a stable `client_entry_id`. PostgreSQL enforces partial unique indexes `UNIQUE (user_id, client_entry_id)` so repeated offline retries or reconnection flushes never duplicate records.
- **Optimistic Concurrency (`sync_version`):** Update operations (`PUT /api/v1/account/timeline/{id}`, `/observations/{id}`) check `expected_version`. Stale updates return HTTP `409 CONFLICT` so clients never silently overwrite newer remote state.
- **Verification Limitation:** Local pytest, Vitest, Gradle, XCTest, and single-machine PostgreSQL tests verify deduplication, offline queueing, `409` conflict handling, and cross-user isolation locally; **live multi-device synchronization is not verified until RDS PostgreSQL and Cognito User Pool endpoints are provisioned**.
