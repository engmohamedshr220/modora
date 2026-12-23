import base64
import os
import re

from django.core.exceptions import ImproperlyConfigured

from modora.settings import *  # noqa: F403

project = os.environ.get("MODORA_TEST_PROJECT", "")
database = DATABASES["default"]  # noqa: F405
if (
    not re.fullmatch(r"modora-ci-[a-z0-9-]+", project)
    or database["HOST"] != "postgres"
    or database["NAME"] != "modora_ci"
    or database["USER"] != "modora_ci"
):
    raise ImproperlyConfigured("Integration tests require an invocation-owned CI database.")

INSTALLED_APPS = [*INSTALLED_APPS, "tests.migration_fixture"]  # noqa: F405
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
REGISTRATION_MAIL_ENABLED = True
REGISTRATION_CODE_KEY = base64.urlsafe_b64encode(b"synthetic-test-key".ljust(32, b"0")).decode()
