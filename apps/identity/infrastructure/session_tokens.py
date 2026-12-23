import hashlib
import re
import secrets

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)


class SessionTokens:
    def create(self):
        token = secrets.token_urlsafe(32)
        return token, hashlib.sha256(token.encode("ascii")).hexdigest()

    def digest(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return None
        return hashlib.sha256(token.encode("ascii")).hexdigest()
