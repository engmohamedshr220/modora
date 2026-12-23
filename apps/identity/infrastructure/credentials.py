import hmac
import json
import secrets
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import (
    check_password,
    get_hasher,
    identify_hasher,
    is_password_usable,
    make_password,
)
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from apps.identity.application.ports import DependencyUnavailable, InvalidInput
from apps.identity.domain.policies import (
    canonical_address,
    normalize_password,
    password_length_valid,
)


class DjangoCredentials:
    def __init__(self, key):
        self.cipher = Fernet(key.encode()) if key else None

    def validate_email(self, email):
        try:
            recipient, canonical = canonical_address(email)
            validate_email(recipient)
        except (ValueError, UnicodeError, ValidationError) as error:
            raise InvalidInput("email") from error
        return recipient, canonical

    def validate_password(self, password, email):
        password = normalize_password(password)
        if not password_length_valid(password):
            raise InvalidInput("password")
        user = get_user_model()(email=email, username=email.split("@")[0])
        try:
            validate_password(password, user)
        except ValidationError as error:
            raise InvalidInput("password") from error
        return password

    def hash_password(self, password):
        return make_password(password)

    def new_code(self):
        return secrets.token_urlsafe(18)

    def protect(self, code, generation, address):
        if not self.cipher:
            raise DependencyUnavailable
        payload = json.dumps([generation, address, code], separators=(",", ":")).encode()
        return self.cipher.encrypt(payload).decode()

    def reveal(self, ciphertext, generation, address):
        if not self.cipher:
            raise DependencyUnavailable
        try:
            gen, email, code = json.loads(self.cipher.decrypt(ciphertext.encode()))
            if gen != generation or email != address:
                raise DependencyUnavailable
            return code
        except (InvalidToken, ValueError, TypeError) as error:
            raise DependencyUnavailable from error

    def matches(self, ciphertext, code, generation, address):
        return hmac.compare_digest(self.reveal(ciphertext, generation, address), code)


def configured_credentials():
    return DjangoCredentials(settings.REGISTRATION_CODE_KEY)


@lru_cache(maxsize=4)
def dummy_password_hash(algorithm):
    return make_password(secrets.token_urlsafe(32), hasher=algorithm)


class SignInCredentials(DjangoCredentials):
    def __init__(self):
        super().__init__("")

    def verify_password(self, password, encoded):
        dummy = dummy_password_hash(get_hasher().algorithm)
        try:
            usable = bool(encoded and is_password_usable(encoded))
            if usable:
                identify_hasher(encoded)
        except ValueError:
            usable = False
        matched = check_password(normalize_password(password), encoded if usable else dummy)
        return usable and matched
