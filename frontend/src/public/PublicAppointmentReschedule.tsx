import { useRef, useState, type FormEvent } from "react";
import type { Locale } from "../i18n/messages";
import {
  cancelPublicAppointment,
  localized,
  publicAvailability,
  publicBookingKey,
  reschedulePublicAppointment,
  type PublicOffering,
} from "./publicBookingApi";

type Copy = {
  summary: string;
  reference: string;
  code: string;
  offering: string;
  date: string;
  check: string;
  loading: string;
  empty: string;
  submit: string;
  cancel: string;
  saving: string;
  success: string;
  cancelled: string;
  conflict: string;
  unavailable: string;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    summary: "Reschedule an existing booking",
    reference: "Booking reference",
    code: "Private management code",
    offering: "Service, provider and location",
    date: "New local date",
    check: "Check new times",
    loading: "Checking times…",
    empty: "No available times for this date.",
    submit: "Move booking",
    cancel: "Cancel booking",
    saving: "Moving booking…",
    success: "Booking rescheduled.",
    cancelled: "Booking cancelled.",
    conflict: "That time was just taken. Your original booking was kept.",
    unavailable: "Could not reschedule this booking. Please try again.",
  },
  ar: {
    summary: "إعادة جدولة حجز قائم",
    reference: "رقم الحجز",
    code: "رمز الإدارة الخاص",
    offering: "الخدمة ومقدمها والموقع",
    date: "التاريخ المحلي الجديد",
    check: "التحقق من الأوقات الجديدة",
    loading: "جارٍ التحقق من الأوقات…",
    empty: "لا توجد أوقات متاحة في هذا التاريخ.",
    submit: "نقل الحجز",
    cancel: "إلغاء الحجز",
    saving: "جارٍ نقل الحجز…",
    success: "تمت إعادة جدولة الحجز.",
    cancelled: "تم إلغاء الحجز.",
    conflict: "تم حجز هذا الوقت للتو. تم الاحتفاظ بحجزك الأصلي.",
    unavailable: "تعذرت إعادة جدولة هذا الحجز. حاول مرة أخرى.",
  },
};

export function PublicAppointmentReschedule({
  locale,
  slug,
  offerings,
  sessionEmail,
}: {
  locale: Locale;
  slug: string;
  offerings: PublicOffering[];
  sessionEmail: string | null;
}) {
  const copy = copyByLocale[locale];
  const [reference, setReference] = useState("");
  const [code, setCode] = useState("");
  const [offeringKey, setOfferingKey] = useState("");
  const [date, setDate] = useState("");
  const [slots, setSlots] = useState<Awaited<
    ReturnType<typeof publicAvailability>
  > | null>(null);
  const [selectedStart, setSelectedStart] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<"rescheduled" | "cancelled" | null>(null);
  const [error, setError] = useState<"conflict" | "unavailable" | null>(null);
  const intent = useRef<{ fingerprint: string; key: string } | null>(null);
  const cancelIntent = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  const selected =
    offerings.find(
      (item) =>
        [item.service_id, item.provider_id, item.location_id].join("/") ===
        offeringKey,
    ) ?? null;

  async function checkTimes() {
    if (!selected || !date || loading || busy) return;
    setLoading(true);
    setError(null);
    setDone(null);
    setSlots(null);
    setSelectedStart("");
    try {
      const controller = new AbortController();
      setSlots(
        await publicAvailability(
          locale,
          slug,
          selected,
          date,
          controller.signal,
        ),
      );
    } catch {
      setError("unavailable");
    } finally {
      setLoading(false);
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!reference.trim() || !selectedStart || busy) return;
    if (!sessionEmail && !code.trim()) return;
    const identity = sessionEmail ? "account" : "guest";
    const fingerprint = JSON.stringify([
      reference.trim(),
      selectedStart,
      identity,
    ]);
    if (!intent.current || intent.current.fingerprint !== fingerprint) {
      intent.current = { fingerprint, key: publicBookingKey() };
    }
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await reschedulePublicAppointment(
        locale,
        slug,
        reference.trim(),
        {
          starts_at: selectedStart,
          identity,
          ...(identity === "guest" ? { management_code: code.trim() } : {}),
        },
        intent.current.key,
      );
      intent.current = null;
      setDone("rescheduled");
      setSlots(null);
    } catch (caught: unknown) {
      const errCode = caught instanceof Error ? caught.message : "";
      if (errCode === "booking_conflict") {
        setError("conflict");
        intent.current = null;
      } else {
        setError("unavailable");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleCancel() {
    if (!reference.trim() || busy) return;
    if (!sessionEmail && !code.trim()) return;
    const identity = sessionEmail ? "account" : "guest";
    const fingerprint = JSON.stringify([reference.trim(), identity, "cancel"]);
    if (
      !cancelIntent.current ||
      cancelIntent.current.fingerprint !== fingerprint
    ) {
      cancelIntent.current = { fingerprint, key: publicBookingKey() };
    }
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      await cancelPublicAppointment(
        locale,
        slug,
        reference.trim(),
        {
          identity,
          ...(identity === "guest" ? { management_code: code.trim() } : {}),
        },
        cancelIntent.current.key,
      );
      cancelIntent.current = null;
      setDone("cancelled");
      setSlots(null);
    } catch {
      setError("unavailable");
    } finally {
      setBusy(false);
    }
  }

  if (offerings.length === 0) return null;

  return (
    <details className="public-booking" data-testid="public-reschedule-details">
      <summary>{copy.summary}</summary>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          {copy.reference}
          <input
            data-testid="public-reschedule-reference"
            dir="ltr"
            required
            disabled={busy}
            value={reference}
            onChange={(event) => {
              setReference(event.target.value);
              intent.current = null;
            }}
          />
        </label>
        {!sessionEmail && (
          <label>
            {copy.code}
            <input
              data-testid="public-reschedule-code"
              dir="ltr"
              required
              autoComplete="off"
              disabled={busy}
              value={code}
              onChange={(event) => {
                setCode(event.target.value);
                intent.current = null;
              }}
            />
          </label>
        )}
        <label>
          {copy.offering}
          <select
            data-testid="public-reschedule-offering"
            value={offeringKey}
            disabled={busy}
            onChange={(event) => {
              setOfferingKey(event.target.value);
              setSlots(null);
              setSelectedStart("");
              intent.current = null;
            }}
          >
            <option value="">—</option>
            {offerings.map((item) => {
              const value = [
                item.service_id,
                item.provider_id,
                item.location_id,
              ].join("/");
              return (
                <option key={value} value={value}>
                  {[item.service_name, item.provider_name, item.location_name]
                    .map((name) => localized(name, locale))
                    .join(" · ")}
                </option>
              );
            })}
          </select>
        </label>
        <label>
          {copy.date}
          <input
            data-testid="public-reschedule-date"
            type="date"
            dir="ltr"
            disabled={busy}
            value={date}
            onChange={(event) => {
              setDate(event.target.value);
              setSlots(null);
              setSelectedStart("");
              intent.current = null;
            }}
          />
        </label>
        <button
          type="button"
          data-testid="public-reschedule-check"
          disabled={!selected || !date || loading || busy}
          onClick={() => void checkTimes()}
        >
          {loading ? copy.loading : copy.check}
        </button>
        {slots &&
          (slots.slots.length ? (
            <ul className="public-booking-slots">
              {slots.slots.map((slot, index) => (
                <li key={slot.starts_at}>
                  <button
                    type="button"
                    data-testid={`public-reschedule-slot-${index}`}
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
        {error && <p role="alert">{copy[error]}</p>}
        {done && (
          <p role="status" data-testid="public-reschedule-success">
            {done === "cancelled" ? copy.cancelled : copy.success}
          </p>
        )}
        <button
          type="submit"
          data-testid="public-reschedule-submit"
          disabled={
            busy ||
            !reference.trim() ||
            !selectedStart ||
            (!sessionEmail && !code.trim())
          }
        >
          {busy ? copy.saving : copy.submit}
        </button>
        <button
          type="button"
          data-testid="public-cancel-submit"
          disabled={
            busy || !reference.trim() || (!sessionEmail && !code.trim())
          }
          onClick={() => void handleCancel()}
        >
          {copy.cancel}
        </button>
      </form>
    </details>
  );
}
