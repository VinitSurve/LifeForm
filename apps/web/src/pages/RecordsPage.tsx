import React, { useMemo, useState } from "react";
import { CheckCircle2, FileUp, Filter, StickyNote } from "lucide-react";
import { extractDocumentOcrApi } from "../lib/apiClient";
import { useLifeFormStore, type HealthDocumentRecord } from "../store/useLifeFormStore";

export const RecordsPage: React.FC = () => {
  const { documents, timeline, session, addDocument, verifyExtractedField, addTimelineNote } = useLifeFormStore();
  const [categoryFilter, setCategoryFilter] = useState<string>("all");
  const [search, setSearch] = useState("");
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draftValues, setDraftValues] = useState<Record<string, string>>({});

  // Personal timeline note state
  const [noteTitle, setNoteTitle] = useState("");
  const [noteSummary, setNoteSummary] = useState("");

  const handleUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const res = await extractDocumentOcrApi(file, session?.access_token);
      const doc: HealthDocumentRecord = {
        id: `doc-${Date.now()}`,
        fileName: res.document_name,
        category: "lab_report",
        uploadedAt: new Date().toISOString(),
        pageCount: res.page_count,
        rawTextPreview: res.raw_text_preview,
        notes: "",
        extractedItems: res.extracted_values.map((ev) => ({
          fieldId: ev.field_id,
          name: ev.name,
          value: ev.value,
          rawValue: ev.raw_value,
          unit: ev.unit ?? "",
          referenceRange: ev.reference_range ?? "",
          pageNumber: ev.page_number,
          confidence: ev.extraction_confidence,
          verified: false,
        })),
      };
      await addDocument(doc);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not process document with backend OCR.");
    } finally {
      setUploading(false);
      e.target.value = "";
    }
  };

  const handleAddNote = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!noteTitle.trim()) return;
    await addTimelineNote(noteTitle.trim(), noteSummary.trim(), new Date().toISOString());
    setNoteTitle("");
    setNoteSummary("");
  };

  const filteredTimeline = useMemo(() => {
    const q = search.trim().toLowerCase();
    return timeline.filter((evt) => {
      if (categoryFilter !== "all" && evt.category !== categoryFilter) return false;
      if (q && !evt.title.toLowerCase().includes(q) && !evt.summary.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [timeline, categoryFilter, search]);

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl md:text-3xl font-bold tracking-tight">Medical Records & Timeline</h1>
        <p className="text-sm text-[var(--lf-text-muted)]">
          Upload PDFs or lab images for local OCR extraction. Extracted numbers remain unverified until you confirm them.
        </p>
      </div>

      {/* Upload + Personal Note */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="lf-card p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <FileUp className="w-4 h-4 text-[#0070C0]" />
            <span>Upload Lab Report or Prescription (PDF / Image)</span>
          </div>
          <label className="block border-2 border-dashed border-[var(--lf-border)] rounded-2xl p-6 text-center cursor-pointer hover:border-[#0070C0] transition-colors">
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp"
              onChange={handleUpload}
              className="hidden"
              disabled={uploading}
            />
            <span className="text-sm font-medium text-[#0070C0]">
              {uploading ? "Running local OCR extraction…" : "Choose PDF or Image for Local OCR"}
            </span>
            <p className="text-xs text-[var(--lf-text-muted)] mt-1">
              Stored locally in AES-GCM vault; never uploaded plaintext to cloud storage.
            </p>
          </label>
          {error && <p className="text-xs text-rose-600">{error}</p>}
        </div>

        <form onSubmit={handleAddNote} className="lf-card p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <StickyNote className="w-4 h-4 text-[#0070C0]" />
            <span>Add Personal Health Event or Note</span>
          </div>
          <input
            type="text"
            required
            placeholder="Event title (e.g., Annual checkup)"
            value={noteTitle}
            onChange={(e) => setNoteTitle(e.target.value)}
            className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
          <input
            type="text"
            placeholder="Summary or context"
            value={noteSummary}
            onChange={(e) => setNoteSummary(e.target.value)}
            className="w-full px-3 py-2 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-sm"
          />
          <button
            type="submit"
            className="px-4 py-2 rounded-xl bg-[#0070C0] text-white text-xs font-semibold"
          >
            Add to Timeline
          </button>
        </form>
      </div>

      {/* OCR Review Queue */}
      {documents.length > 0 && (
        <div className="space-y-3">
          <h2 className="text-lg font-bold">Uploaded Documents & OCR User Review</h2>
          {documents.map((doc) => (
            <div key={doc.id} className="lf-card p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-semibold text-sm">{doc.fileName}</div>
                  <div className="text-xs text-[var(--lf-text-muted)]">
                    Uploaded {new Date(doc.uploadedAt).toLocaleString()} · {doc.pageCount} page(s)
                  </div>
                </div>
              </div>

              {doc.extractedItems.length === 0 ? (
                <p className="text-xs text-[var(--lf-text-muted)]">
                  No structured lab markers detected automatically. Preview: {doc.rawTextPreview || "No embedded text"}
                </p>
              ) : (
                <div className="space-y-2">
                  {doc.extractedItems.map((item) => {
                    const draft = draftValues[item.fieldId] ?? String(item.value ?? "");
                    return (
                      <div
                        key={item.fieldId}
                        className="flex flex-wrap items-center justify-between gap-3 p-3 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)]"
                      >
                        <div className="space-y-0.5">
                          <div className="text-xs font-semibold flex items-center gap-2">
                            <span>{item.name}</span>
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] ${
                                item.verified
                                  ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/60 dark:text-emerald-300"
                                  : "bg-amber-100 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300"
                              }`}
                            >
                              {item.verified ? "Verified" : `Unverified OCR (${Math.round(item.confidence * 100)}%)`}
                            </span>
                          </div>
                          <div className="text-[11px] text-[var(--lf-text-muted)]">
                            Source: {doc.fileName} · Page {item.pageNumber} · Raw: "{item.rawValue}"
                          </div>
                        </div>

                        <div className="flex items-center gap-2">
                          <input
                            type="number"
                            step="any"
                            value={draft}
                            disabled={item.verified}
                            onChange={(e) => setDraftValues((d) => ({ ...d, [item.fieldId]: e.target.value }))}
                            className="w-24 px-2.5 py-1.5 rounded-lg border border-[var(--lf-border)] bg-[var(--lf-surface)] text-xs"
                          />
                          <span className="text-xs text-[var(--lf-text-muted)]">{item.unit}</span>
                          {!item.verified && (
                            <button
                              type="button"
                              onClick={() => verifyExtractedField(doc.id, item.fieldId, Number(draft), item.unit)}
                              className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 text-white text-xs font-semibold"
                            >
                              <CheckCircle2 className="w-3.5 h-3.5" /> Confirm
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
          ))}
        </div>
      )}

      {/* Chronological Timeline */}
      <div className="lf-card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-bold">Health Timeline</h2>
          <div className="flex flex-wrap items-center gap-2">
            <Filter className="w-4 h-4 text-[var(--lf-text-muted)]" />
            <select
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              className="px-3 py-1.5 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-xs"
              aria-label="Filter timeline category"
            >
              <option value="all">All Categories</option>
              <option value="measurement">Measurements</option>
              <option value="document">Documents</option>
              <option value="user_note">Personal Notes</option>
            </select>
            <input
              type="search"
              placeholder="Search timeline…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="px-3 py-1.5 rounded-xl border border-[var(--lf-border)] bg-[var(--lf-bg)] text-xs"
            />
          </div>
        </div>

        {filteredTimeline.length === 0 ? (
          <p className="text-xs text-[var(--lf-text-muted)]">No timeline entries match the current filter.</p>
        ) : (
          <div className="space-y-2.5">
            {filteredTimeline.map((evt) => (
              <div key={evt.id} className="p-3.5 rounded-xl border border-[var(--lf-border)] flex flex-wrap justify-between gap-2">
                <div>
                  <div className="text-sm font-semibold">{evt.title}</div>
                  <div className="text-xs text-[var(--lf-text-muted)]">{evt.summary}</div>
                </div>
                <div className="text-right text-[11px] text-[var(--lf-text-muted)]">
                  <div>{new Date(evt.occurredAt).toLocaleString()}</div>
                  <div className="uppercase">{evt.verificationStatus.replaceAll("_", " ")}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
