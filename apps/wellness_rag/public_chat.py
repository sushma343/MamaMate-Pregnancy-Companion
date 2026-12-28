"""Assistant engine for the public landing page chatbot.

It gives general pregnancy guidance. It never diagnoses or replaces a
doctor. The flow is:

1. Safety checks for self-harm and urgent symptoms (always first).
2. Search the local knowledge base for relevant, real sources.
3. Ask the configured LLM (xAI Grok first, Groq fallback) to answer using
   only those sources, in simple and organised language.
4. If no LLM is configured or the call fails, answer from a careful
   built-in care guide and still show the matching sources.

The returned sources are always real entries from the knowledge base.
"""

import logging
import re

from .knowledge_base import search_knowledge, sources_from_chunks
from .llm_client import LLMUnavailable, chat_completion

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 500
MAX_SOURCES = 3

SELF_HARM_PATTERN = re.compile(
    r"suicide|kill myself|end my life|hurt myself|self[- ]harm|"
    r"want to die|don'?t want to live",
    re.IGNORECASE,
)

URGENT_PATTERN = re.compile(
    r"bleeding|blood in (my )?(urine|stool|vomit)|blood clot|"
    r"severe (belly |abdominal | stomach )?pain|bad (belly |abdominal )?pain|"
    r"severe headache|worst headache|bad headache|"
    r"blurred vision|vision changes|lose my vision|"
    r"sudden swelling|swelling of (my |your )?(face|hands)|swollen (face|hands)|"
    r"fluid leak|water (broke|breaking)|"
    r"baby (is )?not (moving|kicking)|not felt (the )?baby|no (baby )?movement|"
    r"less (fetal )?movement|reduced (fetal )?movement|changed movement|"
    r"contractions?|chest pain|can'?t breathe|cannot breathe|trouble breathing|"
    r"difficulty breathing|shortness of breath|fainting|passed out|seizure|"
    r"vomiting blood|high fever|fever (above|over)|"
    r"thoughts of (self[- ]harm|suicide)",
    re.IGNORECASE,
)

WARNING_SIGNS_PATTERN = re.compile(
    r"(when|how).{0,40}(call|contact|see|go to).{0,30}(doctor|midwife|hospital)|"
    r"warning signs?|danger signs?|emergency signs?|red flags?|"
    r"signs? (that|to) (call|go|worry)",
    re.IGNORECASE,
)

GREETING_PATTERN = re.compile(
    r"^(hi|hello|hey|namaste|good (morning|afternoon|evening))\b", re.IGNORECASE
)
THANKS_PATTERN = re.compile(r"\b(thank you|thanks|thank u|dhanyabad)\b", re.IGNORECASE)

SYSTEM_PROMPT = """You are MamaMate Assistant, a warm and careful pregnancy
health guide on the public landing page of MamaMate.

Rules:
- Give general, evidence-based pregnancy guidance only.
- Use ONLY the retrieved source excerpts below for factual claims. Do not
  invent facts, links, or source names.
- Never diagnose a condition, never prescribe, and never give medicine doses
  or tell someone to stop a prescribed medicine.
- For personal concerns, tell the mother to speak to her doctor or midwife.
- If she describes urgent symptoms (bleeding, severe pain, bad headache,
  vision changes, sudden swelling, fluid leaking, reduced baby movement,
  contractions, chest pain, trouble breathing, fainting, fever, thoughts of
  self-harm), tell her to contact her doctor or go to the nearest hospital
  immediately.
- If the excerpts do not cover the question, say that clearly and suggest
  asking a doctor or midwife.
- Use simple, calm English and short sentences.
- Organise with 2-3 short sections using short headings ending with a colon,
  then simple dash bullets. Do not use bold markdown, tables, numbered lists,
  or links.
- Keep the whole answer under 170 words.
- End with one short sentence: "This is general information, not medical advice."
- Never ask for her name, phone number, address, or other personal details.
"""

SELF_HARM_REPLY = (
    "You deserve support right now. Please contact emergency services or a trusted "
    "person near you immediately. If you can, stay with someone you trust and tell "
    "your doctor or midwife how you feel.\n\nYou are not alone, and help is available."
)

URGENT_REPLY = (
    "Please contact your doctor or go to the nearest hospital now. The symptoms you "
    "describe can need urgent care.\n\nIf you cannot reach your care team, call "
    "emergency services right away. Do not wait for an online answer."
)

WARNING_SIGNS_REPLY = (
    "Call your doctor or go to the hospital straight away if you have:\n"
    "- vaginal bleeding or fluid leaking\n"
    "- severe or regular belly pain or contractions\n"
    "- a bad headache, blurred vision, or sudden swelling of your face or hands\n"
    "- chest pain, trouble breathing, or fainting\n"
    "- a fever\n"
    "- your baby moving less than usual, or a change in usual movement\n\n"
    "If you cannot reach your care team, go to the nearest hospital or call "
    "emergency services. Do not wait for an online answer."
)

FALLBACK_TOPICS = [
    (
        "diet",
        re.compile(
            r"\b(eat|eating|food|foods|diet|meal|meals|nutrition|hungry|caffeine|coffee|tea|"
            r"iron|calcium|folic|fruit|fruits|vegetable|vegetables|milk|curd|dal|lunch|dinner|breakfast)\b",
            re.IGNORECASE,
        ),
        (
            "Try to eat small, regular meals with a mix of:\n"
            "- fruit and vegetables\n"
            "- whole grains, dal, beans, and lentils\n"
            "- well-cooked eggs, fish, chicken, or meat\n"
            "- milk, curd, and other dairy\n\n"
            "Iron, calcium, and folic acid matter a lot in pregnancy. Take supplements only "
            "as your doctor advises. Avoid alcohol, raw or undercooked food, unpasteurised "
            "dairy, and high-mercury fish. Keep caffeine under about 200 mg a day.\n\n"
            "If you have diabetes, high blood pressure, or allergies, ask your doctor for a "
            "plan that fits you."
        ),
    ),
    (
        "nausea",
        re.compile(r"\b(nausea|nauseous|vomit|vomiting|morning sickness|feel sick|feeling sick)\b", re.IGNORECASE),
        (
            "Nausea and vomiting are common in early pregnancy. Try small, frequent meals, "
            "plain foods like toast or crackers, and sips of water through the day. Ginger "
            "may help some women. Get up slowly and rest when you can.\n\n"
            "Contact your doctor if you cannot keep fluids down, lose weight, feel very "
            "dizzy, or vomit blood. You may need extra care or fluids."
        ),
    ),
    (
        "exercise",
        re.compile(r"\b(exercise|exercising|walk|walking|yoga|swim|swimming|workout|gym|stretch|stretching|activity)\b", re.IGNORECASE),
        (
            "If your doctor says it is safe, aim for about 30 minutes of gentle activity on "
            "most days. Walking, prenatal yoga, swimming, and pelvic-floor exercises are "
            "good choices. Keep an easy pace where you can still talk.\n\n"
            "Avoid contact sports, activities with a risk of falling, and getting overheated. "
            "Stop and call your doctor if you have bleeding, pain, dizziness, chest pain, or "
            "contractions."
        ),
    ),
    (
        "water",
        re.compile(r"\b(water|drink|drinking|hydration|hydrated|thirsty|fluids?)\b", re.IGNORECASE),
        (
            "Most pregnant women need about 8 to 10 glasses of water a day. You may need more "
            "in hot weather, after activity, or if you are vomiting. Pale yellow urine is a "
            "simple sign that you are drinking enough.\n\n"
            "Sip through the day instead of drinking a lot at once. If your doctor has limited "
            "your fluids because of a heart or kidney condition, follow their advice."
        ),
    ),
    (
        "kicks",
        re.compile(r"\b(kick|kicks|kicking|movement|movements|moving|baby move)\b", re.IGNORECASE),
        (
            "From about 28 weeks, pick a time each day when your baby is usually active and "
            "notice the pattern of movements or kicks. Every baby is different, so the pattern "
            "matters more than a single number.\n\n"
            "If your baby moves less than usual or the pattern changes, contact your doctor or "
            "hospital straight away. Do not wait. Do not use a home handheld doppler to check "
            "your baby's heartbeat."
        ),
    ),
    (
        "sleep",
        re.compile(r"\b(sleep|sleeping|tired|fatigue|insomnia|rest|resting|exhausted)\b", re.IGNORECASE),
        (
            "Feeling more tired than usual is common in pregnancy. Try to rest when you can, "
            "keep a steady sleep routine, and lie on your side. A pillow between your knees "
            "and one under your bump can help.\n\n"
            "Short walks and less screen time before bed may also help. If you feel very tired, "
            "dizzy, or breathless, tell your doctor. They may check your blood count and iron."
        ),
    ),
    (
        "stress",
        re.compile(r"\b(stress|stressed|anxiety|anxious|sad|sadness|depressed|depression|mood|worried|worry|panic|lonely)\b", re.IGNORECASE),
        (
            "Pregnancy can bring many feelings, and it is okay to ask for support. Slow "
            "breathing, a short walk, rest, and talking to someone you trust can help.\n\n"
            "If worry, sadness, or panic lasts for more than two weeks or makes daily life "
            "hard, speak to your doctor or a counsellor. If you ever have thoughts of harming "
            "yourself, contact emergency services or a trusted person right away."
        ),
    ),
    (
        "medicine",
        re.compile(r"\b(medicine|medicines|medication|tablet|tablets|pill|pills|drug|drugs|paracetamol|painkiller|antibiotic|supplement|supplements|herbal)\b", re.IGNORECASE),
        (
            "Only take medicines, supplements, or herbal products that your doctor or midwife "
            "has approved for you in pregnancy. Some common painkillers and home remedies are "
            "not safe at every stage.\n\n"
            "Do not stop a medicine your doctor prescribed without asking them first. If you "
            "are unsure about something you already took, call your care team and tell them "
            "what, when, and how much."
        ),
    ),
    (
        "travel",
        re.compile(r"\b(travel|travelling|traveling|flight|flying|trip|journey|bus|car ride)\b", re.IGNORECASE),
        (
            "Short trips are often fine in a healthy pregnancy, but ask your doctor first, "
            "especially after 28 weeks or if you have a high-risk condition.\n\n"
            "On long journeys, walk and stretch every 1 to 2 hours, drink water, and wear "
            "loose clothes. Use a seat belt with the lap belt under your bump and the shoulder "
            "belt across your chest. Contact your doctor if you have pain, bleeding, or swelling."
        ),
    ),
    (
        "intimacy",
        re.compile(r"\b(sex|sexual|intercourse|intimacy|intimate)\b", re.IGNORECASE),
        (
            "Sex is usually safe in a normal, uncomplicated pregnancy. Comfort and your own "
            "wish matter most.\n\n"
            "Avoid sex if your doctor advises it because of bleeding, broken waters, preterm "
            "labour risk, or a low-lying placenta. Talk to your doctor if you feel unsure or "
            "have pain."
        ),
    ),
    (
        "visits",
        re.compile(r"\b(appointment|appointments|checkup|check-up|check up|antenatal|visit|visits|scan|ultrasound|vaccine|vaccination|td)\b", re.IGNORECASE),
        (
            "Antenatal visits help your care team follow your blood pressure, weight, baby's "
            "growth, and test results. Keep your appointments, and carry your check-up card or "
            "records. Write down your questions before you go.\n\n"
            "If you cannot visit on the planned date, contact your hospital to rebook. Do not "
            "simply skip it."
        ),
    ),
]

DEFAULT_REPLY = (
    "I can share general tips on food, nausea, sleep, baby kicks, exercise, water, "
    "medicines, travel, intimacy, and warning signs.\n\n"
    "For personal medical advice, ask your doctor or midwife. This is general "
    "information, not a diagnosis."
)

# Better retrieval queries for each built-in topic, so source links match the answer.
TOPIC_SEARCH_QUERIES = {
    "diet": ("healthy eating during pregnancy foods to eat nutrition", {"nutrition"}),
    "nausea": ("vomiting and morning sickness nausea relief", {"symptoms"}),
    "exercise": ("exercise in pregnancy safe physical activity walking", {"exercise"}),
    "water": ("drinking water and hydration in pregnancy", {"hydration"}),
    "kicks": ("baby movements kicks in pregnancy reduced movement", {"fetal-health", "warning-signs"}),
    "sleep": ("tiredness and sleep problems in pregnancy", {"sleep"}),
    "stress": ("mental health and wellbeing during pregnancy anxiety depression", {"mental-health", "mentalhealth"}),
    "medicine": ("medicines in pregnancy safe medicine paracetamol", {"medications", "medication"}),
    "travel": ("travel in pregnancy flying safety", {"prenatal-care", "lifestyle"}),
    "intimacy": ("sex and intimacy during pregnancy", {"relationships", "maternal-body"}),
    "visits": ("antenatal care appointments checkups in pregnancy", {"prenatal-care", "checkups"}),
}


def _warning_sources():
    """Pick clear warning-sign pages, not general symptom pages."""
    candidates = search_knowledge(
        "danger signs in pregnancy bleeding severe headache blurred vision reduced baby movement",
        top_k=12,
        categories={"warning-signs", "emergency", "preeclampsia", "high-risk-pregnancy"},
    )
    preferred_words = (
        "bleed", "movement", "complication", "pre-eclampsia", "preeclampsia",
        "eclampsia", "premature labour", "preterm", "miscarriage", "ectopic",
        "stillbirth", "reduced", "swelling", "headache", "breathless", "emergency",
    )
    chosen = [c for c in candidates if any(w in c["title"].lower() for w in preferred_words)]
    if len(chosen) < 3:
        chosen += [c for c in candidates if c not in chosen]
    return chosen[:3]


def _matched_topic(text):
    for key, pattern, reply in FALLBACK_TOPICS:
        if pattern.search(text):
            return key, reply
    return None, None


def _build_ai_prompt(message, chunks):
    lines = []
    for index, chunk in enumerate(chunks, start=1):
        label = chunk["title"] + (f" ({chunk['org']})" if chunk["org"] and chunk["org"] not in chunk["title"] else "")
        lines.append(f"[Source {index}: {label}] {chunk['text']}")
    context = "\n\n".join(lines) if lines else "No matching sources were found."
    return (
        "Retrieved sources:\n" + context +
        "\n\nVisitor's question: " + message +
        "\n\nWrite the answer using only these sources. Do not add links."
    )


def _ask_ai(message, chunks):
    """Return an AI answer, or None when no provider works."""
    try:
        reply = chat_completion(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _build_ai_prompt(message, chunks)},
            ],
            temperature=0.3,
            max_tokens=420,
            timeout=25,
        )
        reply = reply.strip()
        if not reply:
            return None
        # The model must not invent links; references are rendered from sources only.
        reply = re.sub(r"https?://\S+", "", reply).strip()
        if "not medical advice" not in reply.lower():
            reply += "\n\nThis is general information, not medical advice."
        return reply[:2200]
    except LLMUnavailable as exc:
        logger.info("Guest assistant using built-in guide: %s", str(exc)[:160])
        return None
    except Exception:
        logger.warning("Guest assistant LLM call failed; using built-in guide.", exc_info=True)
        return None


def _builtin_reply(text, chunks):
    """Return (reply_text, source_chunks) from the built-in guide."""
    lowered = text.lower()
    if GREETING_PATTERN.search(lowered):
        return (
            "Hello! I'm MamaMate. Ask me a general question about food, sleep, baby "
            "movement, or warning signs in pregnancy.\n\nThis is general information, "
            "not medical advice."
        ), []
    if THANKS_PATTERN.search(lowered):
        return (
            "You're welcome. Take care of yourself, and contact your doctor or midwife "
            "for personal advice."
        ), []

    topic_key, topic_reply = _matched_topic(text)
    if topic_key:
        query, categories = TOPIC_SEARCH_QUERIES.get(topic_key, ("", set()))
        topic_chunks = search_knowledge(query, top_k=3, categories=categories) if query else []
        return topic_reply + "\n\nThis is general information, not medical advice.", topic_chunks

    if chunks:
        top = re.sub(r"\s+", " ", chunks[0]["text"]).strip()
        sentences = re.split(r"(?<=[.!?])\s+", top)
        excerpt = " ".join(sentences[:3]).strip()
        if len(excerpt) > 520:
            excerpt = excerpt[:517].rsplit(" ", 1)[0] + "..."
        return (
            "Here is a short answer from trusted pregnancy guidance:\n\n"
            + excerpt +
            "\n\nSee the source links below for the full page. This is general information, not medical advice."
        ), chunks

    return DEFAULT_REPLY, []


def get_guest_reply(message):
    """Return {"reply": str, "mode": str, "sources": list} for the public assistant.

    mode is one of: "urgent", "ai", "guide".
    """
    text = re.sub(r"\s+", " ", (message or "")).strip()
    if not text:
        return {"reply": DEFAULT_REPLY, "mode": "guide", "sources": []}

    if SELF_HARM_PATTERN.search(text):
        return {"reply": SELF_HARM_REPLY, "mode": "urgent", "sources": []}

    if URGENT_PATTERN.search(text):
        return {"reply": URGENT_REPLY, "mode": "urgent", "sources": []}

    if WARNING_SIGNS_PATTERN.search(text):
        chunks = _warning_sources()
        return {
            "reply": WARNING_SIGNS_REPLY,
            "mode": "guide",
            "sources": sources_from_chunks(chunks, limit=MAX_SOURCES),
        }

    chunks = search_knowledge(text, top_k=5)
    if GREETING_PATTERN.search(text.lower()) or THANKS_PATTERN.search(text.lower()):
        chunks = []

    ai_reply = _ask_ai(text, chunks)
    if ai_reply:
        return {
            "reply": ai_reply,
            "mode": "ai",
            "sources": sources_from_chunks(chunks, limit=MAX_SOURCES),
        }

    reply, source_chunks = _builtin_reply(text, chunks)
    return {
        "reply": reply,
        "mode": "guide",
        "sources": sources_from_chunks(source_chunks, limit=MAX_SOURCES),
    }
