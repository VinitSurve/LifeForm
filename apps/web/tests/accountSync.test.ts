import { describe, expect, it, vi } from "vitest";
import {
  enqueueDeduplicatedSyncOp,
  flushPendingSyncQueue,
  mergeMeasurementsDeduplicated,
  pushSyncOperation,
  type PendingSyncOp,
} from "../src/lib/accountSync";
import { useLifeFormStore } from "../src/store/useLifeFormStore";

describe("Offline-first PostgreSQL metadata sync, dedup & conflict handling", () => {
  it("deduplicates offline edits before reconnection flush", () => {
    let q: PendingSyncOp[] = [];
    q = enqueueDeduplicatedSyncOp(q, {
      opKey: "profile",
      kind: "profile",
      payload: {
        displayName: "First",
        dateOfBirth: "",
        biologicalSexContext: "unspecified",
        heightCm: 170,
        weightKg: 65,
        unitSystem: "metric",
        preferredLanguage: "en",
        personalGoals: "",
        consentLocalAnalytics: true,
        consentAiExplanations: true,
        consentCloudSync: true,
      },
    });
    q = enqueueDeduplicatedSyncOp(q, {
      opKey: "profile",
      kind: "profile",
      payload: {
        displayName: "Updated Offline",
        dateOfBirth: "",
        biologicalSexContext: "unspecified",
        heightCm: 170,
        weightKg: 66,
        unitSystem: "metric",
        preferredLanguage: "en",
        personalGoals: "",
        consentLocalAnalytics: true,
        consentAiExplanations: true,
        consentCloudSync: true,
      },
    });
    expect(q).toHaveLength(1);
    expect(q[0].kind === "profile" && q[0].payload.weightKg).toBe(66);
  });

  it("never uploads plaintext medical notes/filenames and handles offline failure & 409 conflicts", async () => {
    const recordOp: PendingSyncOp = {
      opKey: "rec:doc-1",
      kind: "record_metadata",
      clientEntryId: "doc-1",
      category: "lab_report",
      pageCount: 2,
      recordedAt: "2027-01-01T10:00:00Z",
    };

    const capturedBodies: string[] = [];
    const fetchMock = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if (init?.body) capturedBodies.push(String(init.body));
      return new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } });
    });

    await pushSyncOperation(recordOp, "access-token-xyz", "http://localhost:8000/api/v1", fetchMock as unknown as typeof fetch);
    expect(capturedBodies).toHaveLength(1);
    expect(capturedBodies[0]).toContain("document_sha256");
    expect(capturedBodies[0]).not.toContain("fileName");
    expect(capturedBodies[0]).not.toContain("rawTextPreview");

    // Reconnection after offline failure retains failed op, then drains on retry; 409 conflict resolves safely
    const obsOp: PendingSyncOp = {
      opKey: "obs:m-1",
      kind: "observation",
      clientEntryId: "m-1",
      metricName: "heart_rate_bpm",
      numericValue: 72,
      unit: "bpm",
      verificationStatus: "user_verified",
      observedAt: "2027-01-01T10:00:00Z",
    };

    const failThenConflict = vi
      .fn()
      .mockRejectedValueOnce(new Error("Network offline"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ message: "Observation version conflict" }), {
          status: 409,
          headers: { "Content-Type": "application/json" },
        })
      );

    const offlineAttempt = await flushPendingSyncQueue(
      [obsOp],
      "access-token-xyz",
      "http://localhost:8000/api/v1",
      failThenConflict as unknown as typeof fetch
    );
    expect(offlineAttempt.remaining).toHaveLength(1);
    expect(offlineAttempt.errorMessage).toContain("offline");

    const conflictAttempt = await flushPendingSyncQueue(
      offlineAttempt.remaining,
      "access-token-xyz",
      "http://localhost:8000/api/v1",
      failThenConflict as unknown as typeof fetch
    );
    expect(conflictAttempt.remaining).toHaveLength(0);
    expect(conflictAttempt.conflictDetected).toBe(true);
  });

  it("merges local and remote measurements without duplicates", () => {
    const merged = mergeMeasurementsDeduplicated(
      [
        {
          id: "m-1",
          metric_type: "heart_rate_bpm",
          value: 74,
          unit: "bpm",
          recorded_at: "2027-01-01T09:00:00Z",
          source: "Local Vault",
          verification_status: "manual_entry",
        },
      ],
      [
        {
          id: "m-1",
          metric_type: "heart_rate_bpm",
          value: 72,
          unit: "bpm",
          recorded_at: "2027-01-01T09:00:00Z",
          source: "RDS Metadata Sync",
          verification_status: "user_verified",
        },
        {
          id: "m-2",
          metric_type: "daily_steps",
          value: 8000,
          unit: "steps",
          recorded_at: "2027-01-02T09:00:00Z",
          source: "RDS Metadata Sync",
          verification_status: "device_imported",
        },
      ]
    );
    expect(merged).toHaveLength(2);
    expect(merged.find((m) => m.id === "m-1")?.value).toBe(74);
  });

  it("blocks cloud queueing without explicit consentCloudSync and scrubs filenames", async () => {
    await useLifeFormStore.getState().clearAllLocalData();
    await useLifeFormStore.getState().addMeasurement({
      id: "m-local-only",
      metric_type: "heart_rate_bpm",
      value: 70,
      unit: "bpm",
      recorded_at: "2027-01-01T08:00:00Z",
      source: "PrivateReport_2027.pdf (p.1)",
      verification_status: "user_verified",
    });
    // Without consentCloudSync, pendingSyncQueue stays empty
    expect(useLifeFormStore.getState().pendingSyncQueue).toHaveLength(0);

    // Enable consent offline -> new measurement queues sanitized sourceLabel (never PDF filename)
    await useLifeFormStore.getState().updateProfile({ consentCloudSync: true });
    await useLifeFormStore.getState().addMeasurement({
      id: "m-consented",
      metric_type: "heart_rate_bpm",
      value: 75,
      unit: "bpm",
      recorded_at: "2027-01-01T09:00:00Z",
      source: "SecretClinicalLab.pdf (p.2)",
      verification_status: "user_verified",
    });
    const serialized = JSON.stringify(useLifeFormStore.getState().pendingSyncQueue);
    expect(serialized).not.toContain("SecretClinicalLab.pdf");
    expect(serialized).toContain("Verified Measurement");
  });
});
