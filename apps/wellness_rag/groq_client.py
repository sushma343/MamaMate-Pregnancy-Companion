"""RAG response generation for the logged-in Ask MamaMate chat.

Retrieval happens before this module runs. The LLM only writes the answer
from the supplied excerpts, in plain JSON. If the model fails, callers fall
back to the built-in guide, so the chat never crashes.
"""

import json

from .knowledge_base import sources_from_chunks
from .llm_client import chat_completion


SYSTEM_PROMPT = """You are MamaMate's pregnancy care companion. You help
pregnant women understand general maternal health information in simple,
calm English.

Respond ONLY as JSON in this exact shape:
{"summary": "1-2 sentence direct answer", "key_points": ["point 1", "point 2"]}

Rules:
- Use ONLY the retrieved source excerpts. Do not invent medical facts or links.
- If the excerpts do not answer the question, say so plainly in "summary".
- Keep language simple. Avoid hard medical words; if a word is needed, explain it.
- Use short key points. Do not write long paragraphs.
- Never diagnose a condition. Never tell her to start, stop, or change a
  prescribed medicine. Tell her to ask her doctor or midwife for personal advice.
- For urgent symptoms (bleeding, severe pain, bad headache, vision changes,
  sudden swelling, fluid leaking, reduced baby movement, fever, chest pain,
  trouble breathing, fainting, or thoughts of self-harm), tell her to contact
  her doctor or go to the nearest hospital right away.
- Never mention source names inside "summary" or "key_points"; references are
  shown separately.
- Respect the mother's allergies, conditions, and diet listed in the prompt.
"""


def build_prompt(user_query, retrieved_chunks, gestational_week=None, mood_score=None,
                  stress_level=None, allergies=None, has_gestational_diabetes=False,
                  has_hypertension=False, dietary_preference="none"):
    context_lines = []
    for i, chunk in enumerate(retrieved_chunks, start=1):
        title = chunk.get("title") or chunk.get("source_name") or "Health source"
        org = chunk.get("org") or ""
        url = chunk.get("url") or chunk.get("source_url") or ""
        label = title + (f" ({org})" if org and org not in title else "")
        context_lines.append(f"[Source {i}: {label}] {chunk.get('text', '')}")
    context_block = "\n\n".join(context_lines) if context_lines else "No relevant sources found."

    safety_notes = []
    if allergies:
        safety_notes.append(f"Known allergies: {', '.join(allergies)}")
    if has_gestational_diabetes:
        safety_notes.append("Has gestational diabetes -- mention sugar limits and tell her to follow her care team's plan")
    if has_hypertension:
        safety_notes.append("Has hypertension -- avoid recommending salty foods without a warning")
    if dietary_preference and dietary_preference != "none":
        safety_notes.append(f"Dietary preference: {dietary_preference}")
    safety_block = "\n".join(safety_notes) if safety_notes else "No known allergies or conditions on file."

    profile_line = (
        f"Mother's context: gestational week {gestational_week}, "
        f"mood score {mood_score}, stress level {stress_level}."
    )

    return f"""{profile_line}

Safety information for this mother:
{safety_block}

Retrieved sources:
{context_block}

Mother's question: {user_query}

Answer using only the sources above."""


def generate_recommendation(
    user_query,
    retrieved_chunks,
    gestational_week=None,
    mood_score=None,
    stress_level=None,
    allergies=None,
    has_gestational_diabetes=False,
    has_hypertension=False,
    dietary_preference="none",
):
    prompt = build_prompt(
        user_query,
        retrieved_chunks,
        gestational_week,
        mood_score,
        stress_level,
        allergies,
        has_gestational_diabetes,
        has_hypertension,
        dietary_preference,
    )

    raw = chat_completion(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        temperature=0.3,
        max_tokens=700,
        json_mode=True,
        timeout=30,
    )

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        data = {"summary": raw, "key_points": []}

    if not isinstance(data, dict):
        data = {"summary": str(data), "key_points": []}

    summary = data.get("summary") or ""
    key_points = data.get("key_points") or []
    if not isinstance(summary, str):
        summary = str(summary)
    if not isinstance(key_points, list):
        key_points = [str(key_points)]
    key_points = [str(point).strip() for point in key_points if str(point).strip()]

    data["summary"] = summary.strip()
    data["key_points"] = key_points[:6]
    data["sources_used"] = sources_from_chunks(retrieved_chunks, limit=4)
    data["disclaimer"] = "This is general health information, not a medical diagnosis."
    return data
