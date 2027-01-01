import React, { useState } from "react";
import { Cloud, Download, RefreshCw, ShieldCheck, Trash2, Upload } from "lucide-react";
import {
  deleteEncryptedVaultBackup,
  downloadAndDecryptVaultBackup,
  listEncryptedVaultBackups,
  uploadEncryptedVaultBackup,
  type RemoteBackupItem,
} from "../lib/cloudBackup";
import { createEncryptedBackupBundle, restoreEncryptedBackupBundle } from "../lib/cryptoVault";
import { useLifeFormStore } from "../store/useLifeFormStore";

export const ProfilePage: React.FC = () => {
  const {
    profile,
    session,
    isOnline,
    syncStatus,
    syncError,
    pendingSyncQueue,
    updateProfile,
    syncWithRemote,
    exportVaultSnapshot,
    restoreVaultSnapshot,
    clearAllLocalData,
  } = useLifeFormStore();
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [passphrase, setPassphrase] = useState("");
  const [backupStatus, setBackupStatus] = useState<string | null>(null);
  const [cloudBackups, setCloudBackups] = useState<RemoteBackupItem[]>([]);
  const [cloudBusy, setCloudBusy] = useState(false);

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (session && isOnline) {
      await syncWithRemote();
      setSavedMsg("Saved in local AES-GCM vault and synced profile metadata.");
    } else {
      setSavedMsg("Saved securely in local AES-GCM vault (queued for metadata sync when online).");
    }
    setTimeout(() => setSavedMsg(null), 3500);
  };

  const handleExportBackup = async () => {
    setBackupStatus(null);
    try {
      const jsonStr = await createEncryptedBackupBundle(exportVaultSnapshot(), passphrase);
      const blob = new Blob([jsonStr], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `lifeform-encrypted-backup-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setBackupStatus("Encrypted backup downloaded.");
      setPassphrase("");
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Backup export failed.");
    }
  };

  const handleRestoreBackup = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBackupStatus(null);
    try {
      const text = await file.text();
      const restored = await restoreEncryptedBackupBundle<ReturnType<typeof exportVaultSnapshot>>(text, passphrase);
      await restoreVaultSnapshot(restored);
      setBackupStatus("Encrypted backup decrypted and restored locally.");
      setPassphrase("");
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Failed to decrypt backup (check passphrase).");
    } finally {
      e.target.value = "";
    }
  };

  const handleDeleteLocal = async () => {
    await clearAllLocalData();
    setBackupStatus("All local encrypted records and profile data wiped from this browser.");
  };

  const handleCloudUpload = async () => {
    if (!session) return;
    setBackupStatus(null);
    setCloudBusy(true);
    try {
      const backupId = `vault_${new Date().toISOString().replace(/[^0-9]/g, "").slice(0, 14)}`;
      const uploaded = await uploadEncryptedVaultBackup(exportVaultSnapshot(), passphrase, backupId, session.access_token);
      setBackupStatus(`Encrypted backup stored privately in S3 (${uploaded.objectKey}). Passphrase never leaves this browser.`);
      setPassphrase("");
      const items = await listEncryptedVaultBackups(session.access_token);
      setCloudBackups(items);
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Encrypted S3 backup upload failed.");
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCloudRefresh = async () => {
    if (!session) return;
    setCloudBusy(true);
    try {
      const items = await listEncryptedVaultBackups(session.access_token);
      setCloudBackups(items);
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Unable to list encrypted S3 backups.");
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCloudRestore = async (backupId: string) => {
    if (!session) return;
    setCloudBusy(true);
    try {
      const restored = await downloadAndDecryptVaultBackup<ReturnType<typeof exportVaultSnapshot>>(
        backupId,
        passphrase,
        session.access_token
      );
      await restoreVaultSnapshot(restored);
      setBackupStatus(`Decrypted and restored backup '${backupId}' into local IndexedDB vault.`);
      setPassphrase("");
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Failed to decrypt S3 backup (verify passphrase).");
    } finally {
      setCloudBusy(false);
    }
  };

  const handleCloudDelete = async (backupId: string) => {
    if (!session) return;
    setCloudBusy(true);
    try {
      await deleteEncryptedVaultBackup(backupId, session.access_token);
      setCloudBackups((prev) => prev.filter((b) => b.backup_id !== backupId));
      setBackupStatus(`Deleted encrypted S3 backup '${backupId}'.`);
    } catch (err) {
      setBackupStatus(err instanceof Error ? err.message : "Failed to delete S3 backup.");
    } finally {
      setCloudBusy(false);
    }
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Profile, Consent & Privacy</h1>
        <p className="text-sm text-[var(--lf-text-muted)]">
          Minimal data collection. You control units, consent flags, encrypted backups, and complete data deletion.
        </p>
      </div>

      <form onSubmit={handleSave} className="lf-card p-6 space-y-4">
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold mb-1">Display Name</label>
            <input
              type="text"
              value={profile.displayName}
              onChange={(e) => updateProfile({ displayName: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Date of Birth</label>
            <input
              type="date"
              value={profile.dateOfBirth}
              onChange={(e) => updateProfile({ dateOfBirth: e.target.value })}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Height (cm)</label>
            <input
              type="number"
              min={40}
              max={260}
              value={profile.heightCm ?? ""}
              onChange={(e) => updateProfile({ heightCm: e.target.value ? Number(e.target.value) : null })}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Weight (kg)</label>
            <input
              type="number"
              min={2}
              max={450}
              step="0.1"
              value={profile.weightKg ?? ""}
              onChange={(e) => updateProfile({ weightKg: e.target.value ? Number(e.target.value) : null })}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Optional Biological Context (Anatomy Reference)</label>
            <select
              value={profile.biologicalSexContext}
              onChange={(e) =>
                updateProfile({
                  biologicalSexContext: e.target.value as "unspecified" | "female" | "male" | "intersex",
                })
              }
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            >
              <option value="unspecified">Prefer not to specify</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="intersex">Intersex</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold mb-1">Preferred Units</label>
            <select
              value={profile.unitSystem}
              onChange={(e) => updateProfile({ unitSystem: e.target.value as "metric" | "imperial" })}
              className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
            >
              <option value="metric">Metric (kg, cm, mg/dL)</option>
              <option value="imperial">Imperial (lb, in)</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block text-xs font-semibold mb-1">Personal Health Goals</label>
          <input
            type="text"
            placeholder="e.g., Consistent 8,000 daily steps and regular sleep schedule"
            value={profile.personalGoals}
            onChange={(e) => updateProfile({ personalGoals: e.target.value })}
            className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
        </div>

        <div className="pt-2 space-y-2 border-t border-[var(--lf-border)]">
          <label className="flex items-center gap-2.5 text-xs">
            <input
              type="checkbox"
              checked={profile.consentLocalAnalytics}
              onChange={(e) => updateProfile({ consentLocalAnalytics: e.target.checked })}
            />
            <span>Consent to deterministic local baseline & trend calculations</span>
          </label>
          <label className="flex items-center gap-2.5 text-xs">
            <input
              type="checkbox"
              checked={profile.consentAiExplanations}
              onChange={(e) => updateProfile({ consentAiExplanations: e.target.checked })}
            />
            <span>Consent to grounded educational AI explanations (never diagnoses)</span>
          </label>
          <label className="flex items-center gap-2.5 text-xs">
            <input
              type="checkbox"
              checked={profile.consentCloudSync}
              onChange={(e) => updateProfile({ consentCloudSync: e.target.checked })}
            />
            <span>
              Consent to optional de-identified cloud metadata sync (Amazon RDS; excludes PDFs &amp; raw notes)
            </span>
          </label>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button type="submit" className="px-4 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold">
            Save Profile
          </button>
          {session && (
            <button
              type="button"
              disabled={!isOnline || syncStatus === "syncing"}
              onClick={() => void syncWithRemote()}
              className="px-3 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold disabled:opacity-50"
            >
              {syncStatus === "syncing"
                ? "Syncing Metadata…"
                : `Sync Metadata (${pendingSyncQueue.length} pending)`}
            </button>
          )}
          <span className="text-[11px] text-[var(--lf-text-muted)]">
            {!isOnline
              ? "Offline mode — encrypted locally"
              : syncStatus === "synced"
                ? "Cloud metadata synced"
                : syncStatus === "error" && syncError
                  ? `Sync error: ${syncError}`
                  : "Local-first vault active"}
          </span>
          {savedMsg && <span className="text-xs text-emerald-600">{savedMsg}</span>}
        </div>
      </form>

      {/* Encrypted Export & Wipe */}
      <div className="lf-card p-6 space-y-4">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="w-4 h-4 text-emerald-600" />
          <span>Encrypted Backup & Local Vault Deletion</span>
        </div>

        <div className="flex flex-wrap gap-2">
          <input
            type="password"
            placeholder="Backup passphrase (min 8 chars)"
            value={passphrase}
            onChange={(e) => setPassphrase(e.target.value)}
            className="flex-1 min-w-[220px] px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
          <button
            type="button"
            onClick={handleExportBackup}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <Download className="w-3.5 h-3.5" /> Export AES-GCM Backup
          </button>
          <label className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800 cursor-pointer">
            <Upload className="w-3.5 h-3.5" /> Restore Backup
            <input type="file" accept=".json" onChange={handleRestoreBackup} className="hidden" />
          </label>
          <button
            type="button"
            onClick={handleDeleteLocal}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold"
          >
            <Trash2 className="w-3.5 h-3.5" /> Wipe Local Vault
          </button>
          {session && (
            <>
              <button
                type="button"
                disabled={cloudBusy}
                onClick={handleCloudUpload}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold disabled:opacity-50"
              >
                <Cloud className="w-3.5 h-3.5" /> Upload Encrypted S3 Backup
              </button>
              <button
                type="button"
                disabled={cloudBusy}
                onClick={handleCloudRefresh}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl border border-[var(--lf-border)] text-xs font-semibold disabled:opacity-50"
              >
                <RefreshCw className="w-3.5 h-3.5" /> List S3 Backups
              </button>
            </>
          )}
        </div>
        {cloudBackups.length > 0 && (
          <div className="space-y-2 pt-2 border-t border-[var(--lf-border)]">
            <div className="text-xs font-semibold text-[var(--lf-text-muted)]">Private Encrypted S3 Backups</div>
            {cloudBackups.map((b) => (
              <div key={b.backup_id} className="flex items-center justify-between text-xs p-2 rounded-lg bg-[var(--lf-bg)] border border-[var(--lf-border)]">
                <span className="font-mono">{b.backup_id} ({Math.max(1, Math.round(b.size_bytes / 1024))} KB)</span>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={cloudBusy}
                    onClick={() => handleCloudRestore(b.backup_id)}
                    className="text-[#0070C0] font-semibold"
                  >
                    Restore
                  </button>
                  <button
                    type="button"
                    disabled={cloudBusy}
                    onClick={() => handleCloudDelete(b.backup_id)}
                    className="text-rose-600 font-semibold"
                  >
                    Delete
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}
        {backupStatus && <p className="text-xs text-[var(--lf-text-muted)]">{backupStatus}</p>}
      </div>
    </div>
  );
};
