"""Configuración de OSC_Team_platforms.

Todo valor dependiente del entorno se lee de variables de entorno (.env).
Ver `.env.example` para la lista completa.
"""
from __future__ import annotations

from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")  # no pisa variables ya definidas

DEBUG: bool = env.bool("DJANGO_DEBUG", default=False)

SECRET_KEY: str = env.str("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    raise ImproperlyConfigured(
        "Falta DJANGO_SECRET_KEY. Copia .env.example a .env y define una clave."
    )

ALLOWED_HOSTS: list[str] = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
CSRF_TRUSTED_ORIGINS: list[str] = env.list("DJANGO_CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts",
    "portal",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "config.middleware.SecurityHeadersMiddleware",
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
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# --- Base de datos -----------------------------------------------------------
# SQLite en desarrollo. Para PostgreSQL: DATABASE_URL=postgres://user:pass@host:5432/db
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{(BASE_DIR / 'db.sqlite3').as_posix()}"),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Usuarios ----------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internacionalización ----------------------------------------------------
LANGUAGE_CODE = "es"
TIME_ZONE: str = env.str("DJANGO_TIME_ZONE", default="America/Lima")
USE_I18N = True
USE_TZ = True

# --- Archivos estáticos ------------------------------------------------------
STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

# --- Seguridad ---------------------------------------------------------------
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# Activar cuando el portal se sirva por HTTPS.
SESSION_COOKIE_SECURE: bool = env.bool("DJANGO_SECURE_COOKIES", default=False)
CSRF_COOKIE_SECURE: bool = SESSION_COOKIE_SECURE
SECURE_SSL_REDIRECT: bool = env.bool("DJANGO_SSL_REDIRECT", default=False)
SECURE_HSTS_SECONDS: int = env.int("DJANGO_HSTS_SECONDS", default=0)

# --- Portal ------------------------------------------------------------------
# Proveedor de autenticación del portal (ver accounts/auth/__init__.py).
# Etapa 1: usuario simulado, solo con DEBUG=True. Etapa 2: login real.
PORTAL_AUTH_PROVIDER: str = env.str(
    "PORTAL_AUTH_PROVIDER", default="accounts.auth.simulated.SimulatedAuthProvider"
)
# Etapa 1 (solo DEBUG=True): usuario con el que se entra si aún no se eligió ninguno en
# "Simular usuario". Vacío = mostrar el selector.
PORTAL_SIMULATED_DEFAULT_USER: str = env.str("PORTAL_SIMULATED_DEFAULT_USER", default="om_admin")
PORTAL_ALLOW_CROSS_TEAM_BROWSING: bool = env.bool("PORTAL_ALLOW_CROSS_TEAM_BROWSING", default=True)
# True solo si el portal está detrás de un proxy propio (Nginx) que fija X-Forwarded-For.
PORTAL_TRUST_X_FORWARDED_FOR: bool = env.bool("PORTAL_TRUST_X_FORWARDED_FOR", default=False)
# Health check opcional: indicador verde/rojo por web en la vista de módulo.
PORTAL_HEALTHCHECK_ENABLED: bool = env.bool("PORTAL_HEALTHCHECK_ENABLED", default=False)
PORTAL_HEALTHCHECK_TIMEOUT: float = env.float("PORTAL_HEALTHCHECK_TIMEOUT", default=2.0)
PORTAL_HEALTHCHECK_CACHE_SECONDS: int = env.int("PORTAL_HEALTHCHECK_CACHE_SECONDS", default=60)
PORTAL_HEALTHCHECK_VERIFY_TLS: bool = env.bool("PORTAL_HEALTHCHECK_VERIFY_TLS", default=True)
# Content-Security-Policy (ver config/middleware.py).
PORTAL_CSP_ENABLED: bool = env.bool("PORTAL_CSP_ENABLED", default=True)
PORTAL_SEED_CATALOG: Path = BASE_DIR / "config" / "seed_catalog.yaml"
# Contraseña de los usuarios de demo que crea `seed_portal`. SOLO desarrollo.
SEED_DEMO_PASSWORD: str = env.str("SEED_DEMO_PASSWORD", default="")

# --- Logging -----------------------------------------------------------------
LOG_LEVEL: str = env.str("DJANGO_LOG_LEVEL", default="INFO")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"},
    },
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "accounts": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
        "portal": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}
