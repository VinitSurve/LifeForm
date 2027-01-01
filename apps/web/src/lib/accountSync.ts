/**
 * Ownership-enforced, deduplicated local-first PostgreSQL metadata sync client.
 * - Preserves encrypted local vault as primary source of truth.
 * - Syncs ONLY minimal metadata/numeric values/verification status (NEVER raw medical PDFs, filenames, or OCR text previews).
 * - Deduplicates queued offline operations via deterministic opKey & server client_entry_id.
 */

import type { MeasurementPoint } from "./analyticsLocal";

const DEFAULT_API_BASE =
  (import.meta.env.VITE_API_BASE_URL as string | undefined) || "http://localhost:8000/api/v1";

export interface SyncProfilePayload {
  displayName: string;
  dateOfBirth: string;
  biologicalSexContext: "unspecified" | "female" | "male" | "intersex";
  heightCm: number | null;
  weightKg: number | null;
  unitSystem: "metric" | "imperial";
  preferredLanguage: string;
  personalGoals: string;
  consentLocalAnalytics: boolean;
  consentAiExplanations: boolean;
  consentCloudSync: boolean;
}

export type PendingSyncOp =
  | {
      opKey: "profile";
      kind: "profile";
      payload: SyncProfilePayload;
    }
  | {
      opKey: string;
      kind: "record_metadata";
      clientEntryId: string;
      category: "lab_report" | "prescription" | "imaging_report" | "clinical_note" | "vital_log" | "other";
      pageCount: number;
      recordedAt: string;
    }
  | {
      opKey: string;
      kind: "timeline_entry";
      clientEntryId: string;
      entryCategory: "lab_report" | "measurement" | "user_note" | "document";
      sourceLabel: string;
      verificationStatus: "unverified_ocr" | "user_verified" | "manual_entry" | "device_imported";
      occurredAt: string;
    }
  | {
      opKey: string;
      kind: "observation";
      clientEntryId: string;
      metricName: string;
      numericValue: number | null;
      unit: string;
      verificationStatus: "unverified_ocr" | "user_verified" | "manual_entry" | "device_imported";
      observedAt: string;
    };

export class SyncHttpError extends Error {
  status: number;
  errorCode: string;
  constructor(status: number, errorCode: string, message: string) {
    super(message);
    this.status = status;
    this.errorCode = errorCode;
  }
}

export function enqueueDeduplicatedSyncOp(queue: PendingSyncOp[], op: PendingSyncOp): PendingSyncOp[] {
  const idx = queue.findIndex((item) => item.opKey === op.opKey);
  if (idx === -1) {
    return [...queue, op];
  }
  const next = queue.slice();
  next[idx] = op;
  return next;
}

export async function computeSha256Hex(text: string): Promise<string> {
  const bytes = new TextEncoder().encode(text);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

async function apiRequest(
  url: string,
  method: "GET" | "POST" | "PUT" | "DELETE",
  token: string,
  body?: unknown,
  fetchFn: typeof fetch = fetch
): Promise<Response> {
  const res = await fetchFn(url, {
    method,
    headers: {
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      Authorization: `Bearer ${token}`,
    },
    ...(body !== undefined ? { body: JSON.stringify(body) } : {}),
  });
  if (!res.ok) {
    const err = (await res.json().catch(() => ({}))) as { error_code?: string; message?: string };
    throw new SyncHttpError(
      res.status,
      err.error_code || "SYNC_ERROR",
      err.message || `Sync failed with HTTP ${res.status}.`
    );
  }
  return res;
}

export async function pushSyncOperation(
  op: PendingSyncOp,
  token: string,
  apiBase: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<void> {
  if (op.kind === "profile") {
    await apiRequest(
      `${apiBase}/account/profile`,
      "PUT",
      token,
      {
        display_name: op.payload.displayName,
        date_of_birth: op.payload.dateOfBirth,
        biological_sex_context: op.payload.biologicalSexContext,
        height_cm: op.payload.heightCm,
        weight_kg: op.payload.weightKg,
        unit_system: op.payload.unitSystem,
        preferred_language: op.payload.preferredLanguage,
        personal_goals: op.payload.personalGoals,
        consent_local_analytics: op.payload.consentLocalAnalytics,
        consent_ai_explanations: op.payload.consentAiExplanations,
      },
      fetchFn
    );
    return;
  }

  if (op.kind === "record_metadata") {
    // Only cryptographic digest + minimal category/date; never sends fileName, rawTextPreview, or notes
    const sha256 = await computeSha256Hex(`${op.clientEntryId}|${op.category}|${op.recordedAt}|${op.pageCount}`);
    await apiRequest(
      `${apiBase}/account/records`,
      "POST",
      token,
      {
        client_entry_id: op.clientEntryId,
        category: op.category,
        document_sha256: sha256,
        page_count: op.pageCount,
        source_type: "pdf_upload",
        encryption_format: "LOCAL_DEVICE_ONLY",
        recorded_at: op.recordedAt,
      },
      fetchFn
    );
    return;
  }

  if (op.kind === "timeline_entry") {
    await apiRequest(
      `${apiBase}/account/timeline`,
      "POST",
      token,
      {
        client_entry_id: op.clientEntryId,
        entry_category: op.entryCategory,
        source_label: op.sourceLabel,
        verification_status: op.verificationStatus,
        occurred_at: op.occurredAt,
      },
      fetchFn
    );
    return;
  }

  await apiRequest(
    `${apiBase}/account/observations`,
    "POST",
    token,
    {
      client_entry_id: op.clientEntryId,
      metric_name: op.metricName,
      numeric_value: op.numericValue,
      unit: op.unit,
      verification_status: op.verificationStatus,
      observed_at: op.observedAt,
    },
    fetchFn
  );
}

export async function flushPendingSyncQueue(
  queue: PendingSyncOp[],
  token: string,
  apiBase: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<{
  remaining: PendingSyncOp[];
  syncedCount: number;
  conflictDetected: boolean;
  errorMessage: string | null;
}> {
  const remaining: PendingSyncOp[] = [];
  let syncedCount = 0;
  let conflictDetected = false;
  let errorMessage: string | null = null;

  for (let i = 0; i < queue.length; i++) {
    const op = queue[i];
    try {
      await pushSyncOperation(op, token, apiBase, fetchFn);
      syncedCount += 1;
    } catch (err) {
      if (err instanceof SyncHttpError && err.status === 409) {
        // Conflict: discard stale op or surface conflict explicitly without duplicating
        conflictDetected = true;
        errorMessage = err.message;
        continue;
      }
      errorMessage = err instanceof Error ? err.message : "Failed to synchronize with backend API.";
      remaining.push(...queue.slice(i));
      break;
    }
  }

  return { remaining, syncedCount, conflictDetected, errorMessage };
}

export async function fetchRemoteProfileSnapshot(
  token: string,
  apiBase: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<Partial<SyncProfilePayload> | null> {
  const res = await apiRequest(`${apiBase}/account/profile`, "GET", token, undefined, fetchFn);
  const data = (await res.json()) as Record<string, unknown>;
  return {
    displayName: typeof data.display_name === "string" ? data.display_name : "",
    dateOfBirth: typeof data.date_of_birth === "string" ? data.date_of_birth : "",
    biologicalSexContext:
      (data.biological_sex_context as SyncProfilePayload["biologicalSexContext"]) || "unspecified",
    heightCm: typeof data.height_cm === "number" ? data.height_cm : null,
    weightKg: typeof data.weight_kg === "number" ? data.weight_kg : null,
    unitSystem: data.unit_system === "imperial" ? "imperial" : "metric",
    preferredLanguage: typeof data.preferred_language === "string" ? data.preferred_language : "en",
    personalGoals: typeof data.personal_goals === "string" ? data.personal_goals : "",
    consentLocalAnalytics: Boolean(data.consent_local_analytics ?? true),
    consentAiExplanations: Boolean(data.consent_ai_explanations ?? true),
  };
}

export async function fetchRemoteObservationsSnapshot(
  token: string,
  apiBase: string = DEFAULT_API_BASE,
  fetchFn: typeof fetch = fetch
): Promise<MeasurementPoint[]> {
  const res = await apiRequest(`${apiBase}/account/observations`, "GET", token, undefined, fetchFn);
  const data = (await res.json()) as { items?: Array<Record<string, unknown>> };
  return (data.items ?? [])
    .filter((item) => typeof item.numeric_value === "number")
    .map((item) => ({
      id: String(item.client_entry_id || item.id),
      metric_type: String(item.metric_name || "heart_rate_bpm") as MeasurementPoint["metric_type"],
      value: Number(item.numeric_value),
      unit: String(item.unit || ""),
      recorded_at: String(item.observed_at || new Date().toISOString()),
      source: "RDS Metadata Sync",
      verification_status:
        (item.verification_status as MeasurementPoint["verification_status"]) || "user_verified",
    }));
}

export function mergeMeasurementsDeduplicated(
  local: MeasurementPoint[],
  remote: MeasurementPoint[]
): MeasurementPoint[] {
  const map = new Map<string, MeasurementPoint>();
  for (const item of remote) map.set(item.id, item);
  for (const item of local) map.set(item.id, item);
  return Array.from(map.values()).sort((a, b) => a.recorded_at.localeCompare(b.recorded_at));
}
