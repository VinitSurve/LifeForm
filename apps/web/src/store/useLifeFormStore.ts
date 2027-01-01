import { create } from "zustand";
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
};

interface LifeFormState {
  session: AuthSession | null;
  user: AuthUser | null;
  localGuestMode: boolean;
  authReady: boolean;
  vaultLoaded: boolean;
  theme: "light" | "dark";
  isOnline: boolean;
  profile: UserProfile;
  measurements: MeasurementPoint[];
  documents: HealthDocumentRecord[];
  timeline: TimelineEvent[];
  setSession: (session: AuthSession | null) => void;
  setLocalGuestMode: (enabled: boolean) => void;
  setAuthReady: (ready: boolean) => void;
  setOnline: (online: boolean) => void;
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
  profile: DEFAULT_PROFILE,
  measurements: [],
  documents: [],
  timeline: [],

  setSession: (session) => set({ session, user: session?.user ?? null }),
  setLocalGuestMode: (enabled) => set({ localGuestMode: enabled }),
  setAuthReady: (ready) => set({ authReady: ready }),
  setOnline: (online) => set({ isOnline: online }),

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
    set((s) => ({ profile: { ...s.profile, ...patch } }));
    await persistVault(get());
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
    set((s) => ({
      measurements: [...s.measurements, m],
      timeline: [event, ...s.timeline],
    }));
    await persistVault(get());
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
    set((s) => ({
      documents: [doc, ...s.documents],
      timeline: [event, ...s.timeline],
    }));
    await persistVault(get());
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
    set((s) => ({ timeline: [evt, ...s.timeline] }));
    await persistVault(get());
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
    });
  },
}));
