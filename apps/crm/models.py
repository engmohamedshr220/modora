import uuid

from django.db import models

from apps.crm.domain.leads import SOURCES


class Lead(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="crm_leads"
    )
    branch = models.ForeignKey(
        "workspaces.Branch",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    department = models.ForeignKey(
        "workspaces.Department",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    full_name = models.CharField(max_length=160)
    email = models.CharField(max_length=254, null=True, blank=True)  # noqa: DJ001
    phone = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    source = models.CharField(max_length=16, default="manual")
    notes = models.CharField(max_length=2000, null=True, blank=True)  # noqa: DJ001
    assignee_membership = models.ForeignKey(
        "workspaces.Membership",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=["workspace", "-created_at", "-id"], name="crm_lead_ws_order_idx"),
            models.Index(
                fields=["workspace", "source", "-created_at", "-id"],
                name="crm_lead_source_order_idx",
            ),
            models.Index(
                fields=["workspace", "assignee_membership", "-created_at", "-id"],
                name="crm_lead_assignee_order_idx",
            ),
            models.Index(
                fields=["workspace", "branch", "department", "-created_at", "-id"],
                name="crm_lead_org_order_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="crm_lead_positive_version"
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="crm_lead_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=models.Q(source__in=SOURCES), name="crm_lead_valid_source"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(email__isnull=False, email__gt="")
                    | models.Q(phone__isnull=False, phone__gt="")
                ),
                name="crm_lead_has_contact",
            ),
            models.CheckConstraint(
                condition=models.Q(department__isnull=True) | models.Q(branch__isnull=False),
                name="crm_lead_department_requires_branch",
            ),
        ]

    def __str__(self):
        return f"lead:{self.pk} ({self.workspace_id})"


class Pipeline(models.Model):
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        primary_key=True,
        related_name="crm_pipeline",
    )
    version = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="crm_pipeline_timestamps",
            ),
        ]

    def __str__(self):
        return f"pipeline:{self.pk}"


class PipelineStage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pipeline = models.ForeignKey(Pipeline, on_delete=models.PROTECT, related_name="stages")
    code = models.CharField(max_length=48)
    label_en = models.CharField(max_length=80)
    label_ar = models.CharField(max_length=80)
    kind = models.CharField(max_length=8)
    state = models.CharField(max_length=8)
    position = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["pipeline", "code"], name="crm_pipeline_stage_code_uniq"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(kind="open", state="active", position__isnull=False)
                    & ~models.Q(code__in=["won", "lost"])
                    | models.Q(kind="open", state="archived", position__isnull=True)
                    & ~models.Q(code__in=["won", "lost"])
                    | models.Q(kind="won", code="won", state="active", position__isnull=True)
                    | models.Q(kind="lost", code="lost", state="active", position__isnull=True)
                ),
                name="crm_pipeline_stage_valid",
            ),
        ]
        indexes = [
            models.Index(fields=["pipeline", "state", "position"], name="crm_stage_order_idx")
        ]

    def __str__(self):
        return f"stage:{self.pk}"


class Deal(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="crm_deals"
    )
    lead = models.OneToOneField(Lead, on_delete=models.PROTECT, related_name="deal")
    branch = models.ForeignKey(
        "workspaces.Branch", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    department = models.ForeignKey(
        "workspaces.Department", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    assignee_membership = models.ForeignKey(
        "workspaces.Membership", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    title = models.CharField(max_length=160)
    stage = models.ForeignKey(PipelineStage, on_delete=models.PROTECT, related_name="deals")
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="crm_deal_positive_version"
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="crm_deal_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=models.Q(department__isnull=True) | models.Q(branch__isnull=False),
                name="crm_deal_department_branch",
            ),
        ]
        indexes = [
            models.Index(fields=["workspace", "-created_at", "-id"], name="crm_deal_ws_order_idx"),
            models.Index(
                fields=["workspace", "stage", "-created_at", "-id"], name="crm_deal_stage_order_idx"
            ),
            models.Index(
                fields=["workspace", "branch", "department", "-created_at", "-id"],
                name="crm_deal_org_order_idx",
            ),
        ]

    def __str__(self):
        return f"deal:{self.pk}"


class FollowUp(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="crm_follow_ups"
    )
    deal = models.ForeignKey(Deal, on_delete=models.PROTECT, related_name="follow_ups")
    title = models.CharField(max_length=160)
    assignee_membership = models.ForeignKey(
        "workspaces.Membership", on_delete=models.PROTECT, related_name="+"
    )
    due_at = models.DateTimeField()
    status = models.CharField(max_length=16, default="open")
    version = models.PositiveIntegerField(default=1)
    created_by_type = models.CharField(max_length=16)
    created_by_id = models.UUIDField()
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(version__gte=1), name="crm_follow_up_positive_version"
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(status="open", resolved_at__isnull=True)
                    | models.Q(status__in=["completed", "cancelled"], resolved_at__isnull=False)
                ),
                name="crm_follow_up_valid_status",
            ),
            models.CheckConstraint(
                condition=models.Q(created_by_type__in=["member", "api_credential"]),
                name="crm_follow_up_valid_actor",
            ),
            models.CheckConstraint(
                condition=models.Q(updated_at__gte=models.F("created_at")),
                name="crm_follow_up_timestamps",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "status", "due_at", "id"], name="crm_fu_queue_due_idx"
            ),
            models.Index(
                fields=["workspace", "status", "-updated_at", "-id"],
                name="crm_fu_resolved_idx",
            ),
            models.Index(fields=["workspace", "deal", "due_at", "id"], name="crm_fu_deal_due_idx"),
            models.Index(
                fields=["workspace", "assignee_membership", "status", "due_at", "id"],
                name="crm_fu_assignee_due_idx",
            ),
            models.Index(
                fields=["workspace", "deal", "status", "due_at", "id"],
                name="crm_fu_deal_status_idx",
            ),
        ]

    def __str__(self):
        return f"follow-up:{self.pk}"


class DealActivity(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace", on_delete=models.PROTECT, related_name="crm_deal_activities"
    )
    deal = models.ForeignKey(Deal, on_delete=models.PROTECT, related_name="activities")
    kind = models.CharField(max_length=24)
    follow_up_id = models.UUIDField(null=True, blank=True)
    from_stage_code = models.CharField(max_length=48, null=True, blank=True)  # noqa: DJ001
    to_stage_code = models.CharField(max_length=48, null=True, blank=True)  # noqa: DJ001
    actor_type = models.CharField(max_length=16)
    actor_id = models.UUIDField()
    request_id = models.UUIDField()
    occurred_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        kind="created",
                        from_stage_code__isnull=True,
                        to_stage_code__isnull=False,
                        follow_up_id__isnull=True,
                    )
                    | (
                        models.Q(
                            kind="stage_changed",
                            from_stage_code__isnull=False,
                            to_stage_code__isnull=False,
                            follow_up_id__isnull=True,
                        )
                        & ~models.Q(from_stage_code=models.F("to_stage_code"))
                    )
                    | models.Q(
                        kind__in=[
                            "follow_up_created",
                            "follow_up_updated",
                            "follow_up_completed",
                            "follow_up_cancelled",
                        ],
                        follow_up_id__isnull=False,
                        from_stage_code__isnull=True,
                        to_stage_code__isnull=True,
                    )
                ),
                name="crm_deal_activity_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(actor_type__in=["member", "api_credential"]),
                name="crm_deal_activity_actor",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "deal", "-occurred_at", "-id"],
                name="crm_deal_activity_order_idx",
            )
        ]

    def __str__(self):
        return f"deal-activity:{self.pk}"
