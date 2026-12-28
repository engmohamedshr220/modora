from celery import shared_task


@shared_task(name="payments.reconcile_unknown_payments", ignore_result=True)
def reconcile_unknown_payments(batch_size: int = 50) -> dict[str, int]:
    from apps.payments.bootstrap import payment_service

    return payment_service().reconcile_unknown_batch(batch_size=batch_size)


@shared_task(name="payments.reconcile_unknown_refunds", ignore_result=True)
def reconcile_unknown_refunds() -> int:
    from apps.payments.bootstrap import refund_service

    return refund_service().reconcile_refunds_batch()
