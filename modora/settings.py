import os
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


def required_setting(name):
    value = os.environ.get(name)
    if not value:
        raise ImproperlyConfigured(f"Missing required setting: {name}")
    return value


SECRET_KEY = required_setting("DJANGO_SECRET_KEY")
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "rest_framework",
    "apps.identity.apps.IdentityConfig",
    "apps.workspaces.apps.WorkspacesConfig",
    "apps.integrations.apps.IntegrationsConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.identity.api.session_transport.SessionResponseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
]
ROOT_URLCONF = "modora.urls"
WSGI_APPLICATION = "modora.wsgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": required_setting("POSTGRES_DB"),
        "USER": required_setting("POSTGRES_USER"),
        "PASSWORD": required_setting("POSTGRES_PASSWORD"),
        "HOST": required_setting("POSTGRES_HOST"),
        "PORT": "5432",
        "OPTIONS": {"connect_timeout": 3, "options": "-c statement_timeout=3000"},
    }
}
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": required_setting("REDIS_CACHE_URL"),
        "OPTIONS": {"socket_connect_timeout": 2, "socket_timeout": 2},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
TIME_ZONE = "UTC"
LANGUAGE_CODE = "en"

CELERY_BROKER_URL = required_setting("CELERY_BROKER_URL")
CELERY_RESULT_BACKEND = required_setting("CELERY_RESULT_BACKEND")
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_IMPORTS = ("modora.tasks", "apps.identity.tasks")
CELERY_TASK_ALWAYS_EAGER = False
CELERY_TASK_PUBLISH_RETRY = False
CELERY_BROKER_CONNECTION_TIMEOUT = 3
CELERY_BROKER_TRANSPORT_OPTIONS = {
    "socket_connect_timeout": 2,
    "socket_timeout": 2,
    "max_retries": 0,
}
CELERY_REDIS_SOCKET_CONNECT_TIMEOUT = 2
CELERY_REDIS_SOCKET_TIMEOUT = 2
CELERY_RESULT_EXPIRES = 60
CELERY_RESULT_BACKEND_ALWAYS_RETRY = False
CELERY_TASK_SOFT_TIME_LIMIT = 10
CELERY_TASK_TIME_LIMIT = 15

REGISTRATION_CODE_KEY = os.environ.get("REGISTRATION_CODE_KEY", "")
REGISTRATION_MAIL_ENABLED = (
    os.environ.get("REGISTRATION_MAIL_ENABLED") == "1"
    and bool(os.environ.get("EMAIL_HOST"))
    and bool(os.environ.get("REGISTRATION_FROM_EMAIL"))
)
REGISTRATION_ORIGIN = os.environ.get("REGISTRATION_ORIGIN", "http://127.0.0.1:5173")
REGISTRATION_REDIS_URL = CACHES["default"]["LOCATION"]
REGISTRATION_RATE_NAMESPACE = os.environ.get(
    "REGISTRATION_RATE_NAMESPACE", "modora:identity:registration:v1"
)
REGISTRATION_LIMITS = {
    "send_operation_source": (12, 3600),
    "send_operation_address": (3, 3600),
    "send_source": (20, 3600),
    "send_address": (5, 3600),
    "cooldown": (1, 60),
    "send_global": (60, 60),
    "complete_source": (40, 900),
    "complete_address": (10, 900),
    "complete_global": (60, 60),
}
PLATFORM_RECOVERY_RATE_NAMESPACE = "modora:identity:recovery:v1"
PLATFORM_RECOVERY_LIMITS = {
    "send_source": (12, 3600),
    "send_address": (4, 3600),
    "cooldown": (1, 60),
    "send_global": (45, 60),
    "complete_source": (20, 900),
    "complete_address": (5, 900),
    "complete_global": (40, 60),
}
PLATFORM_RECOVERY_REPORT_TO = os.environ.get("PLATFORM_RECOVERY_REPORT_TO", "")
PLATFORM_SIGNIN_RATE_NAMESPACE = "modora:identity:signin:v1"
PLATFORM_SIGNIN_LIMITS = {"source": (20, 900), "address": (8, 900), "global": (60, 60)}
PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP = os.environ.get("PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP") == "1"
_identity_origin = urlsplit(REGISTRATION_ORIGIN)
if _identity_origin.hostname:
    _identity_host = _identity_origin.hostname
    if ":" in _identity_host:
        _identity_host = f"[{_identity_host}]"
    if _identity_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(_identity_host)
PLATFORM_SESSION_LOOPBACK_HTTP = (
    PLATFORM_SESSION_ALLOW_LOOPBACK_HTTP
    and _identity_origin.scheme == "http"
    and _identity_origin.hostname in ("localhost", "127.0.0.1", "::1")
)
CSRF_COOKIE_SECURE = not PLATFORM_SESSION_LOOPBACK_HTTP
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_FAILURE_VIEW = "apps.identity.api.session_transport.csrf_failure"

REGISTRATION_TRUST_PROXY = os.environ.get("REGISTRATION_TRUST_PROXY") == "1"
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "1025"))
EMAIL_TIMEOUT = 5
DEFAULT_FROM_EMAIL = os.environ.get("REGISTRATION_FROM_EMAIL", "noreply@localhost")
DATA_UPLOAD_MAX_MEMORY_SIZE = 8192
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
]
CELERY_BEAT_SCHEDULE = {
    "identity-recovery-sweep": {
        "task": "identity.sweep_recovery",
        "schedule": 15.0,
        "options": {"expires": 14},
    },
    "identity-session-cleanup": {
        "task": "identity.purge_platform_sessions",
        "schedule": 3600.0,
        "options": {"expires": 3500},
    },
    "identity-delivery-sweep": {
        "task": "identity.sweep",
        "schedule": 60.0,
        "options": {"expires": 55},
    },
}
# Django's development server and request error logger include request paths.
# Registration accepts secrets only in bodies; suppress these logs as well.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {
        name: {"handlers": ["null"], "propagate": False}
        for name in ("django.server", "django.request", "django.security", "django.db.backends")
    },
}

WORKSPACE_RATE_NAMESPACE = "modora:workspaces:provision:v1"
WORKSPACE_CREATE_LIMITS = {"account": (10, 60), "source": (60, 60)}

WORKSPACE_SETTINGS_RATE_NAMESPACE = "modora:workspaces:settings:v1"
WORKSPACE_SETTINGS_LIMITS = {"account_workspace": (30, 60), "source": (120, 60)}
