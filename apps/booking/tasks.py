from celery import shared_task


@shared_task(name="booking.deliver_notification", ignore_result=True)
def deliver_appointment_notification(notification_id: str) -> None:
    from apps.booking.bootstrap import notification_delivery_service

    notification_delivery_service().deliver(notification_id)


@shared_task(name="booking.sweep_notifications", ignore_result=True)
def sweep_appointment_notifications() -> None:
    from apps.booking.bootstrap import notification_delivery_service

    notification_delivery_service().sweep()


@shared_task(name="booking.sweep_expired_capacity_holds", ignore_result=True)
def sweep_expired_capacity_holds() -> int:
    from apps.booking.bootstrap import capacity_hold_expiry_service

    return capacity_hold_expiry_service().sweep()
