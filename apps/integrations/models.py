import uuid

from django.db import models


class Event(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey("workspaces.Workspace", on_delete=models.PROTECT)
    type = models.CharField(max_length=100)
    version = models.PositiveIntegerField()
    occurred_at = models.DateTimeField()
    request_id = models.UUIDField(null=True)
    actor_type = models.CharField(max_length=32)
    actor_id = models.UUIDField()
    data = models.JSONField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace"],
                condition=models.Q(type="workspace.created"),
                name="event_unique_workspace_created",
            ),
            models.CheckConstraint(
                condition=models.Q(version__gt=0), name="event_positive_version"
            ),
        ]

    def __str__(self):
        return str(self.pk)
