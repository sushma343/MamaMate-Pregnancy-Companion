#!/usr/bin/env bash
set -o errexit

pip install -r requirements-full.txt
python manage.py collectstatic --no-input
python manage.py migrate
python manage.py ensure_superuser

# Idempotent -- matches on `code`
python manage.py seed_wellness_tips data/wellness_tips.json

# Idempotent -- matches on (start_week, end_week)
python manage.py seed_baby_facts data/baby_facts.json

# Idempotent -- matches on `code`
python manage.py seed_insight_suggestions data/insight_suggestions.json

# ⚠️ Held back until ingest_chunks() is confirmed to upsert rather than
# blind-add -- otherwise every deploy this week duplicates your knowledge
# base chunks in the vector store.
# python manage.py ingest_knowledge data/sample_knowledge_chunks.json