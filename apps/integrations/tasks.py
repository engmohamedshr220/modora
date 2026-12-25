from celery import shared_task

from apps.integrations.application.idempotency import purge_expired_idempotency_records
from apps.integrations.bootstrap import webhook_delivery_service


@shared_task(name="integrations.purge_expired_idempotency_records")
def purge_expired_idempotency_records_task():
    return purge_expired_idempotency_records()


@shared_task(name="integrations.deliver_webhook")
def deliver_webhook_task(delivery_id: str):
    return webhook_delivery_service().deliver(delivery_id)


@shared_task(name="integrations.sweep_webhook_deliveries")
def sweep_webhook_deliveries_task():
    return webhook_delivery_service().sweep_due_deliveries(deliver_webhook_task.delay)
