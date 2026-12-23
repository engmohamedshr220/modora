from cryptography.fernet import Fernet

from apps.identity.application.ports import Admission
from apps.identity.application.services import RegistrationService
from apps.identity.infrastructure.credentials import DjangoCredentials
from apps.identity.models import EmailVerificationChallenge


class AllowAdmission:
    def admit(self, operation, source, address):
        return Admission(True)


class NoPublisher:
    def publish(self, generation):
        pass


def make_service():
    credentials = DjangoCredentials(Fernet.generate_key().decode())
    return RegistrationService(credentials, AllowAdmission(), NoPublisher(), True)


def current_code(service, address):
    row = EmailVerificationChallenge.objects.get(canonical_email=address)
    return service.credentials.reveal(row.encrypted_code, str(row.generation), address)
