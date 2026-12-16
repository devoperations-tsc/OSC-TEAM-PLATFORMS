"""Settings para pytest: valores deterministas, independientes del .env local."""
import os

os.environ.setdefault("DJANGO_SECRET_KEY", "solo-para-pruebas")

from .settings import *  # noqa: E402,F401,F403

DEBUG = False
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
PORTAL_ALLOW_CROSS_TEAM_BROWSING = True
SEED_DEMO_PASSWORD = ""
PORTAL_AUTH_PROVIDER = "accounts.auth.simulated.SimulatedAuthProvider"
PORTAL_SIMULATED_DEFAULT_USER = ""
PORTAL_TRUST_X_FORWARDED_FOR = False
PORTAL_HEALTHCHECK_ENABLED = False
PORTAL_HEALTHCHECK_TIMEOUT = 2.0
PORTAL_HEALTHCHECK_CACHE_SECONDS = 60
PORTAL_HEALTHCHECK_VERIFY_TLS = True
PORTAL_CSP_ENABLED = True
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
