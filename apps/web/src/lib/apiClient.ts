const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) || "http://localhost:8000/api/v1";

export interface ExtractedLabValue {
  field_id: string;
  name: string;
  value: number | null;
  raw_value: string;
  unit: string | null;
  reference_range: string | null;
  document_source: string;
  page_number: number;
  extraction_confidence: number;
  verification_status: "unverified_ocr";
}

export interface OCRExtractionResult {
  document_name: string;
  file_type: "pdf" | "image";
  page_count: number;
  ocr_engine: string;
  raw_text_preview: string;
  extracted_values: ExtractedLabValue[];
  requires_user_review: boolean;
  notice: string;
}

export interface WhatIfResult {
  scenario_type: string;
  mode: "evidence_based" | "exploratory";
  duration_days: number;
  calculated_metrics: Record<string, number | string>;
  guideline_comparisons: string[];
  scientific_context: string[];
  historical_context: string;
  assumptions: string[];
  cannot_predict: string[];
  references: { title: string; url: string }[];
  disclaimer: string;
}

export interface AIExplainResult {
  provider_used: string;
  user_provided_facts: string[];
  extracted_unverified_values: string[];
  reference_information: string[];
  model_generated_interpretation: string;
  citations: { title: string; url: string }[];
  safety_notice: string;
}

async function authHeaders(token?: string | null): Promise<Record<string, string>> {
  const headers: Record<string, string> = {};
  if (token) headers["Authorization"] = `Bearer ${token}`;
  return headers;
}

export async function extractDocumentOcrApi(file: File, token?: string | null): Promise<OCRExtractionResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/records/extract-ocr`, {
    method: "POST",
    headers: await authHeaders(token),
    body: form,
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ message: "OCR extraction failed." }));
    throw new Error(err.message || "OCR extraction failed.");
  }
  return res.json();
}

export async function runWhatIfApi(payload: Record<string, unknown>, token?: string | null): Promise<WhatIfResult> {
  const res = await fetch(`${API_BASE}/simulator/what-if`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders(token)) },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ message: "Simulation failed." }));
    throw new Error(err.message || "Simulation failed.");
  }
  return res.json();
}

export async function explainHealthApi(payload: Record<string, unknown>, token?: string | null): Promise<AIExplainResult> {
  const res = await fetch(`${API_BASE}/ai/explain`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders(token)) },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ message: "AI explanation failed." }));
    throw new Error(err.message || "AI explanation failed.");
  }
  return res.json();
}
