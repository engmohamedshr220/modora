"""Pure domain rules for public offerings and opt-in waitlist (P5.04).

Zero Django, DRF, Celery, or infrastructure imports.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

AvailabilityStatus = Literal["available", "coming_soon"]
SupportedLocale = Literal["en", "ar"]

MAX_EMAIL_LENGTH = 254
SUPPORTED_LOCALES: frozenset[str] = frozenset({"en", "ar"})
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@dataclass(frozen=True, slots=True)
class Offering:
    slug: str
    status: AvailabilityStatus
    name_en: str
    name_ar: str
    description_en: str
    description_ar: str
    phase: str

    @property
    def waitlist_enabled(self) -> bool:
        return self.status == "coming_soon"


@dataclass(frozen=True, slots=True)
class ValidatedWaitlistRequest:
    email: str
    locale: SupportedLocale
    offering_slug: str
    fingerprint: str


class WaitlistValidationError(ValueError):
    """Domain validation error with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# Availability-label truth source: P0-P12 platform modules are available.
OFFERINGS: tuple[Offering, ...] = (
    Offering(
        slug="solo_appointments",
        status="available",
        name_en="Solo Appointments",
        name_ar="مواعيد المستقلين",
        description_en="Scheduling, public booking page, approvals, rescheduling, and email confirmations.",
        description_ar="جدولة المواعيد وصفحة الحجز العامة والموافقات وإعادة الجدولة والتأكيدات عبر البريد.",
        phase="P5",
    ),
    Offering(
        slug="team_scheduling",
        status="available",
        name_en="Teams & Locations",
        name_ar="الفرق والفروع",
        description_en="Invite staff, scope roles by branch, and coordinate shared provider schedules.",
        description_ar="دعوة الموظفين وتحديد الصلاحيات حسب الفرع وتنسيق جداول مقدمي الخدمة.",
        phase="P6",
    ),
    Offering(
        slug="resources",
        status="available",
        name_en="Exclusive Resources",
        name_ar="الموارد الحصرية",
        description_en="Book rooms, courts, and equipment alongside required providers.",
        description_ar="حجز الغرف والملاعب والمعدات بالتزامن مع مقدمي الخدمة.",
        phase="P7",
    ),
    Offering(
        slug="capacity",
        status="available",
        name_en="Capacity & Sessions",
        name_ar="السعة والجلسات",
        description_en="Group sessions, departures, expiring holds, and atomic seat counts.",
        description_ar="الجلسات الجماعية والرحلات والحجوزات المؤقتة وإدارة المقاعد بدقة.",
        phase="P8",
    ),
    Offering(
        slug="crm",
        status="available",
        name_en="Sales & CRM",
        name_ar="المبيعات وإدارة العملاء",
        description_en="Capture leads, manage pipelines, and track tenant-scoped follow-ups.",
        description_ar="استقطاب العملاء المحتملين وإدارة المبيعات ومتابعة الأنشطة.",
        phase="P9",
    ),
    Offering(
        slug="payments",
        status="available",
        name_en="Payments & Billing",
        name_ar="المدفوعات والفوترة",
        description_en="Provider-neutral checkout, verified webhooks, refunds, and invoices.",
        description_ar="الدفع الإلكتروني والتحقق من الإشعارات والاسترداد وإصدار الفواتير.",
        phase="P10",
    ),
    Offering(
        slug="orders",
        status="available",
        name_en="Menus & Orders",
        name_ar="القوائم والطلبات",
        description_en="Publish menu items and accept orders with price snapshots.",
        description_ar="نشر قوائم المنتجات واستقبال الطلبات مع حفظ الأسعار.",
        phase="P11",
    ),
    Offering(
        slug="legal",
        status="available",
        name_en="Cases & Documents",
        name_ar="القضايا والمستندات",
        description_en="Manage cases, parties, restricted documents, and deadlines.",
        description_ar="إدارة القضايا والأطراف والمستندات الخاصة والمواعيد النهائية.",
        phase="P12",
    ),
)

OFFERINGS_BY_SLUG: dict[str, Offering] = {item.slug: item for item in OFFERINGS}


def normalize_email(raw_email: object) -> str:
    if not isinstance(raw_email, str):
        raise WaitlistValidationError("invalid_email", "Email must be a string.")
    email = raw_email.strip().lower()
    if not email or len(email) > MAX_EMAIL_LENGTH or not _EMAIL_RE.match(email):
        raise WaitlistValidationError("invalid_email", "Enter a valid email address.")
    return email


def normalize_locale(raw_locale: object) -> SupportedLocale:
    if not isinstance(raw_locale, str):
        return "en"
    locale = raw_locale.strip().lower()
    if locale in SUPPORTED_LOCALES:
        return locale  # type: ignore[return-value]
    return "en"


def build_waitlist_fingerprint(email: str, offering_slug: str) -> str:
    digest = hashlib.sha256(f"{email}:{offering_slug}".encode())
    return digest.hexdigest()


def validate_waitlist_submission(
    *,
    email: object,
    locale: object,
    offering_slug: object,
    consent: object,
    offerings_by_slug: Mapping[str, Offering] | None = None,
) -> ValidatedWaitlistRequest:
    """Validate and normalize an opt-in waitlist submission."""
    if consent is not True:
        raise WaitlistValidationError(
            "consent_required",
            "Explicit opt-in consent is required to join the waitlist.",
        )

    normalized_email = normalize_email(email)

    if not isinstance(offering_slug, str):
        raise WaitlistValidationError("invalid_offering", "Select a valid offering.")
    slug = offering_slug.strip().lower()
    catalog = OFFERINGS_BY_SLUG if offerings_by_slug is None else offerings_by_slug
    offering = catalog.get(slug)
    if offering is None:
        raise WaitlistValidationError("invalid_offering", "Selected offering does not exist.")
    if not offering.waitlist_enabled:
        raise WaitlistValidationError(
            "offering_already_available",
            "This offering is already available; register instead of joining the waitlist.",
        )

    return ValidatedWaitlistRequest(
        email=normalized_email,
        locale=normalize_locale(locale),
        offering_slug=offering.slug,
        fingerprint=build_waitlist_fingerprint(normalized_email, offering.slug),
    )
