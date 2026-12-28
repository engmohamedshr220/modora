import { useRef, useState } from "react";
import type { Locale } from "../i18n/messages";
import {
  appointmentAvailability,
  type AvailableSlot,
} from "./appointmentAvailabilityApi";
import {
  rescheduleAppointment,
  type AppointmentItem,
} from "./appointmentDecisionsApi";
import { CatalogError } from "./catalogApi";

type Copy = {
  toggle: string;
  cancel: string;
  date: string;
  check: string;
  loading: string;
  empty: string;
  submit: string;
  saving: string;
  attachedResources: string;
  conflict: string;
  resourceConflict: string;
  unavailable: string;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    toggle: "Reschedule",
    cancel: "Cancel reschedule",
    date: "New local date",
    check: "Check times",
    loading: "Checking times…",
    empty: "No available times for this date.",
    submit: "Save new time",
    saving: "Rescheduling…",
    attachedResources: "Attached resources move with this appointment",
    conflict: "That time is unavailable. Your original time was kept.",
    resourceConflict:
      "That time or attached resource is unavailable. Your original time was kept.",
    unavailable: "Could not reschedule right now. Please try again.",
  },
  ar: {
    toggle: "إعادة جدولة",
    cancel: "إلغاء إعادة الجدولة",
    date: "التاريخ المحلي الجديد",
    check: "التحقق من الأوقات",
    loading: "جارٍ التحقق من الأوقات…",
    empty: "لا توجد أوقات متاحة في هذا التاريخ.",
    submit: "حفظ الوقت الجديد",
    saving: "جارٍ إعادة الجدولة…",
    attachedResources: "ستنتقل الموارد المرتبطة مع هذا الموعد",
    conflict: "هذا الوقت غير متاح. تم الاحتفاظ بالوقت الأصلي.",
    resourceConflict:
      "هذا الوقت أو المورد المرتبط غير متاح. تم الاحتفاظ بالوقت الأصلي.",
    unavailable: "تعذرت إعادة الجدولة الآن. حاول مرة أخرى.",
  },
};

export function WorkspaceAppointmentReschedule({
  locale,
  workspace,
  item,
  disabled,
  onRescheduled,
}: {
  locale: Locale;
  workspace: string;
  item: AppointmentItem;
  disabled: boolean;
  onRescheduled: () => void;
}) {
  const copy = copyByLocale[locale];
  const [open, setOpen] = useState(false);
  const [date, setDate] = useState(item.starts_at.slice(0, 10));
  const [slots, setSlots] = useState<AvailableSlot[] | null>(null);
  const [selectedStart, setSelectedStart] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<"conflict" | "unavailable" | null>(null);
  const intent = useRef<{ start: string; key: string } | null>(null);

  async function checkTimes() {
    if (!date || loading || busy) return;
    setLoading(true);
    setError(null);
    setSelectedStart("");
    setSlots(null);
    try {
      const controller = new AbortController();
      const result = await appointmentAvailability(
        locale,
        workspace,
        controller.signal,
        {
          service_id: item.service_id,
          provider_id: item.provider_id,
          location_id: item.location_id,
          service_name: { en: "", ar: "" },
          provider_name: { en: "", ar: "" },
          location_name: { en: "", ar: "" },
          time_zone: item.time_zone,
        },
        date,
        item.resource_ids ?? [],
      );
      setSlots(result.slots);
    } catch (caught: unknown) {
      if (
        caught instanceof CatalogError &&
        (caught.code === "authentication_required" ||
          caught.code === "permission_denied" ||
          caught.code === "not_found")
      ) {
        window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
        return;
      }
      setError("unavailable");
    } finally {
      setLoading(false);
    }
  }

  async function submit() {
    if (!selectedStart || busy) return;
    if (!intent.current || intent.current.start !== selectedStart) {
      intent.current = { start: selectedStart, key: crypto.randomUUID() };
    }
    setBusy(true);
    setError(null);
    try {
      await rescheduleAppointment(
        locale,
        workspace,
        item.id,
        selectedStart,
        intent.current.key,
      );
      intent.current = null;
      setOpen(false);
      onRescheduled();
    } catch (caught: unknown) {
      if (
        caught instanceof CatalogError &&
        (caught.code === "authentication_required" ||
          caught.code === "permission_denied" ||
          caught.code === "not_found")
      ) {
        window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
        return;
      }
      if (
        caught instanceof CatalogError &&
        caught.code === "booking_conflict"
      ) {
        setError("conflict");
        intent.current = null;
      } else {
        setError("unavailable");
      }
    } finally {
      setBusy(false);
    }
  }

  if (!open) {
    return (
      <button
        type="button"
        data-testid={`appointment-reschedule-open-${item.id}`}
        disabled={disabled}
        onClick={() => setOpen(true)}
      >
        {copy.toggle}
      </button>
    );
  }

  return (
    <div
      className="schedule-panel"
      data-testid={`appointment-reschedule-panel-${item.id}`}
    >
      {item.resource_ids && item.resource_ids.length > 0 && (
        <p className="location-badge">
          {copy.attachedResources} ({item.resource_ids.length})
        </p>
      )}
      <label>
        {copy.date}
        <input
          type="date"
          dir="ltr"
          data-testid={`appointment-reschedule-date-${item.id}`}
          value={date}
          disabled={busy}
          onChange={(event) => {
            setDate(event.target.value);
            setSlots(null);
            setSelectedStart("");
            intent.current = null;
          }}
        />
      </label>
      <div className="schedule-selectors">
        <button
          type="button"
          data-testid={`appointment-reschedule-check-${item.id}`}
          disabled={loading || busy || !date}
          onClick={() => void checkTimes()}
        >
          {loading ? copy.loading : copy.check}
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={() => {
            setOpen(false);
            setError(null);
          }}
        >
          {copy.cancel}
        </button>
      </div>
      {slots &&
        (slots.length ? (
          <ul className="public-booking-slots">
            {slots.map((slot, index) => (
              <li key={slot.starts_at}>
                <button
                  type="button"
                  data-testid={`appointment-reschedule-slot-${item.id}-${index}`}
                  aria-pressed={selectedStart === slot.starts_at}
                  disabled={busy}
                  onClick={() => {
                    setSelectedStart(slot.starts_at);
                    setError(null);
                    intent.current = null;
                  }}
                >
                  <time dateTime={slot.starts_at} dir="ltr">
                    {slot.local_starts_at} – {slot.local_ends_at}
                  </time>
                </button>
              </li>
            ))}
          </ul>
        ) : (
          <p role="status">{copy.empty}</p>
        ))}
      {error && (
        <p role="alert">
          {error === "conflict" &&
          item.resource_ids &&
          item.resource_ids.length > 0
            ? copy.resourceConflict
            : copy[error]}
        </p>
      )}
      {selectedStart && (
        <button
          type="button"
          data-testid={`appointment-reschedule-submit-${item.id}`}
          disabled={busy}
          onClick={() => void submit()}
        >
          {busy ? copy.saving : copy.submit}
        </button>
      )}
    </div>
  );
}
