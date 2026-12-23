from dataclasses import dataclass
from typing import Protocol


class DependencyUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Admission:
    allowed: bool
    retry_after: int = 0


class AdmissionPort(Protocol):
    def admit(self, operation: str, source: str, address: str) -> Admission: ...


class CredentialsPort(Protocol):
    def validate_email(self, email: str) -> tuple[str, str]: ...
    def validate_password(self, password: str, email: str) -> str: ...
    def hash_password(self, password: str) -> str: ...
    def new_code(self) -> str: ...
    def protect(self, code: str, generation: str, address: str) -> str: ...
    def matches(self, ciphertext: str, code: str, generation: str, address: str) -> bool: ...
    def reveal(self, ciphertext: str, generation: str, address: str) -> str: ...


class MailPort(Protocol):
    def send(self, address: str, code: str, locale: str) -> None: ...


class PublisherPort(Protocol):
    def publish(self, generation: str) -> None: ...


class InvalidInput(Exception):
    def __init__(self, field):
        self.field = field


class InvalidVerification(Exception):
    pass


class RateLimited(Exception):
    def __init__(self, retry_after):
        self.retry_after = retry_after


class SignInCredentialsPort(Protocol):
    def validate_email(self, email: str) -> tuple[str, str]: ...
    def verify_password(self, password: str, encoded: str | None) -> bool: ...


class SessionTokensPort(Protocol):
    def create(self) -> tuple[str, str]: ...
    def digest(self, token: str | None) -> str | None: ...


class InvalidCredentials(Exception):
    pass


class AuthenticationRequired(Exception):
    pass


class SessionAlreadyActive(Exception):
    pass


class InvalidRecoveryCode(Exception):
    pass


class InvalidRecoveryPassword(Exception):
    pass


class PasswordConfirmationMismatch(Exception):
    pass


class RecoveryMailPort(Protocol):
    def send_recovery_code(self, address: str, code: str, locale: str) -> None: ...
    def send_reset_notice(self, address: str, locale: str, reset_at) -> None: ...
