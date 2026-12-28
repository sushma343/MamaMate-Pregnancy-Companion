"""
MamaMate - Django settings
Reads all secrets/config from environment variables (.env locally, dashboard env vars on Render/Vercel).
"""
import os
import shutil
from pathlib import Path
from datetime import timedelta

import dj_database_url
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent

ON_VERCEL = bool(os.environ.get("VERCEL"))

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "True" if not ON_VERCEL else "False") == "True"

_default_hosts = "localhost,127.0.0.1"
if ON_VERCEL:
    _default_hosts += ",.vercel.app"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", _default_hosts).split(",") if h.strip()]
if ON_VERCEL and ".vercel.app" not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(".vercel.app")

# Render and Vercel terminate HTTPS and forward plain HTTP internally -- without
# this, Django thinks every request is insecure and CSRF/redirect logic misbehaves.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

_csrf_env = os.environ.get("CSRF_TRUSTED_ORIGINS", "")
CSRF_TRUSTED_ORIGINS = [o.strip() for o in _csrf_env.split(",") if o.strip()] if _csrf_env else []
if ON_VERCEL and "https://*.vercel.app" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append("https://*.vercel.app")

# --- Applications ---
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",

    # MamaMate apps
    "apps.accounts",
    "apps.health_profile",
    "apps.psychometric",
    "apps.tracker",
    "apps.mood",
    "apps.forum",
    "apps.wellness_rag",
    "apps.pdf_insight",
    "apps.hospital_portal",
    "apps.daily_wellness",
    "apps.trimester_analysis",
    "apps.pregnancy_dashboard",
    "apps.insights",
    "apps.doctor_chat",
    "apps.anc_clinical",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.doctor_chat.context_processors.unread_chat_count",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# --- Custom user model ---
AUTH_USER_MODEL = "accounts.User"

# --- Database ---
# Local dev: sqlite file db.sqlite3.
# Render / other hosts: set DATABASE_URL to the managed Postgres connection string.
# Vercel serverless: the project folder is read-only, so copy the bundled clean
# database to /tmp on cold start. Data written there is temporary (resets when
# the serverless instance restarts). For lasting cloud data, set DATABASE_URL
# to a hosted Postgres database (for example Neon or Render Postgres).
if ON_VERCEL and not os.environ.get("DATABASE_URL"):
    _tmp_db = "/tmp/mamamate.sqlite3"
    if not os.path.exists(_tmp_db):
        for _candidate in (
            BASE_DIR / "deploy" / "db.clean.sqlite3",
            BASE_DIR / "db.sqlite3",
        ):
            try:
                if _candidate.exists():
                    shutil.copyfile(_candidate, _tmp_db)
                    break
                _encoded = _candidate.with_name(_candidate.name + ".b64")
                if _encoded.exists():
                    import base64
                    _tmp_db_bytes = base64.b64decode(_encoded.read_text(encoding="ascii"))
                    with open(_tmp_db, "wb") as _handle:
                        _handle.write(_tmp_db_bytes)
                    break
            except (OSError, ValueError):
                pass
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": _tmp_db,
        }
    }
else:
    DATABASES = {
        "default": dj_database_url.config(
            default=os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
            conn_max_age=600,
        )
    }

# --- DRF + JWT ---
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=6),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
}

CORS_ALLOW_ALL_ORIGINS = DEBUG  # tighten this in production

# --- Password validation ---
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Session-based auth for the mother-facing web pages ---

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "dashboard"
LOGOUT_REDIRECT_URL = "login"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kathmandu"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_STORAGE = "whitenoise.storage.CompressedStaticFilesStorage"

MEDIA_URL = "media/"
MEDIA_ROOT = Path("/tmp/mamamate_media") if ON_VERCEL else (BASE_DIR / "media")
# Uploaded files are local (or /tmp on Vercel). Use object storage for lasting
# file storage in production.

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- LLM configuration ---
# Primary: xAI Grok (OpenAI-compatible Chat Completions API).
XAI_API_KEY = os.environ.get("XAI_API_KEY", "")
XAI_MODEL = os.environ.get("XAI_MODEL", "grok-4.7")
XAI_BASE_URL = os.environ.get("XAI_BASE_URL", "https://api.x.ai/v1")

# Optional fallback: Groq.
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "openai/gpt-oss-120b")

# Local retrieval settings.
KNOWLEDGE_BASE_PATH = os.environ.get("KNOWLEDGE_BASE_PATH", str(BASE_DIR / "data" / "sample_knowledge_chunks.json"))

# Vector store mode: "chroma" for local dev/Colab, "pgvector" for deployed hosts.
VECTOR_STORE_BACKEND = os.environ.get("VECTOR_STORE_BACKEND", "chroma")
CHROMA_PERSIST_DIR = os.environ.get("CHROMA_PERSIST_DIR", str(BASE_DIR / "chroma_store"))
EMBEDDING_MODEL_NAME = os.environ.get("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2")

if ON_VERCEL:
    # Production cookie hardening on HTTPS serverless hosting.
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"
