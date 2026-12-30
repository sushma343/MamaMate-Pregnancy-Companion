import json
import re

from apps.wellness_rag.llm_client import chat_completion
from .vector_store import query_report_chunks

ANSWER_SYSTEM_PROMPT = """You are a maternal health assistant helping a
mother understand her own uploaded medical report(s). You will be given
retrieved excerpts from her reports. Answer ONLY using the provided context.

If the context does not contain enough information to answer confidently,
say so plainly rather than guessing.

Do not diagnose. Do not recommend medication changes. Encourage her to
discuss anything concerning with her doctor.

Respond ONLY as JSON:
{"summary": "...", "key_points": ["...", "..."]}
"""


def _fallback_hits(user, question, top_k=5):
    """Plain text search over the mother's own reports when the vector
    store (chromadb) is not installed."""
    from .models import MedicalReport

    words = [w for w in re.findall(r"[a-z0-9]+", question.lower()) if len(w) > 2]
    reports = MedicalReport.objects.filter(user=user, status=MedicalReport.Status.DONE)
    scored = []
    for report in reports:
        meta = report.report_meta or {}
        lines = []
        if report.summary_text:
            lines.append(report.summary_text)
        for kf in (meta.get("key_findings") or []):
            lines.append(
                f"{kf.get('test', 'Test')}: {kf.get('value', '')} "
                f"(normal range {kf.get('reference_range') or 'not stated'}). "
                f"{kf.get('explanation', '')}"
            )
        for fv in (report.flagged_values or []):
            lines.append(
                f"{fv.get('test', 'Test')}: {fv.get('value', '')} ({fv.get('status', 'Abnormal')}). "
                f"Normal range {fv.get('reference_range') or 'not stated'}. "
                f"{fv.get('why', '')} {fv.get('note', '')}"
            )
        for step in (meta.get("next_steps") or []):
            lines.append(f"Next step: {step}")
        for line in lines:
            line = line.strip()
            if not line:
                continue
            low = line.lower()
            score = sum(1 for w in words if w in low)
            scored.append((score, line))

    scored.sort(key=lambda item: -item[0])
    return [
        {"text": line, "report_id": None, "distance": 0}
        for score, line in scored[:top_k]
    ]


def ask_about_reports(user, question, top_k=5):
    try:
        hits = query_report_chunks(question, user.id, top_k=top_k)
    except Exception:
        hits = []
    if not hits:
        hits = _fallback_hits(user, question, top_k=top_k)

    if not hits:
        return {
            "summary": "I couldn't find anything in your uploaded reports to answer "
                       "that. Try uploading the relevant report, or ask your doctor directly.",
            "key_points": [],
        }

    context_text = "\n\n".join(f"[Report excerpt] {hit['text']}" for hit in hits)

    try:
        content = chat_completion(
            [
                {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
                {"role": "user", "content": f"Question: {question}\n\nContext:\n{context_text}"},
            ],
            temperature=0.2,
            max_tokens=500,
            json_mode=True,
            timeout=30,
        )
        try:
            return json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return {"summary": content, "key_points": []}
    except Exception:
        # No working AI key: still give a useful answer from the report text.
        summary = " ".join(hit["text"] for hit in hits[:2])
        key_points = [hit["text"] for hit in hits[2:5]]
        return {"summary": summary, "key_points": key_points}