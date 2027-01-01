import { create } from "zustand";
import {
  enqueueDeduplicatedSyncOp,
  fetchRemoteObservationsSnapshot,
  fetchRemoteProfileSnapshot,
  flushPendingSyncQueue,
  mergeMeasurementsDeduplicated,
  type PendingSyncOp,
} from "../lib/accountSync";
import type { MeasurementPoint } from "../lib/analyticsLocal";
import type { AuthSession, AuthUser } from "../lib/cognitoAuth";
import { loadEncryptedVaultItem, saveEncryptedVaultItem, wipeEncryptedVault } from "../lib/cryptoVault";

export interface UserProfile {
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

export interface HealthDocumentRecord {
  id: string;
  fileName: string;
  category: "lab_report" | "prescription" | "imaging_report" | "clinical_note" | "vital_log" | "other";
  uploadedAt: string;
  pageCount: number;
  rawTextPreview: string;
  notes: string;
  extractedItems: {
    fieldId: string;
    name: string;
    value: number | null;
    rawValue: string;
    unit: string;
    referenceRange: string;
    pageNumber: number;
    confidence: number;
    verified: boolean;
  }[];
}

export interface TimelineEvent {
  id: string;
  title: string;
  category: "lab_report" | "measurement" | "user_note" | "document";
  occurredAt: string;
  source: string;
  summary: string;
  verificationStatus: "unverified_ocr" | "user_verified" | "manual_entry" | "device_imported";
}

interface VaultPayload {
  profile: UserProfile;
  measurements: MeasurementPoint[];
  documents: HealthDocumentRecord[];
  timeline: TimelineEvent[];
  pendingSyncQueue?: PendingSyncOp[];
}

const DEFAULT_PROFILE: UserProfile = {
  displayName: "",
  dateOfBirth: "",
  biologicalSexContext: "unspecified",
  heightCm: null,
  weightKg: null,
  unitSystem: "metric",
  preferredLanguage: "en",
  personalGoals: "",
  consentLocalAnalytics: true,
  consentAiExplanations: true,
  consentCloudSync: false,
};

interface LifeFormState {
  session: AuthSession | null;
  user: AuthUser | null;
  localGuestMode: boolean;
  authReady: boolean;
  vaultLoaded: boolean;
  theme: "light" | "dark";
  isOnline: boolean;
  syncStatus: "idle" | "syncing" | "synced" | "offline" | "error";
  syncError: string | null;
  pendingSyncQueue: PendingSyncOp[];
  profile: UserProfile;
  measurements: MeasurementPoint[];
  documents: HealthDocumentRecord[];
  timeline: TimelineEvent[];
  setSession: (session: AuthSession | null) => void;
  setLocalGuestMode: (enabled: boolean) => void;
  setAuthReady: (ready: boolean) => void;
  setOnline: (online: boolean) => void;
  syncWithRemote: () => Promise<void>;
  pullRemoteMetadata: () => Promise<void>;
  toggleTheme: () => void;
  hydrateVault: () => Promise<void>;
  updateProfile: (patch: Partial<UserProfile>) => Promise<void>;
  addMeasurement: (m: MeasurementPoint) => Promise<void>;
  addDocument: (doc: HealthDocumentRecord) => Promise<void>;
  verifyExtractedField: (docId: string, fieldId: string, correctedValue: number, correctedUnit: string) => Promise<void>;
  addTimelineNote: (title: string, summary: string, occurredAt: string) => Promise<void>;
  exportVaultSnapshot: () => VaultPayload;
  restoreVaultSnapshot: (snapshot: VaultPayload) => Promise<void>;
  clearAllLocalData: () => Promise<void>;
}

const VAULT_KEY = "lifeform_primary_vault";

async function persistVault(state: LifeFormState) {
  const payload: VaultPayload = {
    profile: state.profile,
    measurements: state.measurements,
    documents: state.documents,
    timeline: state.timeline,
    pendingSyncQueue: state.pendingSyncQueue,
  };
  await saveEncryptedVaultItem(VAULT_KEY, payload);
}

export const useLifeFormStore = create<LifeFormState>((set, get) => ({
  session: null,
  user: null,
  localGuestMode: false,
  authReady: false,
  vaultLoaded: false,
  theme: "light",
  isOnline: typeof navigator !== "undefined" ? navigator.onLine : true,
  syncStatus: typeof navigator !== "undefined" && !navigator.onLine ? "offline" : "idle",
  syncError: null,
  pendingSyncQueue: [],
  profile: DEFAULT_PROFILE,
  measurements: [],
  documents: [],
  timeline: [],

  setSession: (session) => set({ session, user: session?.user ?? null }),
  setLocalGuestMode: (enabled) => set({ localGuestMode: enabled }),
  setAuthReady: (ready) => set({ authReady: ready }),
  setOnline: (online) =>
    set((s) => ({
      isOnline: online,
      syncStatus: !online ? "offline" : s.pendingSyncQueue.length > 0 ? "idle" : s.syncStatus,
    })),

  syncWithRemote: async () => {
    const state = get();
    if (!state.session || !state.profile.consentCloudSync) return;
    if (state.syncStatus === "syncing") return;
    if (!state.isOnline) {
      set({ syncStatus: "offline" });
      return;
    }
    const snapshot = state.pendingSyncQueue;
    if (snapshot.length === 0) {
      set({ syncStatus: "synced", syncError: null });
      return;
    }
    const snapshotRefs = new Map(snapshot.map((op) => [op.opKey, op]));
    set({ syncStatus: "syncing", syncError: null });
    const res = await flushPendingSyncQueue(snapshot, state.session.access_token);

    // Preserve any concurrent local edits added or updated while flushPendingSyncQueue was awaiting network
    const concurrentEdits = get().pendingSyncQueue.filter((item) => snapshotRefs.get(item.opKey) !== item);
    let mergedRemaining = res.remaining.slice();
    for (const op of concurrentEdits) {
      mergedRemaining = enqueueDeduplicatedSyncOp(mergedRemaining, op);
    }

    set({
      pendingSyncQueue: mergedRemaining,
      syncStatus: res.errorMessage ? "error" : mergedRemaining.length > 0 ? "idle" : "synced",
      syncError: res.errorMessage,
    });
    await persistVault(get());
  },

  pullRemoteMetadata: async () => {
    const state = get();
    if (!state.session || !state.isOnline || !state.profile.consentCloudSync) return;
    set({ syncStatus: "syncing", syncError: null });
    try {
      const [remoteProfile, remoteObs] = await Promise.all([
        fetchRemoteProfileSnapshot(state.session.access_token),
        fetchRemoteObservationsSnapshot(state.session.access_token),
      ]);
      set((s) => {
        const hasUnsyncedProfile = s.pendingSyncQueue.some((op) => op.kind === "profile");
        return {
          profile: remoteProfile && !hasUnsyncedProfile ? { ...s.profile, ...remoteProfile } : s.profile,
          measurements: mergeMeasurementsDeduplicated(s.measurements, remoteObs),
          syncStatus: s.pendingSyncQueue.length > 0 ? "idle" : "synced",
        };
      });
      await persistVault(get());
    } catch (err) {
      set({
        syncStatus: "error",
        syncError: err instanceof Error ? err.message : "Failed to load remote metadata.",
      });
    }
  },

  toggleTheme: () =>
    set((s) => {
      const next = s.theme === "light" ? "dark" : "light";
      if (typeof document !== "undefined") {
        document.documentElement.classList.toggle("dark", next === "dark");
      }
      return { theme: next };
    }),

  hydrateVault: async () => {
    try {
      const saved = await loadEncryptedVaultItem<VaultPayload>(VAULT_KEY);
      if (saved) {
        set({
          profile: { ...DEFAULT_PROFILE, ...saved.profile },
          measurements: saved.measurements ?? [],
          documents: saved.documents ?? [],
          timeline: saved.timeline ?? [],
          pendingSyncQueue: saved.pendingSyncQueue ?? [],
          vaultLoaded: true,
        });
        return;
      }
    } catch {
      // Ignore vault read error on fresh browsers; initialize clean vault
    }
    set({ vaultLoaded: true });
  },

  updateProfile: async (patch) => {
    set((s) => {
      const nextProfile = { ...s.profile, ...patch };
      return {
        profile: nextProfile,
        pendingSyncQueue: nextProfile.consentCloudSync
          ? enqueueDeduplicatedSyncOp(s.pendingSyncQueue, {
              opKey: "profile",
              kind: "profile",
              payload: nextProfile,
            })
          : [],
        syncStatus: nextProfile.consentCloudSync ? s.syncStatus : "idle",
        syncError: nextProfile.consentCloudSync ? s.syncError : null,
      };
    });
    await persistVault(get());
    if (get().session && get().isOnline && get().profile.consentCloudSync) {
      await get().syncWithRemote();
    }
  },

  addMeasurement: async (m) => {
    const event: TimelineEvent = {
      id: `evt-${m.id}`,
      title: `${m.metric_type.replaceAll("_", " ")}: ${m.value} ${m.unit}`,
      category: "measurement",
      occurredAt: m.recorded_at,
      source: m.source,
      summary: `Recorded via ${m.source}`,
      verificationStatus: m.verification_status,
    };
    const sanitizedSourceLabel =
      m.verification_status === "user_verified"
        ? "Verified Measurement"
        : m.verification_status === "device_imported"
          ? "Device Import"
          : "Manual Measurement";
    set((s) => {
      if (!s.profile.consentCloudSync) {
        return {
          measurements: [...s.measurements, m],
          timeline: [event, ...s.timeline],
        };
      }
      let queue = enqueueDeduplicatedSyncOp(s.pendingSyncQueue, {
        opKey: `obs:${m.id}`,
        kind: "observation",
        clientEntryId: m.id,
        metricName: m.metric_type,
        numericValue: m.value,
        unit: m.unit,
        verificationStatus: m.verification_status,
        observedAt: m.recorded_at,
      });
      queue = enqueueDeduplicatedSyncOp(queue, {
        opKey: `tl:${event.id}`,
        kind: "timeline_entry",
        clientEntryId: event.id,
        entryCategory: event.category,
        sourceLabel: sanitizedSourceLabel,
        verificationStatus: event.verificationStatus,
        occurredAt: event.occurredAt,
      });
      return {
        measurements: [...s.measurements, m],
        timeline: [event, ...s.timeline],
        pendingSyncQueue: queue,
      };
    });
    await persistVault(get());
    if (get().session && get().isOnline && get().profile.consentCloudSync) {
      await get().syncWithRemote();
    }
  },

  addDocument: async (doc) => {
    const event: TimelineEvent = {
      id: `doc-${doc.id}`,
      title: `Document: ${doc.fileName}`,
      category: "document",
      occurredAt: doc.uploadedAt,
      source: doc.fileName,
      summary: `${doc.extractedItems.length} candidate field(s) extracted for user review`,
      verificationStatus: doc.extractedItems.some((i) => !i.verified) ? "unverified_ocr" : "user_verified",
    };
    set((s) => {
      if (!s.profile.consentCloudSync) {
        return {
          documents: [doc, ...s.documents],
          timeline: [event, ...s.timeline],
        };
      }
      let queue = enqueueDeduplicatedSyncOp(s.pendingSyncQueue, {
        opKey: `rec:${doc.id}`,
        kind: "record_metadata",
        clientEntryId: doc.id,
        category: doc.category,
        pageCount: Math.max(1, doc.pageCount),
        recordedAt: doc.uploadedAt,
      });
      queue = enqueueDeduplicatedSyncOp(queue, {
        opKey: `tl:${event.id}`,
        kind: "timeline_entry",
        clientEntryId: event.id,
        entryCategory: event.category,
        sourceLabel: "Document Metadata",
        verificationStatus: event.verificationStatus,
        occurredAt: event.occurredAt,
      });
      return {
        documents: [doc, ...s.documents],
        timeline: [event, ...s.timeline],
        pendingSyncQueue: queue,
      };
    });
    await persistVault(get());
    if (get().session && get().isOnline && get().profile.consentCloudSync) {
      await get().syncWithRemote();
    }
  },

  verifyExtractedField: async (docId, fieldId, correctedValue, correctedUnit) => {
    const doc = get().documents.find((d) => d.id === docId);
    const target = doc?.extractedItems.find((i) => i.fieldId === fieldId);
    set((s) => ({
      documents: s.documents.map((d) =>
        d.id !== docId
          ? d
          : {
              ...d,
              extractedItems: d.extractedItems.map((i) =>
                i.fieldId !== fieldId
                  ? i
                  : { ...i, value: correctedValue, unit: correctedUnit, verified: true }
              ),
            }
      ),
    }));
    if (target) {
      const lower = target.name.toLowerCase();
      let metricType: MeasurementPoint["metric_type"] | null = null;
      if (lower.includes("glucose")) metricType = "fasting_glucose_mg_dl";
      else if (lower.includes("hba1c")) metricType = "hba1c_pct";
      else if (lower.includes("cholesterol")) metricType = "total_cholesterol_mg_dl";
      else if (lower.includes("systolic")) metricType = "systolic_mmhg";
      else if (lower.includes("diastolic")) metricType = "diastolic_mmhg";
      else if (lower.includes("heart")) metricType = "heart_rate_bpm";

      if (metricType) {
        await get().addMeasurement({
          id: `verified-${fieldId}`,
          metric_type: metricType,
          value: correctedValue,
          unit: correctedUnit,
          recorded_at: doc?.uploadedAt ?? new Date().toISOString(),
          source: `${doc?.fileName ?? "OCR"} (p.${target.pageNumber})`,
          verification_status: "user_verified",
        });
      }
    }
    await persistVault(get());
  },

  addTimelineNote: async (title, summary, occurredAt) => {
    const evt: TimelineEvent = {
      id: `note-${Date.now()}`,
      title,
      category: "user_note",
      occurredAt,
      source: "Personal Note",
      summary,
      verificationStatus: "manual_entry",
    };
    set((s) => ({
      timeline: [evt, ...s.timeline],
      pendingSyncQueue: s.profile.consentCloudSync
        ? enqueueDeduplicatedSyncOp(s.pendingSyncQueue, {
            opKey: `tl:${evt.id}`,
            kind: "timeline_entry",
            clientEntryId: evt.id,
            entryCategory: evt.category,
            sourceLabel: "Personal Note Metadata",
            verificationStatus: evt.verificationStatus,
            occurredAt: evt.occurredAt,
          })
        : s.pendingSyncQueue,
    }));
    await persistVault(get());
    if (get().session && get().isOnline && get().profile.consentCloudSync) {
      await get().syncWithRemote();
    }
  },

  exportVaultSnapshot: () => {
    const s = get();
    return {
      profile: s.profile,
      measurements: s.measurements,
      documents: s.documents,
      timeline: s.timeline,
    };
  },

  restoreVaultSnapshot: async (snapshot) => {
    set({
      profile: { ...DEFAULT_PROFILE, ...(snapshot.profile ?? {}) },
      measurements: snapshot.measurements ?? [],
      documents: snapshot.documents ?? [],
      timeline: snapshot.timeline ?? [],
    });
    await persistVault(get());
  },

  clearAllLocalData: async () => {
    await wipeEncryptedVault();
    set({
      profile: DEFAULT_PROFILE,
      measurements: [],
      documents: [],
      timeline: [],
      pendingSyncQueue: [],
      syncStatus: "idle",
      syncError: null,
    });
  },
}));
