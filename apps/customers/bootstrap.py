from apps.customers.application.customers import CustomerService
from apps.customers.infrastructure.locks import PostgresLocks
from apps.customers.infrastructure.rate_limits import CustomerAdmission
from apps.identity.application.sessions import current_account_id, locked_account_id


def customer_service():
    from django.conf import settings

    return CustomerService(
        current_account_id,
        locked_account_id,
        CustomerAdmission(settings.REGISTRATION_REDIS_URL, settings.CUSTOMERS_RATE_NAMESPACE),
        PostgresLocks(),
    )
