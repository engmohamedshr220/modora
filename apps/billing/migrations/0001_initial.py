import uuid

import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("workspaces", "0015_follow_up_audit"),
    ]

    operations = [
        migrations.CreateModel(
            name="BillingSequence",
            fields=[
                (
                    "workspace",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        primary_key=True,
                        related_name="billing_sequence",
                        serialize=False,
                        to="workspaces.workspace",
                    ),
                ),
                ("next_number", models.PositiveBigIntegerField(default=1)),
                ("updated_at", models.DateTimeField()),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=Q(next_number__gte=1),
                        name="bill_seq_positive_next",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="BillingRecord",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("record_type", models.CharField(max_length=16)),
                ("invoice_number", models.CharField(blank=True, max_length=32, null=True)),
                ("status", models.CharField(default="draft", max_length=16)),
                ("currency", models.CharField(max_length=3)),
                ("title_en", models.CharField(blank=True, max_length=160, null=True)),
                ("title_ar", models.CharField(blank=True, max_length=160, null=True)),
                ("subtotal_minor", models.BigIntegerField()),
                ("tax_minor", models.BigIntegerField(default=0)),
                ("discount_minor", models.BigIntegerField(default=0)),
                ("total_minor", models.BigIntegerField()),
                ("paid_minor", models.BigIntegerField(default=0)),
                ("refunded_minor", models.BigIntegerField(default=0)),
                ("customer_id", models.UUIDField(blank=True, db_index=True, null=True)),
                ("branch_id", models.UUIDField(blank=True, null=True)),
                ("department_id", models.UUIDField(blank=True, null=True)),
                ("payable_ref_type", models.CharField(blank=True, max_length=32, null=True)),
                ("payable_ref_id", models.UUIDField(blank=True, null=True)),
                ("reference_record_id", models.UUIDField(blank=True, db_index=True, null=True)),
                ("due_at", models.DateTimeField(blank=True, null=True)),
                ("issued_at", models.DateTimeField(blank=True, null=True)),
                ("voided_at", models.DateTimeField(blank=True, null=True)),
                ("version", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField()),
                ("updated_at", models.DateTimeField()),
                (
                    "workspace",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="billing_records",
                        to="workspaces.workspace",
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(
                        fields=["workspace", "-created_at", "-id"],
                        name="bill_rec_ws_order_idx",
                    ),
                    models.Index(
                        fields=["workspace", "status", "-created_at"],
                        name="bill_rec_ws_status_idx",
                    ),
                    models.Index(
                        fields=["workspace", "record_type", "-created_at"],
                        name="bill_rec_ws_type_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        condition=Q(invoice_number__isnull=False),
                        fields=("workspace", "invoice_number"),
                        name="bill_rec_unique_number",
                    ),
                    models.CheckConstraint(
                        condition=Q(record_type__in=("invoice", "receipt", "due", "credit_note")),
                        name="bill_rec_valid_type",
                    ),
                    models.CheckConstraint(
                        condition=Q(
                            status__in=("draft", "issued", "partially_paid", "paid", "void")
                        ),
                        name="bill_rec_valid_status",
                    ),
                    models.CheckConstraint(
                        condition=Q(payable_ref_type__isnull=True)
                        | Q(payable_ref_type__in=("appointment", "capacity_booking", "manual")),
                        name="bill_rec_valid_payable_ref",
                    ),
                    models.CheckConstraint(
                        condition=Q(
                            discount_minor__gte=0,
                            paid_minor__gte=0,
                            refunded_minor__gte=0,
                            subtotal_minor__gte=0,
                            tax_minor__gte=0,
                            total_minor__gte=0,
                        ),
                        name="bill_rec_nonnegative_amounts",
                    ),
                    models.CheckConstraint(
                        condition=Q(
                            total_minor=F("subtotal_minor") + F("tax_minor") - F("discount_minor")
                        ),
                        name="bill_rec_total_equation",
                    ),
                    models.CheckConstraint(
                        condition=Q(paid_minor__lte=F("total_minor")),
                        name="bill_rec_paid_lte_total",
                    ),
                    models.CheckConstraint(
                        condition=Q(refunded_minor__lte=F("paid_minor")),
                        name="bill_rec_refunded_lte_paid",
                    ),
                    models.CheckConstraint(
                        condition=Q(version__gte=1),
                        name="bill_rec_positive_version",
                    ),
                    models.CheckConstraint(
                        condition=Q(department_id__isnull=True) | Q(branch_id__isnull=False),
                        name="bill_rec_dept_requires_branch",
                    ),
                    models.CheckConstraint(
                        condition=Q(updated_at__gte=F("created_at")),
                        name="bill_rec_valid_timestamps",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="BillingLineItem",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("description", models.CharField(max_length=200)),
                ("description_ar", models.CharField(blank=True, max_length=200, null=True)),
                ("quantity", models.PositiveIntegerField()),
                ("unit_amount_minor", models.BigIntegerField()),
                ("line_total_minor", models.BigIntegerField()),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                (
                    "billing_record",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="line_items",
                        to="billing.billingrecord",
                    ),
                ),
            ],
            options={
                "ordering": ["sort_order", "id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=Q(
                            line_total_minor__gte=0,
                            quantity__gte=1,
                            unit_amount_minor__gte=0,
                        ),
                        name="bill_line_valid_amounts",
                    ),
                ],
            },
        ),
    ]
