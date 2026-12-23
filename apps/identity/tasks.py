from celery import shared_task

from apps.identity.bootstrap import delivery_service, session_service


@shared_task(name="identity.deliver", ignore_result=True)
def deliver(generation):
    delivery_service().deliver(generation)


@shared_task(name="identity.sweep", ignore_result=True)
def sweep():
    delivery_service().sweep()


@shared_task(name="identity.purge_platform_sessions", ignore_result=True)
def purge_platform_sessions():
    return session_service().purge_expired()


@shared_task(name="identity.deliver_recovery", ignore_result=True)
def deliver_recovery(generation):
    from apps.identity.bootstrap import recovery_delivery_service

    recovery_delivery_service().deliver(generation)


@shared_task(name="identity.sweep_recovery", ignore_result=True)
def sweep_recovery():
    from apps.identity.bootstrap import recovery_delivery_service

    recovery_delivery_service().sweep()
