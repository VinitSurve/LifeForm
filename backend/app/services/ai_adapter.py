"""Controlled AI explanation adapter separated from deterministic math."""

import httpx

from app.core.config import Settings
from app.schemas.domain import AIExplainRequest, AIExplainResponse

REFERENCE_SNIPPETS = {
    "lab_result": (
        "Laboratory results should always be interpreted alongside the specific lab's reference range, "
        "units, collection conditions (such as fasting status), and historical personal measurements.",
        {"title": "HL7 FHIR Observation Reference Context", "url": "https://hl7.org/fhir/"},
    ),
    "anatomy_structure": (
        "Anatomical structures in LIFEFORM use a generic, open-licensed educational 3D atlas to explain "
        "normal organ location and general physiological function; they do not reconstruct your internal anatomy.",
        {"title": "BodyParts3D (DBCLS, CC BY 4.0)", "url": "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/"},
    ),
    "body_system": (
        "Body systems interact continuously (for example, cardiovascular and respiratory gas exchange, "
        "and metabolic regulation across liver, pancreas, and skeletal muscle).",
        {"title": "WHO Physical Activity & Health Systems Guidance", "url": "https://www.who.int/news-room/fact-sheets/detail/physical-activity"},
    ),
    "historical_trend": (
        "Longitudinal trends become more informative when at least 3 dated readings from consistent sources "
        "and units are available.",
        {"title": "WHO Reference Guidelines", "url": "https://www.who.int/publications/i/item/9789241549028"},
    ),
    "measurement_comparison": (
        "Comparing two measurements requires matching units, measurement technique, and time-of-day context.",
        {"title": "HL7 FHIR Measurement Provenance", "url": "https://hl7.org/fhir/"},
    ),
}


async def generate_grounded_explanation(req: AIExplainRequest, settings: Settings) -> AIExplainResponse:
    ref_text, ref_cite = REFERENCE_SNIPPETS[req.topic]

    facts = list(req.user_facts)
    for m in req.context_metrics:
        label = f"{m.metric_type}: {m.value} {m.unit} ({m.recorded_at.date().isoformat()}, source={m.source}, status={m.verification_status})"
        if m.verification_status == "unverified_ocr":
            req.unverified_extractions.append(label)
        else:
            facts.append(label)

    # Attempt optional local Ollama (e.g. MedGemma 2) ONLY if explicitly configured and reachable; never require paid APIs
    provider_used = "local_grounded_deterministic"
    interpretation = (
        f"Educational summary for your question ('{req.question}'): "
        f"Based on {len(facts)} verified user fact(s) and {len(req.unverified_extractions)} unverified OCR item(s), "
        f"{ref_text} "
    )
    if req.unverified_extractions:
        interpretation += (
            "Please review and confirm any OCR-extracted values against your original report before relying on them. "
        )
    if req.structure_name:
        interpretation += f"Structure focus: {req.structure_name} (generic educational reference model). "

    if settings.ai_provider == "ollama":
        prompt = (
            "You are a conservative health-education assistant. Never diagnose diseases, never invent numbers, "
            "and clearly distinguish user-provided facts, unverified OCR values, and reference info.\n"
            f"Question: {req.question}\n"
            f"Verified facts: {facts}\n"
            f"Unverified OCR: {req.unverified_extractions}\n"
            f"Reference: {ref_text}\n"
        )
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    f"{settings.ollama_base_url.rstrip('/')}/api/generate",
                    json={"model": settings.ollama_model, "prompt": prompt, "stream": False},
                )
                if resp.status_code == 200:
                    txt = resp.json().get("response", "").strip()
                    if txt:
                        interpretation = txt
                        provider_used = f"ollama:{settings.ollama_model}"
        except Exception:
            # Graceful fallback when local model server is offline
            provider_used = "local_grounded_fallback"

    return AIExplainResponse(
        provider_used=provider_used,
        user_provided_facts=facts,
        extracted_unverified_values=req.unverified_extractions,
        reference_information=[ref_text],
        model_generated_interpretation=interpretation.strip(),
        citations=[ref_cite],
        safety_notice=(
            "Educational explanation only. LIFEFORM does not diagnose conditions or prescribe treatment. "
            "Consult a qualified healthcare professional for medical advice."
        ),
    )
