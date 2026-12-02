import os
import gzip
import shutil
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ.get(
    "DJANGO_SECRET_KEY",
    "django-insecure-hac-34-timeline-4d-structural-tracker-key"
)

IS_VERCEL = os.environ.get("VERCEL") == "1" or os.environ.get("VERCEL_ENV") is not None
DEBUG = os.environ.get("DJANGO_DEBUG", "False" if IS_VERCEL else "True").lower() in ("true", "1", "yes")

ALLOWED_HOSTS = ["*", ".vercel.app", "127.0.0.1", "localhost"]

CSRF_TRUSTED_ORIGINS = [
    "https://*.vercel.app",
    "http://127.0.0.1:8000",
    "http://localhost:8000",
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "viewer_app",
    "tracker",
    "timeline_4d",
    "scurve_app",
]

MIDDLEWARE = [
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
]

ROOT_URLCONF = "timeline_project.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "timeline_project.wsgi.application"

# Database configuration:
# 1. If DATABASE_URL / POSTGRES_URL is set (e.g. Vercel Postgres / Neon / Supabase), use PostgreSQL.
# 2. If running on Vercel serverless without Postgres, copy bundled db/tracker.sqlite3 to writable /tmp/tracker.sqlite3.
# 3. Locally, use BASE_DIR / "db" / "tracker.sqlite3" directly.
DB_URL = os.environ.get("POSTGRES_URL") or os.environ.get("DATABASE_URL")
BUNDLED_SQLITE = BASE_DIR / "db" / "tracker.sqlite3"
BUNDLED_SQLITE_GZ = BASE_DIR / "db" / "tracker.sqlite3.gz"

if DB_URL and DB_URL.startswith(("postgres://", "postgresql://")):
    parsed = urlparse(DB_URL)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": parsed.path.lstrip("/"),
            "USER": parsed.username,
            "PASSWORD": parsed.password,
            "HOST": parsed.hostname,
            "PORT": parsed.port or 5432,
            "OPTIONS": {"sslmode": "require"},
        }
    }
elif IS_VERCEL or not BUNDLED_SQLITE.exists():
    TMP_SQLITE = Path("/tmp/tracker.sqlite3") if IS_VERCEL else BUNDLED_SQLITE
    if not TMP_SQLITE.exists():
        try:
            TMP_SQLITE.parent.mkdir(parents=True, exist_ok=True)
            if BUNDLED_SQLITE.exists():
                shutil.copyfile(BUNDLED_SQLITE, TMP_SQLITE)
            elif BUNDLED_SQLITE_GZ.exists():
                with gzip.open(BUNDLED_SQLITE_GZ, "rb") as f_in, open(TMP_SQLITE, "wb") as f_out:
                    shutil.copyfileobj(f_in, f_out)
        except Exception:
            pass
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": TMP_SQLITE,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BUNDLED_SQLITE,
        }
    }

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

X_FRAME_OPTIONS = "SAMEORIGIN"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
