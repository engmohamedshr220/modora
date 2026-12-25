import hashlib
import secrets

from apps.integrations.domain.credentials import TOKEN_PATTERN
from modora.api.pagination import SignedCursorCodec


class CredentialTokens:
    def create(self):
        token = "mdc_" + secrets.token_urlsafe(32)
        return token, hashlib.sha256(token.encode("ascii")).hexdigest()

    def digest(self, token):
        if not isinstance(token, str) or not TOKEN_PATTERN.fullmatch(token):
            return None
        return hashlib.sha256(token.encode("ascii")).hexdigest()


class CredentialCursors(SignedCursorCodec):
    def __init__(self):
        super().__init__(salt="modora.api_credentials.cursor.v1")
