import json
import re

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_POST

from .models import Recommendation
from .forms import WellnessQueryForm
from .vector_store import query_knowledge, query_user_reports
from .knowledge_base import search_knowledge, sources_from_chunks
from .groq_client import generate_recommendation
from .safety import check_allergen_mentions
from .public_chat import (
    DEFAULT_REPLY,
    MAX_MESSAGE_LENGTH,
    SELF_HARM_PATTERN,
    SELF_HARM_REPLY,
    URGENT_PATTERN,
    URGENT_REPLY,
    get_guest_reply,
)


def _guide_answer(user_query):
    """Return (structured_answer, retrieved_chunks) from the built-in guide."""
    result = get_guest_reply(user_query)
    text = result["reply"]
    parts = [part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()]
    structured = {
        "summary": parts[0] if parts else text,
        "key_points": parts[1:],
        "sources_used": result["sources"],
        "disclaimer": "This is general health information, not a medical diagnosis.",
    }
    return structured, []


@login_required
def wellness_chat_page(request):
    """GET/POST /wellness/ -- ask a question, get a grounded + allergy-checked answer, see history."""
    answer = None
    answer_flags = []

    if request.method == "POST":
        form = WellnessQueryForm(request.POST)
        if form.is_valid():
            user_query = form.cleaned_data["query"]

            profile = getattr(request.user, "health_profile", None)
            gestational_week = getattr(profile, "current_gestational_week", None)
            mood_score = getattr(profile, "latest_mood_score", None)
            stress_level = getattr(profile, "latest_stress_level", None)
            allergies = getattr(profile, "allergies", []) or []
            has_gestational_diabetes = getattr(profile, "has_gestational_diabetes", False)
            has_hypertension = getattr(profile, "has_hypertension", False)
            dietary_preference = getattr(profile, "dietary_preference", "none")

            retrieved_chunks = []

            # Safety checks come before any model call.
            if SELF_HARM_PATTERN.search(user_query):
                structured_answer = {
                    "summary": SELF_HARM_REPLY,
                    "key_points": [],
                    "sources_used": [],
                    "disclaimer": "Please get urgent support from a trusted person or your care team.",
                }
                safety_flags = []
            elif URGENT_PATTERN.search(user_query):
                structured_answer = {
                    "summary": URGENT_REPLY,
                    "key_points": [],
                    "sources_used": sources_from_chunks(
                        search_knowledge(
                            "pregnancy warning signs danger signs contact doctor",
                            top_k=3,
                            categories={"warning-signs", "emergency", "preeclampsia", "high-risk-pregnancy"},
                        ),
                        limit=3,
                    ),
                    "disclaimer": "Please contact your doctor or hospital now.",
                }
                safety_flags = []
            else:
                try:
                    retrieval_query = user_query
                    if gestational_week:
                        retrieval_query += f" (week {gestational_week} of pregnancy)"

                    personal_chunks = []
                    public_chunks = []
                    try:
                        personal_chunks = query_user_reports(retrieval_query, user_id=request.user.id, top_k=2)
                        public_chunks = query_knowledge(retrieval_query, top_k=4)
                    except Exception:
                        # Embedding stack not installed: use the lightweight knowledge search.
                        public_chunks = search_knowledge(retrieval_query, top_k=5)

                    if not personal_chunks and not public_chunks:
                        public_chunks = search_knowledge(retrieval_query, top_k=5)

                    retrieved_chunks = personal_chunks + public_chunks

                    structured_answer = generate_recommendation(
                        user_query=user_query,
                        retrieved_chunks=retrieved_chunks,
                        gestational_week=gestational_week,
                        mood_score=mood_score,
                        stress_level=stress_level,
                        allergies=allergies,
                        has_gestational_diabetes=has_gestational_diabetes,
                        has_hypertension=has_hypertension,
                        dietary_preference=dietary_preference,
                    )

                    full_text = structured_answer.get("summary", "") + " " + " ".join(structured_answer.get("key_points", []))
                    safety_flags = check_allergen_mentions(full_text, allergies)
                except Exception:
                    # No working LLM or AI stack: answer from the built-in guide so
                    # the chat never crashes for the user.
                    structured_answer, _ = _guide_answer(user_query)
                    if not structured_answer.get("sources_used"):
                        structured_answer["sources_used"] = sources_from_chunks(
                            search_knowledge(user_query, top_k=4), limit=3
                        )
                    retrieved_chunks = []
                    safety_flags = []

            Recommendation.objects.create(
                user=request.user,
                query=user_query,
                retrieved_sources=retrieved_chunks,
                response_text=structured_answer.get("summary", ""),
                structured_response=structured_answer,
                safety_flags=safety_flags,
            )

            answer = structured_answer
            answer_flags = safety_flags
            form = WellnessQueryForm()  # clear the box after asking
    else:
        form = WellnessQueryForm()

    history = Recommendation.objects.filter(user=request.user)[:10]
    return render(request, "wellness/ask.html", {
        "form": form, "answer": answer, "answer_flags": answer_flags, "history": history,
        "header_title": "MamaMate AI",
        "header_subtitle": "Get AI-powered guidance for your pregnancy",
    })


@require_POST
def public_chat(request):
    """POST /wellness/assistant/ -- guest chatbot for the landing page.

    Accepts JSON {"message": "..."} and returns
    {"reply": "...", "mode": "...", "sources": [{"name", "org", "url"}]}.
    Nothing is stored, so visitors can ask a general question without an account.
    """
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Please send a valid question."}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({"error": "Please send a valid question."}, status=400)

    message = payload.get("message", "")
    if not isinstance(message, str):
        return JsonResponse({"error": "Please type a question."}, status=400)

    message = message.strip()
    if not message:
        return JsonResponse({"error": "Please type a question."}, status=400)
    if len(message) > MAX_MESSAGE_LENGTH:
        return JsonResponse(
            {"error": f"Please keep your question under {MAX_MESSAGE_LENGTH} characters."},
            status=400,
        )

    result = get_guest_reply(message)
    return JsonResponse({
        "reply": result.get("reply") or DEFAULT_REPLY,
        "mode": result.get("mode", "guide"),
        "sources": result.get("sources", []),
    })
