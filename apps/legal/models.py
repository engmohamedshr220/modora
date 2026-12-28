import uuid

from django.db import models
from django.db.models import F, Q


class CaseSequence(models.Model):
    workspace = models.OneToOneField(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        primary_key=True,
        related_name="case_sequence",
    )
    next_number = models.PositiveBigIntegerField(default=1)
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(next_number__gte=1),
                name="case_seq_positive_next",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseSequence({self.workspace_id}:{self.next_number})"


class Case(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="legal_cases",
    )
    case_number = models.CharField(max_length=32)
    title = models.CharField(max_length=200)
    case_type = models.CharField(max_length=48)
    status = models.CharField(max_length=16, default="open")
    summary = models.TextField(blank=True, default="")
    branch_id = models.UUIDField(null=True, blank=True)
    department_id = models.UUIDField(null=True, blank=True)
    lead_account_id = models.UUIDField(null=True, blank=True, db_index=True)
    opened_at = models.DateTimeField()
    closed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workspace", "case_number"],
                name="case_unique_number",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["open", "in_progress", "on_hold", "closed", "archived"]),
                name="case_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="case_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                name="case_dept_requires_branch",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="case_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=Q(status="closed", closed_at__isnull=False) | ~Q(status="closed"),
                name="case_closed_at_shape",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "-created_at", "-id"],
                name="case_ws_order_idx",
            ),
            models.Index(
                fields=["workspace", "status", "-created_at", "-id"],
                name="case_ws_status_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.case_number}"


class CaseParty(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="legal_case_parties",
    )
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="parties",
    )
    party_role = models.CharField(max_length=24)
    display_name = models.CharField(max_length=160)
    customer_id = models.UUIDField(null=True, blank=True, db_index=True)
    contact_email = models.CharField(max_length=254, blank=True, default="")
    contact_phone = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(party_role__in=["client", "opposing", "witness", "counsel", "other"]),
                name="case_party_valid_role",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="case_party_valid_timestamps",
            ),
        ]
        indexes = [
            models.Index(
                fields=["case", "created_at", "id"],
                name="case_party_case_order_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseParty({self.pk}:{self.party_role})"


class CaseDocument(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="legal_case_documents",
    )
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="documents",
    )
    title = models.CharField(max_length=160)
    filename = models.CharField(max_length=180)
    content_type = models.CharField(max_length=128)
    size_bytes = models.PositiveBigIntegerField()
    sha256_digest = models.CharField(max_length=64)
    visibility = models.CharField(max_length=16, default="restricted")
    uploaded_by_account_id = models.UUIDField(null=True, blank=True)
    storage_key = models.CharField(max_length=160, unique=True)
    status = models.CharField(max_length=16, default="active")
    version = models.PositiveIntegerField(default=1)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(visibility__in=["restricted", "case_team"]),
                name="case_doc_valid_visibility",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["active", "archived"]),
                name="case_doc_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(size_bytes__gte=1),
                name="case_doc_positive_size",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="case_doc_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="case_doc_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="archived", archived_at__isnull=False)
                    | Q(status="active", archived_at__isnull=True)
                ),
                name="case_doc_archived_shape",
            ),
        ]
        indexes = [
            models.Index(
                fields=["case", "-created_at", "-id"],
                name="case_doc_case_order_idx",
            ),
            models.Index(
                fields=["workspace", "case", "visibility", "status"],
                name="case_doc_ws_case_vis_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseDocument({self.pk}:{self.visibility})"


class CaseDocumentAccess(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="legal_document_grants",
    )
    document = models.ForeignKey(
        CaseDocument,
        on_delete=models.PROTECT,
        related_name="access_grants",
    )
    account_id = models.UUIDField(db_index=True)
    permission = models.CharField(max_length=16)
    granted_by_account_id = models.UUIDField()
    created_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(permission__in=["read", "manage"]),
                name="case_doc_access_valid_perm",
            ),
            models.UniqueConstraint(
                fields=["document", "account_id"],
                condition=Q(revoked_at__isnull=True),
                name="case_doc_access_unique_active",
            ),
            models.CheckConstraint(
                condition=Q(revoked_at__isnull=True) | Q(revoked_at__gte=F("created_at")),
                name="case_doc_access_valid_revoked",
            ),
        ]
        indexes = [
            models.Index(
                fields=["document", "account_id", "revoked_at"],
                name="case_doc_access_lookup_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseDocumentAccess({self.document_id}:{self.account_id}:{self.permission})"


class CaseTask(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    workspace = models.ForeignKey(
        "workspaces.Workspace",
        on_delete=models.PROTECT,
        related_name="legal_case_tasks",
    )
    case = models.ForeignKey(
        Case,
        on_delete=models.PROTECT,
        related_name="tasks",
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default="")
    priority = models.CharField(max_length=16, default="normal")
    status = models.CharField(max_length=16, default="todo")
    due_at = models.DateTimeField(null=True, blank=True)
    assignee_account_id = models.UUIDField(null=True, blank=True, db_index=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField()
    updated_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(priority__in=["low", "normal", "high", "urgent"]),
                name="case_task_valid_priority",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["todo", "in_progress", "completed", "cancelled"]),
                name="case_task_valid_status",
            ),
            models.CheckConstraint(
                condition=Q(version__gte=1),
                name="case_task_positive_version",
            ),
            models.CheckConstraint(
                condition=Q(updated_at__gte=F("created_at")),
                name="case_task_valid_timestamps",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="completed", completed_at__isnull=False)
                    | (~Q(status="completed") & Q(completed_at__isnull=True))
                ),
                name="case_task_completed_shape",
            ),
        ]
        indexes = [
            models.Index(
                fields=["workspace", "status", "due_at", "created_at", "id"],
                name="case_task_ws_due_idx",
            ),
            models.Index(
                fields=["case", "due_at", "created_at", "id"],
                name="case_task_case_due_idx",
            ),
            models.Index(
                fields=["workspace", "assignee_account_id", "status", "due_at"],
                name="case_task_ws_assignee_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"CaseTask({self.pk}:{self.status})"
