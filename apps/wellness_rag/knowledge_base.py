"""Lightweight knowledge-base search for MamaMate.

This module gives useful retrieval without torch or Chroma, so the landing
chatbot and the logged-in assistant work on small servers and Vercel.
It reads ``data/sample_knowledge_chunks.json`` once per process and ranks
chunks with a small TF-IDF style keyword score.

Each returned chunk keeps its real source title, organization, and URL.
Nothing here invents a reference.
"""

import json
import math
import re
import threading
from collections import Counter
from pathlib import Path

from django.conf import settings

_TOKEN_RE = re.compile(r"[a-z][a-z0-9]{1,}")
_SPLIT_RE = re.compile(r"[^a-z0-9]+")

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "been", "but", "by", "can", "could",
    "did", "do", "does", "for", "from", "had", "has", "have", "he", "her", "here",
    "him", "his", "how", "i", "if", "in", "into", "is", "it", "its", "just", "me",
    "more", "most", "my", "no", "not", "of", "on", "or", "our", "out", "please",
    "she", "should", "so", "some", "tell", "than", "that", "the", "their", "them",
    "then", "there", "these", "they", "this", "to", "too", "up", "us", "very",
    "was", "we", "were", "what", "when", "where", "which", "who", "why", "will",
    "with", "would", "you", "your", "about", "am", "any", "also", "during", "after",
    "before", "while", "get", "got", "make", "need", "want", "know", "like",
}

# Simple word-to-word map so everyday questions reach medical content.
SYNONYMS = {
    "food": ["nutrition", "diet", "eat", "meal", "foods"],
    "eat": ["nutrition", "diet", "food", "meal"],
    "diet": ["nutrition", "food", "eat"],
    "tired": ["fatigue", "sleep", "rest", "tiredness"],
    "sleepy": ["sleep", "tired", "fatigue"],
    "sick": ["nausea", "vomiting", "morning", "sickness"],
    "throw": ["vomiting", "nausea"],
    "puke": ["vomiting", "nausea"],
    "pain": ["pain", "cramps", "ache", "discomfort"],
    "headache": ["headache", "head"],
    "baby": ["baby", "fetus", "fetal", "infant"],
    "kick": ["movement", "fetal", "kick"],
    "kicks": ["movement", "fetal", "kick"],
    "move": ["movement", "fetal"],
    "water": ["hydration", "fluids", "water"],
    "drink": ["hydration", "fluids", "water"],
    "medicine": ["medication", "medicines", "drugs", "tablets"],
    "medicines": ["medication", "medicine", "drugs"],
    "tablet": ["medication", "medicine", "tablets"],
    "tablets": ["medication", "medicine", "tablets"],
    "walk": ["exercise", "walking", "activity"],
    "walking": ["exercise", "activity"],
    "exercise": ["exercise", "activity", "physical"],
    "sad": ["depression", "mental", "mood", "anxiety"],
    "stress": ["stress", "anxiety", "mental", "wellbeing"],
    "worried": ["anxiety", "stress", "mental"],
    "breastfeed": ["breastfeeding", "lactation", "feeding"],
    "breastfeeding": ["breastfeeding", "lactation"],
    "delivery": ["labour", "labor", "birth", "delivery"],
    "labor": ["labour", "labor", "birth", "contractions"],
    "labour": ["labor", "labour", "birth", "contractions"],
    "bleeding": ["bleeding", "haemorrhage", "vaginal"],
    "fever": ["fever", "temperature", "infection"],
    "bp": ["blood", "pressure", "hypertension", "preeclampsia"],
    "sugar": ["diabetes", "gestational", "glucose"],
    "anemia": ["anaemia", "anemia", "hemoglobin", "iron"],
    "anaemia": ["anemia", "anaemia", "hemoglobin", "iron"],
    "iron": ["iron", "anaemia", "anemia", "supplement"],
    "vaccine": ["vaccination", "vaccines", "immunisation", "td"],
    "vaccination": ["vaccine", "vaccines", "immunisation"],
    "scan": ["ultrasound", "scan", "screening"],
    "weight": ["weight", "gain"],
    "smoke": ["smoking", "tobacco"],
    "smoking": ["smoking", "tobacco"],
    "alcohol": ["alcohol", "drinking"],
    "nepal": ["nepal", "nepalese"],
    "avoid": ["avoid", "safety", "unsafe"],
    "safe": ["safe", "safety"],
    "checkup": ["antenatal", "prenatal", "appointment", "checkups"],
    "checkups": ["antenatal", "prenatal", "appointment"],
    "sleeping": ["sleep", "insomnia", "rest"],
    "insomnia": ["sleep", "rest"],
    "movement": ["fetal", "movement", "kick"],
    "movements": ["fetal", "movement", "kick"],
    "hospital": ["hospital", "birth", "maternity", "care"],
    "birth": ["birth", "labour", "labor", "delivery"],
    "baby": ["baby", "newborn", "infant", "fetal"],
    "pregnant": ["pregnancy", "antenatal", "prenatal"],
    "pregnancy": ["pregnancy", "antenatal", "prenatal"],
    "doctor": ["doctor", "midwife", "hospital", "care", "contact"],
    "call": ["call", "contact", "doctor", "hospital", "urgent"],
}

# Words that describe a topic category. They boost chunks in that category.
CATEGORY_HINTS = {
    "nutrition": ["food", "foods", "eat", "eating", "diet", "meal", "meals", "nutrition", "vitamin", "vitamins", "avoid", "supplement", "supplements"],
    "sleep": ["sleep", "sleeping", "insomnia", "tired", "fatigue", "rest"],
    "exercise": ["exercise", "walk", "walking", "yoga", "activity", "swim", "swimming"],
    "mental-health": ["stress", "stressed", "anxiety", "anxious", "sad", "depression", "depressed", "mood", "worried", "worry", "panic"],
    "medications": ["medicine", "medicines", "medication", "tablet", "tablets", "pill", "pills", "paracetamol", "drug", "drugs"],
    "warning-signs": ["warning", "warnings", "danger", "emergency", "urgent", "bleeding", "fever"],
    "breastfeeding": ["breastfeed", "breastfeeding", "breast", "milk", "lactation"],
    "symptoms": ["nausea", "vomiting", "sick", "headache", "cramp", "cramps", "heartburn", "swelling"],
    "hydration": ["water", "drink", "drinking", "hydration", "thirsty", "fluids"],
    "prenatal-care": ["antenatal", "checkup", "checkups", "appointment", "appointments", "scan", "ultrasound", "vaccine", "vaccination"],
    "postpartum": ["after", "birth", "postpartum", "recovery"],
    "newborn-care": ["newborn", "baby", "infant"],
    "nepal-healthcare": ["nepal", "nepalese"],
    "labor": ["labor", "labour", "delivery", "contractions", "birth"],
    "high-risk-pregnancy": ["high", "risk", "diabetes", "hypertension", "preeclampsia", "pre-eclampsia"],
    "mentalhealth": ["stress", "anxiety", "depression", "mood"],
}

_LOCK = threading.Lock()
_CACHE = {}


def _kb_path():
    configured = getattr(settings, "KNOWLEDGE_BASE_PATH", "")
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / "data" / "sample_knowledge_chunks.json"


def _stem(word):
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith("es"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def tokenize(text):
    words = _TOKEN_RE.findall((text or "").lower())
    return [_stem(w) for w in words if w not in STOPWORDS and len(w) > 1]


def _expand_query_tokens(text):
    base = tokenize(text)
    expanded = list(base)
    for word in base:
        for extra in SYNONYMS.get(word, []):
            expanded.extend(tokenize(extra))
    return expanded


JUNK_TITLE_WORDS = {
    "pdf", "html", "htm", "php", "aspx", "doc", "docx", "final", "download",
    "nglish", "english", "reastfeeding", "ultiple", "no", "code", "untitled",
    "index", "file", "wp-content", "uploads",
}


def _title_from_url(url, fallback):
    slug = (url or "").rstrip("/").split("/")[-1]
    slug = re.sub(r"\.(pdf|html?|php|aspx|docx?)$", "", slug, flags=re.I)
    slug = _SPLIT_RE.sub(" ", slug).strip()
    if not slug or slug.isdigit() or len(slug) < 4:
        return fallback
    small = {"and", "or", "of", "the", "in", "to", "for", "a", "an", "on", "with"}
    raw_words = [w for w in slug.split() if w.lower() not in JUNK_TITLE_WORDS and not w.isdigit()]
    if not raw_words:
        return fallback
    words = []
    for i, w in enumerate(raw_words):
        words.append(w if (i > 0 and w in small) else w.capitalize())
    title = " ".join(words)
    return title if len(title) >= 4 else fallback


def _load():
    path = str(_kb_path())
    with _LOCK:
        cached = _CACHE.get("data")
        if cached and cached["path"] == path:
            return cached

        chunks = []
        seen_ids = set()
        seen_texts = set()
        try:
            with open(path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except (OSError, ValueError):
            raw = []

        for item in raw if isinstance(raw, list) else []:
            if not isinstance(item, dict):
                continue
            text = re.sub(r"\s+", " ", str(item.get("text", ""))).strip()
            chunk_id = str(item.get("id", "")).strip() or f"chunk-{len(chunks) + 1}"
            dedupe_key = re.sub(r"\W+", " ", text.lower()).strip()
            if not text or chunk_id in seen_ids or dedupe_key in seen_texts:
                continue
            seen_ids.add(chunk_id)
            seen_texts.add(dedupe_key)
            org = str(item.get("source_name") or item.get("org") or "Health source").strip()
            url = str(item.get("source_url") or item.get("url") or "").strip()
            title = str(item.get("source_title") or item.get("title") or "").strip() or _title_from_url(url, org)
            doc_tokens = tokenize(text + " " + " ".join(tokenize(title)) + " " + org.replace("_", " "))
            freq = Counter(doc_tokens)
            chunks.append({
                "id": chunk_id,
                "text": text,
                "category": str(item.get("category") or "").strip(),
                "title": title,
                "org": org,
                "url": url,
                "tf": freq,
                "length": max(len(doc_tokens), 1),
            })

        df = Counter()
        for chunk in chunks:
            df.update(chunk["tf"].keys())
        total = len(chunks) or 1
        idf = {term: math.log(1.0 + (total + 1) / (count + 1)) for term, count in df.items()}

        data = {"path": path, "chunks": chunks, "idf": idf, "avg_len": (sum(c["length"] for c in chunks) / total) if chunks else 1}
        _CACHE["data"] = data
        return data


def knowledge_count():
    return len(_load()["chunks"])


def search_knowledge(query, top_k=4, min_score=0.0, categories=None):
    """Return the most relevant public health chunks for a question.

    categories: optional iterable of category names to prefer (for example
    {"warning-signs"}). Other categories are still allowed as a fallback.
    """
    query = re.sub(r"\s+", " ", query or "").strip()
    if not query:
        return []

    data = _load()
    chunks = data["chunks"]
    if not chunks:
        return []

    preferred = {c.lower() for c in (categories or [])}

    q_tokens = _expand_query_tokens(query)
    if not q_tokens:
        q_tokens = tokenize(query)
    if not q_tokens:
        return []

    q_counts = Counter(q_tokens)
    idf = data["idf"]
    avg_len = data["avg_len"]
    q_set = set(q_tokens)
    lowered_query = query.lower()
    query_words = set(_TOKEN_RE.findall(lowered_query))
    query_bigrams = {
        (q_tokens[i], q_tokens[i + 1]) for i in range(len(q_tokens) - 1)
    }

    # Categories that fit this question, based on plain keywords.
    wanted_categories = set()
    for category, hints in CATEGORY_HINTS.items():
        if any(word in query_words for word in hints):
            wanted_categories.add(category)

    scored = []
    for chunk in chunks:
        tf = chunk["tf"]
        score = 0.0
        matched = 0
        for term, q_count in q_counts.items():
            count = tf.get(term, 0)
            if not count:
                continue
            matched += 1
            weight = idf.get(term, 1.0)
            score += (1.0 + min(q_count, 3) * 0.35) * weight * (1.0 + math.log(count))
        if not matched:
            continue

        # Slight length normalisation, then category/title relevance boosts.
        score = score / (1.0 + 0.30 * math.log(1.0 + chunk["length"] / max(avg_len, 1.0)))
        score *= 1.0 + 0.30 * (matched / max(len(q_set), 1))

        category = chunk["category"].lower()
        title_lower = chunk["title"].lower()
        if category in preferred:
            score *= 2.2
        if category in wanted_categories:
            score *= 1.45
        if any(term in title_lower for term in q_set if len(term) > 3):
            score *= 1.30

        # Exact word-pair match gives a small extra boost.
        text_tokens = set(tf.keys())
        if "wh" in query_words or "how" in query_words or "can" in query_words:
            # Question-style chunks usually start with the question they answer.
            if chunk["text"].rstrip().endswith("?") or chunk["text"][:90].count("?") >= 1:
                score *= 1.10
        for left, right in query_bigrams:
            if left in text_tokens and right in text_tokens:
                score += 0.20

        if score > min_score:
            scored.append((score, chunk))

    scored.sort(key=lambda pair: pair[0], reverse=True)

    results = []
    used_urls = set()
    # First pass: one chunk per URL, so answers use different sources.
    # Second pass: allow a second chunk from the same URL if needed.
    for pass_number in (1, 2):
        for score, chunk in scored:
            if len(results) >= top_k:
                break
            if any(r["_id"] == chunk["id"] for r in results):
                continue
            url_key = chunk["url"] or chunk["title"]
            same_url = sum(1 for r in results if (r["url"] or r["title"]) == url_key)
            if pass_number == 1 and same_url >= 1:
                continue
            if same_url >= 2:
                continue
            results.append({
                "_id": chunk["id"],
                "id": chunk["id"],
                "text": chunk["text"],
                "title": chunk["title"],
                "org": chunk["org"],
                "url": chunk["url"],
                "category": chunk["category"],
                "source_name": f"{chunk['title']} — {chunk['org']}" if chunk["title"] else chunk["org"],
                "source_url": chunk["url"],
                "score": round(score, 3),
            })
        if len(results) >= top_k:
            break

    # Drop weak tail matches when there is a much stronger leader.
    if results:
        best = results[0]["score"]
        results = [r for r in results if r["score"] >= best * 0.32]
    for r in results:
        r.pop("_id", None)
    return results


def sources_from_chunks(chunks, limit=4):
    """Convert retrieved chunks to unique, safe reference dicts."""
    sources = []
    seen = set()
    for chunk in chunks or []:
        url = (chunk.get("url") or chunk.get("source_url") or "").strip()
        org = (chunk.get("org") or chunk.get("source_name") or "Health source").strip()
        title = (chunk.get("title") or org).strip()
        key = url or (org + "|" + title)
        if key in seen:
            continue
        if url and not url.startswith(("http://", "https://")):
            url = ""
        seen.add(key)
        sources.append({"name": title, "org": org, "url": url})
        if len(sources) >= limit:
            break
    return sources
