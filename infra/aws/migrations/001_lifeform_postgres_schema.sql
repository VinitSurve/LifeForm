-- LIFEFORM Amazon RDS PostgreSQL Schema Migration (v1)
-- Preserves the local-first, privacy-by-design boundary from supabase/migrations/20270101000000_minimal_account_metadata.sql.
-- IMPORTANT: Do NOT store plaintext medical PDFs, unencrypted clinical notes, or encryption passphrases here.

BEGIN;

CREATE TABLE IF NOT EXISTS public.account_preferences (
  user_id UUID PRIMARY KEY,
  auth_provider TEXT NOT NULL DEFAULT 'supabase' CHECK (auth_provider IN ('supabase', 'cognito')),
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

CREATE TABLE IF NOT EXISTS public.medical_record_metadata (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  category TEXT NOT NULL CHECK (category IN ('lab_report', 'prescription', 'imaging_report', 'clinical_note', 'vital_log', 'other')),
  document_sha256 CHAR(64) NOT NULL,
  page_count INTEGER NOT NULL DEFAULT 1 CHECK (page_count >= 1),
  source_type TEXT NOT NULL CHECK (source_type IN ('pdf_upload', 'image_upload', 'camera_scan', 'device_import')),
  encrypted_s3_key TEXT NULL,
  encryption_format TEXT NOT NULL DEFAULT 'LOCAL_DEVICE_ONLY' CHECK (encryption_format IN ('LOCAL_DEVICE_ONLY', 'LIFEFORM_ENCRYPTED_BACKUP_V1')),
  recorded_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_medical_record_metadata_user_date
  ON public.medical_record_metadata (user_id, recorded_at DESC);

CREATE TABLE IF NOT EXISTS public.timeline_entries (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  record_metadata_id UUID NULL REFERENCES public.medical_record_metadata(id) ON DELETE SET NULL,
  entry_category TEXT NOT NULL CHECK (entry_category IN ('lab_report', 'measurement', 'user_note', 'document')),
  source_label TEXT NOT NULL,
  verification_status TEXT NOT NULL CHECK (verification_status IN ('unverified_ocr', 'user_verified', 'manual_entry', 'device_imported')),
  occurred_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_timeline_entries_user_occurred
  ON public.timeline_entries (user_id, occurred_at DESC);

CREATE TABLE IF NOT EXISTS public.extracted_observations (
  id UUID PRIMARY KEY,
  user_id UUID NOT NULL REFERENCES public.account_preferences(user_id) ON DELETE CASCADE,
  record_metadata_id UUID NULL REFERENCES public.medical_record_metadata(id) ON DELETE CASCADE,
  metric_name TEXT NOT NULL,
  numeric_value DOUBLE PRECISION NULL,
  unit TEXT NULL,
  reference_range TEXT NULL,
  page_number INTEGER NULL CHECK (page_number IS NULL OR page_number >= 1),
  extraction_confidence DOUBLE PRECISION NULL CHECK (extraction_confidence IS NULL OR (extraction_confidence >= 0.0 AND extraction_confidence <= 1.0)),
  verification_status TEXT NOT NULL CHECK (verification_status IN ('unverified_ocr', 'user_verified', 'manual_entry', 'device_imported')),
  observed_at TIMESTAMPTZ NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_extracted_observations_user_metric
  ON public.extracted_observations (user_id, metric_name, observed_at DESC);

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
