# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

import os
import secrets
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("MOAI_DATA", ROOT / ".data"))
DATA.mkdir(mode=0o700, exist_ok=True, parents=True)
key = DATA / "session.key"
if not key.exists():
    try:
        with os.fdopen(os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
SECRET_KEY = key.read_text().strip()
if len(SECRET_KEY) < 64:
    raise ImproperlyConfigured("Invalid session key")
DEBUG = False
ALLOWED_HOSTS = os.getenv("MOAI_HOSTS", "localhost,127.0.0.1,[::1]").split(",")
if "*" in ALLOWED_HOSTS:
    raise ImproperlyConfigured("Configure explicit hosts")
CLINIC = os.getenv("MOAI_CLINIC", "Local clinic")
DEMO = os.getenv("MOAI_DEMO", "0") == "1"
if os.getenv("MOAI_COPY_MRP", "1") not in ("0", "1"):
    raise ImproperlyConfigured("MOAI_COPY_MRP must be 0 or 1.")
COPY_MRP = os.getenv("MOAI_COPY_MRP", "1") == "1"
BATCH_UPLOADS = os.getenv("MOAI_BATCH_UPLOADS", "1") == "1"
try:
    BATCH_RETENTION_DAYS = int(os.getenv("MOAI_BATCH_RETENTION_DAYS", "0"))
    if not 0 <= BATCH_RETENTION_DAYS <= 365000:
        raise ValueError
except ValueError as exc:
    raise ImproperlyConfigured("Invalid MOAI_BATCH_RETENTION_DAYS.") from exc
ROOT_URLCONF = "moai.urls"
USE_TZ = True
TIME_ZONE = os.getenv("MOAI_TIME_ZONE", "America/Toronto")
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_htmx",
    "moai",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "moai.middleware.Privacy",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "moai.views.context",
            ]
        },
    }
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA / "ledger.sqlite",
        "OPTIONS": {
            "transaction_mode": "IMMEDIATE",
            "timeout": 5,
            "init_command": "PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;PRAGMA recursive_triggers=ON;",
        },
    }
}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.Argon2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
        "OPTIONS": {"min_length": 12},
    },
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
]
LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"
LOGOUT_REDIRECT_URL = LOGIN_URL
SESSION_COOKIE_AGE = 8 * 3600
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.getenv("MOAI_HTTPS", "0") == "1"
if SESSION_COOKIE_SECURE:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 2592000
SECURE_REFERRER_POLICY = "same-origin"
STATIC_URL = "/static/"
STATIC_ROOT = ROOT / "public" if (ROOT / "public").exists() else None
WHITENOISE_USE_FINDERS = True
MEDIA_ROOT = DATA / "vault"
FILE_UPLOAD_PERMISSIONS = 0o600
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o700
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DATA_UPLOAD_MAX_NUMBER_FILES = 1
MAX_BYTES = 25 * 1024 * 1024
# Keep framework error pages, POST bodies and patient URLs out of routine logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"quiet": {"class": "logging.NullHandler"}},
    "loggers": {
        "django.request": {"handlers": ["quiet"], "propagate": False},
        "django.security": {"handlers": ["quiet"], "propagate": False},
    },
}
CARLOS_CONFIG = os.getenv("MOAI_CARLOS_CONFIG", "/run/secrets/carlos.json")
