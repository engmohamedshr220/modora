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
    "apps.catalog.apps.CatalogConfig",
    "apps.booking.apps.BookingConfig",
    "apps.customers.apps.CustomersConfig",
    "apps.crm.apps.CrmConfig",
    "apps.billing.apps.BillingConfig",
    "apps.payments.apps.PaymentsConfig",
    "apps.orders.apps.OrdersConfig",
    "apps.legal.apps.LegalConfig",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "modora.api.transport.V1ContractMiddleware",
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
CELERY_IMPORTS = (
    "modora.tasks",
    "apps.identity.tasks",
    "apps.integrations.tasks",
    "apps.booking.tasks",
    "apps.workspaces.tasks",
    "apps.payments.tasks",
)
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
    "booking-capacity-hold-expiry-sweep": {
        "task": "booking.sweep_expired_capacity_holds",
        "schedule": 30.0,
        "options": {"expires": 28},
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
    "integrations-idempotency-cleanup": {
        "task": "integrations.purge_expired_idempotency_records",
        "schedule": 3600.0,
        "options": {"expires": 3500},
    },
    "integrations-webhook-delivery-sweep": {
        "task": "integrations.sweep_webhook_deliveries",
        "schedule": 30.0,
        "options": {"expires": 28},
    },
    "booking-notification-sweep": {
        "task": "booking.sweep_notifications",
        "schedule": 30.0,
        "options": {"expires": 28},
    },
    "workspaces-staff-invitation-sweep": {
        "task": "workspaces.sweep_staff_invitations",
        "schedule": 30.0,
        "options": {"expires": 28},
    },
    "payments-reconcile-unknown-sweep": {
        "task": "payments.reconcile_unknown_payments",
        "schedule": 60.0,
        "options": {"expires": 55},
    },
    "payments-reconcile-refunds-sweep": {
        "task": "payments.reconcile_unknown_refunds",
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

WORKSPACE_ONBOARDING_RATE_NAMESPACE = "modora:workspaces:onboarding:v1"
WORKSPACE_ONBOARDING_LIMITS = {"account_workspace": (30, 60), "source": (120, 60)}

WORKSPACE_STAFF_RATE_NAMESPACE = "modora:workspaces:staff:v1"
WORKSPACE_STAFF_LIMITS = {
    "accessible": (("account", 60, 60), ("source", 120, 60)),
    "list": (("account_workspace", 60, 60), ("source", 120, 60)),
    "invite": (("account_workspace", 10, 60), ("workspace", 30, 3600), ("source", 30, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
    "revoke": (("account_workspace", 30, 60), ("source", 60, 60)),
    "accept": (("account", 10, 900), ("source", 20, 900)),
}
STAFF_INVITATION_LIFETIME_DAYS = 7
STAFF_INVITATION_TOKEN_KEY = os.environ.get("STAFF_INVITATION_TOKEN_KEY", "")

WORKSPACE_ORG_RATE_NAMESPACE = "modora:workspaces:org:v1"
WORKSPACE_ORG_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

IDEMPOTENCY_RETENTION_HOURS = 24

CREDENTIAL_LIMITS = {
    "list": (("account_workspace", 60, 60), ("source", 120, 60)),
    "mutate": (("account_workspace", 10, 60), ("source", 30, 60)),
    "revoke": (("account_workspace", 30, 60), ("source", 60, 60)),
    "bearer_source": (("source", 120, 60),),
    "bearer_verified": (("credential", 60, 60), ("workspace", 300, 60)),
}

WEBHOOK_SIGNING_SECRET_KEY = os.environ.get("WEBHOOK_SIGNING_SECRET_KEY", "")
WEBHOOK_ALLOW_LOOPBACK_HTTP = os.environ.get("WEBHOOK_ALLOW_LOOPBACK_HTTP") == "1"
WEBHOOK_SECRET_ROTATION_GRACE_HOURS = 24
WEBHOOK_LIMITS = {
    "list": (("account_workspace", 60, 60), ("source", 120, 60)),
    "mutate": (("account_workspace", 10, 60), ("source", 30, 60)),
    "toggle": (("account_workspace", 30, 60), ("source", 60, 60)),
}

WEBHOOK_DELIVERY_TIMEOUT_SECONDS = 5
WEBHOOK_DELIVERY_MAX_ATTEMPTS = 5
WEBHOOK_DELIVERY_BACKOFF_SECONDS = (60, 300, 1800, 7200)
WEBHOOK_DELIVERY_STALE_SECONDS = 120
WEBHOOK_DELIVERY_SWEEP_BATCH = 100
WEBHOOK_DELIVERY_HISTORY_LIMITS = {
    "list": (("account_workspace", 60, 60), ("source", 120, 60)),
    "replay": (("account_workspace", 20, 60), ("source", 60, 60)),
}

CATALOG_PROFILE_RATE_NAMESPACE = "modora:catalog:profile:v1"
CATALOG_PROFILE_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CATALOG_LOCATION_RATE_NAMESPACE = "modora:catalog:locations:v1"
CATALOG_LOCATION_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CATALOG_SERVICE_RATE_NAMESPACE = "modora:catalog:services:v1"
CATALOG_SERVICE_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CATALOG_PROVIDER_RATE_NAMESPACE = "modora:catalog:providers:v1"
CATALOG_PROVIDER_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CATALOG_RESOURCE_RATE_NAMESPACE = "modora:catalog:resources:v1"
CATALOG_RESOURCE_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CATALOG_PUBLIC_PROFILE_RATE_NAMESPACE = "modora:catalog:public_profile:v1"
CATALOG_PUBLIC_PROFILE_LIMITS = {
    "read": (("source", 120, 60),),
}

CUSTOMERS_RATE_NAMESPACE = "modora:customers:v1"
CUSTOMERS_LIMITS = {
    "read": (("account_workspace", 60, 60), ("source", 120, 60)),
    "write": (("account_workspace", 30, 60), ("source", 60, 60)),
}

CRM_RATE_NAMESPACE = "modora:crm:leads:v1"
CRM_LIMITS = {
    "read": (("workspace", 240, 60), ("caller", 120, 60), ("source", 300, 60)),
    "write": (("workspace", 120, 60), ("caller", 30, 60), ("source", 120, 60)),
}

BILLING_RATE_NAMESPACE = "modora:billing:v1"
BILLING_LIMITS = {
    "read": (("workspace", 240, 60), ("caller", 120, 60), ("source", 300, 60)),
    "write": (("workspace", 120, 60), ("caller", 30, 60), ("source", 120, 60)),
}

PAYMENTS_RATE_NAMESPACE = "modora:payments:v1"
PAYMENT_WEBHOOK_RATE_NAMESPACE = "modora:payments:webhooks:v1"
PAYMENTS_SANDBOX_ENABLED = os.environ.get("MODORA_PAYMENTS_SANDBOX_ENABLED") == "1"
PAYMENT_GATEWAY_SECRET_KEY = os.environ.get("PAYMENT_GATEWAY_SECRET_KEY", "")
PAYMENTS_TIMEOUT_UNKNOWN_SECONDS = int(os.environ.get("PAYMENTS_TIMEOUT_UNKNOWN_SECONDS", "900"))
PAYMENTS_LIMITS = {
    "read": (("workspace", 240, 60), ("caller", 120, 60), ("source", 300, 60)),
    "config": (("workspace", 60, 60), ("caller", 20, 60), ("source", 60, 60)),
    "checkout": (("workspace", 120, 60), ("caller", 30, 60), ("source", 120, 60)),
    "reconcile": (("workspace", 60, 60), ("caller", 20, 60), ("source", 60, 60)),
    "refund": (("workspace", 60, 60), ("caller", 20, 60), ("source", 60, 60)),
    "webhook": (("source", 120, 60), ("config", 120, 60)),
}


PUBLIC_BOOKING_LIMITS = {
    "read": (("source", 120, 60),),
    "write": (("source", 20, 60),),
}

ORDERS_RATE_NAMESPACE = "modora:orders:v1"
PUBLIC_ORDERS_RATE_NAMESPACE = "modora:orders:public:v1"
ORDERS_LIMITS = {
    "read": (("workspace", 240, 60), ("caller", 120, 60), ("source", 300, 60)),
    "write": (("workspace", 120, 60), ("caller", 30, 60), ("source", 120, 60)),
}
PUBLIC_ORDERS_LIMITS = {
    "read": (("source", 120, 60),),
    "write": (("source", 20, 60),),
}

LEGAL_RATE_NAMESPACE = "modora:legal:v1"
LEGAL_LIMITS = {
    "read": (("workspace", 240, 60), ("caller", 120, 60), ("source", 300, 60)),
    "write": (("workspace", 120, 60), ("caller", 30, 60), ("source", 120, 60)),
    "upload": (("workspace", 60, 60), ("caller", 20, 60), ("source", 60, 60)),
    "download": (("workspace", 120, 60), ("caller", 60, 60), ("source", 120, 60)),
}
LEGAL_DOCUMENT_STORAGE_ROOT = os.environ.get(
    "LEGAL_DOCUMENT_STORAGE_ROOT", "/var/lib/modora/legal-documents"
)
LEGAL_DOCUMENT_ENCRYPTION_KEY = os.environ.get("LEGAL_DOCUMENT_ENCRYPTION_KEY", "")
LEGAL_DOCUMENT_MAX_BYTES = 5 * 1024 * 1024
