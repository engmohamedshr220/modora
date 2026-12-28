"""Celery background tasks for staff invitation email delivery."""

from celery import shared_task

from apps.workspaces.bootstrap import staff_invitation_delivery_service


@shared_task(name="workspaces.deliver_staff_invitation", ignore_result=True)
def deliver_staff_invitation(invitation_id: str) -> str:
    return staff_invitation_delivery_service().deliver(invitation_id)


@shared_task(name="workspaces.sweep_staff_invitations", ignore_result=True)
def sweep_staff_invitations() -> int:
    return staff_invitation_delivery_service().sweep()
