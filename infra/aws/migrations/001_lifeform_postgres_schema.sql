-- LIFEFORM Amazon RDS PostgreSQL Schema Migration (v1 — Cognito/AWS Native)
-- Local-first privacy boundary: medical PDFs and raw lab texts remain encrypted on client devices.
-- This schema stores account preferences, user profile metadata, document SHA-256 provenance,
-- timeline index entries, observation summaries, encrypted backup pointers, and hashed audit events.

BEGIN;

CREATE TABLE IF NOT EXISTS public.account_preferences (
  user_id UUID PRIMARY KEY,
  auth_provider TEXT NOT NULL DEFAULT 'cognito' CHECK (auth_provider = 'cognito'),
  preferred_language TEXT NOT NULL DEFAULT 'en',
  measurement_unit_system TEXT NOT NULL DEFAULT 'metric' CHECK (measurement_unit_system IN ('metric', 'imperial')),
  consent_local_analytics BOOLEAN NOT NULL DEFAULT TRUE,
  consent_ai_explanations BOOLEAN NOT NULL DEFAULT TRUE,
  consent_encrypted_cloud_backup BOOLEAN NOT NULL DEFAULT FALSE,
  consent_updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  deletion_requested_at TIMESTAMPTZ NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.user_profiles (
  user_id UUID PRIMARY KEY REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  display_name TEXT NOT NULL DEFAULT '',
  date_of_birth TEXT NOT NULL DEFAULT '',
  biological_sex_context TEXT NOT NULL DEFAULT 'unspecified'
    CHECK (biological_sex_context IN ('unspecified', 'female', 'male', 'intersex')),
  height_cm DOUBLE PRECISION NULL CHECK (height_cm IS NULL OR (height_cm >= 30 AND height_cm <= 280)),
  weight_kg DOUBLE PRECISION NULL CHECK (weight_kg IS NULL OR (weight_kg >= 1 AND weight_kg <= 500)),
  personal_goals TEXT NOT NULL DEFAULT '',
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.identity_mappings (
  cognito_sub UUID PRIMARY KEY,
  legacy_user_id UUID UNIQUE NOT NULL,
  email_sha256 CHAR(64) NOT NULL,
  migration_method TEXT NOT NULL CHECK (
    migration_method IN ('google_oidc_reconcile', 'cognito_password_reset_import', 'manual_verified')
  ),
  migrated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.medical_record_metadata (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  client_entry_id TEXT NULL,
  category TEXT NOT NULL CHECK (category IN ('lab_report', 'prescription', 'imaging_report', 'clinical_note', 'vital_log', 'other')),
  document_sha256 CHAR(64) NOT NULL,
  page_count INTEGER NOT NULL DEFAULT 1 CHECK (page_count >= 1),
  source_type TEXT NOT NULL CHECK (source_type IN ('pdf_upload', 'image_upload', 'camera_scan', 'device_import')),
  encrypted_s3_key TEXT NULL,
  encryption_format TEXT NOT NULL DEFAULT 'LOCAL_DEVICE_ONLY' CHECK (encryption_format IN ('LOCAL_DEVICE_ONLY', 'LIFEFORM_ENCRYPTED_BACKUP_V1')),
  sync_version INTEGER NOT NULL DEFAULT 1,
  recorded_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_medical_record_metadata_user_date
  ON public.medical_record_metadata (user_id, recorded_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_medical_record_metadata_user_client_id
  ON public.medical_record_metadata (user_id, client_entry_id)
  WHERE client_entry_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.timeline_entries (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  record_metadata_id UUID NULL REFERENCES public.medical_record_metadata(id) ON DELETE SET NULL,
  client_entry_id TEXT NULL,
  entry_category TEXT NOT NULL CHECK (entry_category IN ('lab_report', 'measurement', 'user_note', 'document')),
  source_label TEXT NOT NULL,
  verification_status TEXT NOT NULL CHECK (verification_status IN ('unverified_ocr', 'user_verified', 'manual_entry', 'device_imported')),
  sync_version INTEGER NOT NULL DEFAULT 1,
  occurred_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_timeline_entries_user_occurred
  ON public.timeline_entries (user_id, occurred_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_timeline_entries_user_client_id
  ON public.timeline_entries (user_id, client_entry_id)
  WHERE client_entry_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.extracted_observations (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  record_metadata_id UUID NULL REFERENCES public.medical_record_metadata(id) ON DELETE CASCADE,
  client_entry_id TEXT NULL,
  metric_name TEXT NOT NULL,
  numeric_value DOUBLE PRECISION NULL,
  unit TEXT NULL,
  reference_range TEXT NULL,
  page_number INTEGER NULL CHECK (page_number IS NULL OR page_number >= 1),
  extraction_confidence DOUBLE PRECISION NULL CHECK (extraction_confidence IS NULL OR (extraction_confidence >= 0.0 AND extraction_confidence <= 1.0)),
  verification_status TEXT NOT NULL CHECK (verification_status IN ('unverified_ocr', 'user_verified', 'manual_entry', 'device_imported')),
  sync_version INTEGER NOT NULL DEFAULT 1,
  observed_at TIMESTAMPTZ NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_extracted_observations_user_metric
  ON public.extracted_observations (user_id, metric_name, observed_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS uq_extracted_observations_user_client_id
  ON public.extracted_observations (user_id, client_entry_id)
  WHERE client_entry_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS public.analytics_baseline_snapshots (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  metric_name TEXT NOT NULL,
  window_days INTEGER NOT NULL CHECK (window_days >= 1),
  reading_count INTEGER NOT NULL CHECK (reading_count >= 0),
  mean_value DOUBLE PRECISION NULL,
  min_value DOUBLE PRECISION NULL,
  max_value DOUBLE PRECISION NULL,
  unit TEXT NULL,
  completeness_status TEXT NOT NULL CHECK (completeness_status IN ('insufficient_data', 'partial', 'sufficient')),
  computed_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.encrypted_backup_objects (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  backup_id TEXT NOT NULL,
  s3_bucket TEXT NOT NULL,
  s3_object_key TEXT NOT NULL UNIQUE,
  envelope_format TEXT NOT NULL CHECK (envelope_format = 'LIFEFORM_ENCRYPTED_BACKUP_V1'),
  cipher_algorithm TEXT NOT NULL CHECK (cipher_algorithm = 'AES-256-GCM'),
  kdf_algorithm TEXT NOT NULL CHECK (kdf_algorithm LIKE 'PBKDF2-SHA256%'),
  size_bytes BIGINT NULL CHECK (size_bytes IS NULL OR size_bytes >= 0),
  etag TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_encrypted_backup_objects_user_created
  ON public.encrypted_backup_objects (user_id, created_at DESC);

CREATE TABLE IF NOT EXISTS public.audit_events (
  id BIGSERIAL PRIMARY KEY,
  user_id UUID NULL REFERENCES public.account_preferences(user_id) ON DELETE SET NULL,
  actor_type TEXT NOT NULL CHECK (actor_type IN ('user', 'system', 'lambda_audit')),
  event_type TEXT NOT NULL,
  resource_type TEXT NOT NULL,
  resource_ref_hash CHAR(16) NULL,
  request_id TEXT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_audit_events_user_created
  ON public.audit_events (user_id, created_at DESC);

COMMIT;
