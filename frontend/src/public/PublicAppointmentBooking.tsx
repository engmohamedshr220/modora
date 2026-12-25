import { useEffect, useRef, useState, type FormEvent } from "react";
import { currentSession } from "../session/api";
import type { Locale } from "../i18n/messages";
import type { ProfileOffering } from "../workspaces/catalogApi";
import {
  createPublicAppointment,
  guestManagementCode,
  localized,
  publicAvailability,
  publicBookingKey,
  publicBookingPolicy,
  publicOfferingTriples,
  type PublicAppointment,
} from "./publicBookingApi";
import { PublicAppointmentReschedule } from "./PublicAppointmentReschedule";

type Copy = {
  heading: string;
  service: string;
  date: string;
  zone: string;
  check: string;
  loading: string;
  empty: string;
  account: string;
  guest: string;
  name: string;
  email: string;
  submit: string;
  saving: string;
  requested: string;
  confirmed: string;
  deadline: string;
  reference: string;
  proof: string;
  copy: string;
  copied: string;
  retry: string;
  conflict: string;
  unavailable: string;
  limited: string;
  identityUnavailable: string;
  signIn: string;
  noGuests: string;
  noOfferings: string;
  nameRequired: string;
};
const messages: Record<Locale, Copy> = {
  en: {
    heading: "Book an appointment",
    service: "Service, provider and location",
    date: "Local date",
    zone: "Location time zone",
    check: "Check available times",
    loading: "Loading booking options…",
    empty: "No available appointments for this date.",
    account: "Use my verified account",
    guest: "Continue as guest",
    name: "Full name",
    email: "Email for appointment details (optional)",
    submit: "Request booking",
    saving: "Submitting booking…",
    requested: "Pending approval. Your time is held until",
    confirmed: "Appointment confirmed.",
    deadline: "Approval deadline",
    reference: "Booking reference",
    proof: "Save this private management code for future changes.",
    copy: "Copy code",
    copied: "Code copied.",
    retry: "Retry the same booking",
    conflict: "This time was just booked. Available times were refreshed.",
    unavailable: "Booking is unavailable right now. Please try again.",
    limited: "Please wait before trying again.",
    identityUnavailable:
      "We could not use this account identity for the booking. Check with the clinic.",
    signIn: "Sign in to use your verified account",
    noGuests: "Guest bookings are not enabled by this clinic.",
    noOfferings: "No public appointment times are listed.",
    nameRequired: "Enter the name for this appointment.",
  },
  ar: {
    heading: "احجز موعدًا",
    service: "الخدمة ومقدمها والموقع",
    date: "التاريخ المحلي",
    zone: "المنطقة الزمنية للموقع",
    check: "التحقق من الأوقات المتاحة",
    loading: "جارٍ تحميل خيارات الحجز…",
    empty: "لا توجد مواعيد متاحة في هذا التاريخ.",
    account: "استخدام حسابي الموثق",
    guest: "المتابعة كضيف",
    name: "الاسم الكامل",
    email: "البريد الإلكتروني لتفاصيل الموعد (اختياري)",
    submit: "طلب الحجز",
    saving: "جارٍ إرسال طلب الحجز…",
    requested: "بانتظار الموافقة. سيبقى الوقت محجوزًا حتى",
    confirmed: "تم تأكيد الموعد.",
    deadline: "الموعد النهائي للموافقة",
    reference: "رقم الحجز",
    proof: "احتفظ برمز الإدارة الخاص هذا لإجراء تغييرات مستقبلًا.",
    copy: "نسخ الرمز",
    copied: "تم نسخ الرمز.",
    retry: "إعادة محاولة الحجز نفسه",
    conflict: "تم حجز هذا الوقت للتو. تم تحديث الأوقات المتاحة.",
    unavailable: "الحجز غير متاح الآن. حاول مرة أخرى.",
    limited: "يرجى الانتظار قبل المحاولة مجددًا.",
    identityUnavailable:
      "تعذر استخدام هوية هذا الحساب للحجز. تواصل مع العيادة.",
    signIn: "سجّل الدخول باستخدام حسابك الموثق",
    noGuests: "لا تقبل العيادة الحجوزات كضيف.",
    noOfferings: "لا توجد مواعيد عامة مدرجة.",
    nameRequired: "أدخل اسم صاحب الموعد.",
  },
};
function localToday(zone: string) {
  return new Intl.DateTimeFormat("en-CA", {
    timeZone: zone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).format(new Date());
}
function isSafeProfileReturn(path: string) {
  return /^\/p\/[a-z0-9][a-z0-9-]{0,62}\/?$/i.test(path);
}
export function PublicAppointmentBooking({
  locale,
  slug,
  profile,
}: {
  locale: Locale;
  slug: string;
  profile: ProfileOffering;
}) {
  const copy = messages[locale];
  const offerings = publicOfferingTriples(profile);
  const [policy, setPolicy] = useState<
    | {
        allow_guest_booking: boolean;
        approval_required: boolean;
      }
    | null
    | false
  >(null);
  const [sessionEmail, setSessionEmail] = useState<string | null>(null);
  const [offeringKey, setOfferingKey] = useState("");
  const [date, setDate] = useState("");
  const [slots, setSlots] = useState<Awaited<
    ReturnType<typeof publicAvailability>
  > | null>(null);
  const [selectedStart, setSelectedStart] = useState("");
  const [identity, setIdentity] = useState<"guest" | "account">("guest");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [receipt, setReceipt] = useState<PublicAppointment | null>(null);
  const [proof, setProof] = useState("");
  const [copied, setCopied] = useState(false);
  const [failure, setFailure] = useState<
    "conflict" | "unavailable" | "limited" | "identityUnavailable" | null
  >(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const intent = useRef<{
    key: string;
    code?: string;
    fingerprint: string;
  } | null>(null);
  const pending = useRef<AbortController | null>(null);
  const selected =
    offerings.find(
      (item) =>
        [item.service_id, item.provider_id, item.location_id].join("/") ===
        offeringKey,
    ) ?? null;

  useEffect(() => {
    const controller = new AbortController();
    void publicBookingPolicy(locale, slug, controller.signal)
      .then((result) => {
        if (!controller.signal.aborted) setPolicy(result);
      })
      .catch(() => {
        if (!controller.signal.aborted) setPolicy(false);
      });
    void currentSession(locale, controller.signal)
      .then((session) => {
        if (!controller.signal.aborted)
          setSessionEmail(session?.account.email ?? null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setSessionEmail(null);
      });
    return () => {
      controller.abort();
      pending.current?.abort();
    };
  }, [locale, slug]);

  async function checkAvailability(force = false, preserveFailure = false) {
    if (!selected || !date || loading || (busy && !force)) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setSlots(null);
    setSelectedStart("");
    setReceipt(null);
    setProof("");
    if (!preserveFailure) setFailure(null);
    try {
      const result = await publicAvailability(
        locale,
        slug,
        selected,
        date,
        controller.signal,
      );
      if (!controller.signal.aborted) setSlots(result);
    } catch {
      if (!controller.signal.aborted) setFailure("unavailable");
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setLoading(false);
      }
    }
  }
  function intentFingerprint() {
    return JSON.stringify([
      selected?.service_id,
      selected?.provider_id,
      selected?.location_id,
      selectedStart,
      sessionEmail ? "account" : identity,
      fullName.trim(),
      email.trim(),
    ]);
  }
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!selected || !selectedStart || !fullName.trim() || busy) return;
    const bookingIdentity = sessionEmail ? "account" : identity;
    if (bookingIdentity === "guest" && !canGuest) return;
    if (bookingIdentity === "account" && !sessionEmail) return;
    const fingerprint = intentFingerprint();
    if (!intent.current || intent.current.fingerprint !== fingerprint)
      intent.current = {
        key: publicBookingKey(),
        fingerprint,
        ...(bookingIdentity === "guest" ? { code: guestManagementCode() } : {}),
      };
    const operation = intent.current;
    setBusy(true);
    setFailure(null);
    try {
      const result = await createPublicAppointment(
        locale,
        slug,
        {
          service_id: selected.service_id,
          provider_id: selected.provider_id,
          location_id: selected.location_id,
          starts_at: selectedStart,
          identity: bookingIdentity,
          full_name: fullName.trim(),
          ...(bookingIdentity === "guest"
            ? {
                ...(email.trim() ? { email: email.trim() } : {}),
                management_code: operation.code,
              }
            : {}),
        },
        operation.key,
      );
      setReceipt(result);
      setProof(bookingIdentity === "guest" ? (operation.code ?? "") : "");
      setSlots(null);
    } catch (error) {
      const code = error instanceof Error ? error.message : "";
      if (code === "booking_conflict") {
        setFailure("conflict");
        await checkAvailability(true, true);
      } else if (
        code === "booking_identity_unavailable" ||
        code === "authentication_required"
      )
        setFailure("identityUnavailable");
      else if (code === "rate_limited") setFailure("limited");
      else setFailure("unavailable");
    } finally {
      setBusy(false);
    }
  }
  const canGuest =
    policy !== null && policy !== false && policy.allow_guest_booking;
  const accountReturn = isSafeProfileReturn(window.location.pathname)
    ? window.location.pathname
    : `/p/${slug}`;
  const signInHref = `/sign-in?next=${encodeURIComponent(accountReturn)}`;
  return (
    <section
      className="public-booking"
      aria-labelledby="public-booking-heading"
    >
      <h2 id="public-booking-heading">{copy.heading}</h2>
      {policy === null ? (
        <p role="status">{copy.loading}</p>
      ) : policy === false ? (
        <p role="alert">{copy.unavailable}</p>
      ) : offerings.length === 0 ? (
        <p role="status">{copy.noOfferings}</p>
      ) : (
        <>
          <label>
            {copy.service}
            <select
              data-testid="public-booking-offering"
              value={offeringKey}
              disabled={busy}
              onChange={(event) => {
                const next = offerings.find(
                  (item) =>
                    [item.service_id, item.provider_id, item.location_id].join(
                      "/",
                    ) === event.target.value,
                );
                setOfferingKey(event.target.value);
                setDate(next ? localToday(next.time_zone) : "");
                setSlots(null);
                setSelectedStart("");
                setReceipt(null);
                setProof("");
                setFailure(null);
                intent.current = null;
              }}
              required
            >
              <option value="">
                {locale === "en" ? "Choose an appointment" : "اختر موعدًا"}
              </option>
              {offerings.map((item) => (
                <option
                  key={[
                    item.service_id,
                    item.provider_id,
                    item.location_id,
                  ].join("/")}
                  value={[
                    item.service_id,
                    item.provider_id,
                    item.location_id,
                  ].join("/")}
                >
                  {[item.service_name, item.provider_name, item.location_name]
                    .map((name) => localized(name, locale))
                    .join(" · ")}
                </option>
              ))}
            </select>
          </label>
          {selected && (
            <>
              <p className="public-booking-zone">
                {copy.zone} <bdi dir="ltr">{selected.time_zone}</bdi>
              </p>
              <label>
                {copy.date}
                <input
                  data-testid="public-booking-date"
                  type="date"
                  dir="ltr"
                  value={date}
                  disabled={busy}
                  onChange={(event) => {
                    setDate(event.target.value);
                    setSlots(null);
                    setSelectedStart("");
                    setFailure(null);
                    intent.current = null;
                  }}
                />
              </label>
              <button
                data-testid="public-booking-check"
                type="button"
                disabled={loading || busy || !date}
                onClick={() => void checkAvailability()}
              >
                {loading ? copy.loading : copy.check}
              </button>
              {loading && <p role="status">{copy.loading}</p>}
              {slots && (
                <>
                  <p>
                    {copy.zone} <bdi dir="ltr">{slots.time_zone}</bdi>
                  </p>
                  {slots.slots.length ? (
                    <ul
                      className="public-booking-slots"
                      aria-label={copy.check}
                    >
                      {slots.slots.map((slot, index) => (
                        <li key={slot.starts_at}>
                          <button
                            data-testid={`public-booking-slot-${index}`}
                            type="button"
                            disabled={busy}
                            aria-pressed={selectedStart === slot.starts_at}
                            onClick={() => {
                              if (busy) return;
                              if (selectedStart === slot.starts_at) return;
                              setSelectedStart(slot.starts_at);
                              setReceipt(null);
                              setProof("");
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
                  )}
                </>
              )}
            </>
          )}
          {failure && <p role="alert">{copy[failure]}</p>}
          {selectedStart && !receipt && (
            <form onSubmit={(event) => void submit(event)}>
              {!sessionEmail && canGuest && (
                <fieldset>
                  <legend>
                    {locale === "en" ? "Booking identity" : "هوية الحجز"}
                  </legend>
                  <label>
                    <input
                      data-testid="public-booking-guest"
                      type="radio"
                      name="public-booking-identity"
                      checked={identity === "guest"}
                      disabled={busy}
                      onChange={() => {
                        setIdentity("guest");
                        intent.current = null;
                      }}
                    />
                    {copy.guest}
                  </label>
                  <label>
                    <input
                      data-testid="public-booking-account"
                      type="radio"
                      name="public-booking-identity"
                      checked={identity === "account"}
                      disabled={busy}
                      onChange={() => {
                        setIdentity("account");
                        intent.current = null;
                      }}
                    />
                    {copy.account}
                  </label>
                </fieldset>
              )}
              {sessionEmail ? (
                <>
                  <p>
                    {copy.account} <bdi dir="ltr">{sessionEmail}</bdi>
                  </p>
                  <label>
                    {copy.name}
                    <input
                      data-testid="public-booking-name"
                      required
                      maxLength={160}
                      disabled={busy}
                      value={fullName}
                      onChange={(event) => {
                        setFullName(event.target.value);
                        intent.current = null;
                      }}
                    />
                  </label>
                </>
              ) : identity === "guest" ? (
                canGuest ? (
                  <>
                    <label>
                      {copy.name}
                      <input
                        data-testid="public-booking-name"
                        required
                        maxLength={160}
                        disabled={busy}
                        autoComplete="name"
                        value={fullName}
                        onChange={(event) => {
                          setFullName(event.target.value);
                          intent.current = null;
                        }}
                      />
                    </label>
                    <label>
                      {copy.email}
                      <input
                        data-testid="public-booking-email"
                        type="email"
                        maxLength={254}
                        disabled={busy}
                        autoComplete="email"
                        dir="ltr"
                        value={email}
                        onChange={(event) => {
                          setEmail(event.target.value);
                          intent.current = null;
                        }}
                      />
                    </label>
                  </>
                ) : (
                  <>
                    <p>{copy.noGuests}</p>
                    <a data-testid="public-booking-sign-in" href={signInHref}>
                      {copy.signIn}
                    </a>
                  </>
                )
              ) : (
                <a data-testid="public-booking-sign-in" href={signInHref}>
                  {copy.signIn}
                </a>
              )}
              {(sessionEmail || (identity === "guest" && canGuest)) && (
                <button
                  data-testid="public-booking-submit"
                  type="submit"
                  disabled={
                    busy ||
                    !fullName.trim() ||
                    (!sessionEmail && identity === "guest" && !canGuest)
                  }
                >
                  {busy ? copy.saving : copy.submit}
                </button>
              )}
              {busy && <p role="status">{copy.saving}</p>}
            </form>
          )}
          {receipt && (
            <div
              data-testid="public-booking-receipt"
              className="public-booking-receipt"
              role="status"
            >
              <strong>
                {receipt.status === "requested"
                  ? copy.requested
                  : copy.confirmed}
              </strong>
              {receipt.approval_expires_at && (
                <p>
                  {copy.deadline}{" "}
                  <time dateTime={receipt.approval_expires_at}>
                    <bdi dir="ltr">
                      {new Intl.DateTimeFormat(locale, {
                        dateStyle: "medium",
                        timeStyle: "short",
                        timeZone: receipt.time_zone,
                      }).format(new Date(receipt.approval_expires_at))}
                    </bdi>
                  </time>
                </p>
              )}
              <p>
                {copy.reference} <bdi dir="ltr">{receipt.id}</bdi>
              </p>
              {proof && (
                <>
                  <p>{copy.proof}</p>
                  <code data-testid="public-booking-code" dir="ltr">
                    {proof}
                  </code>
                  <button
                    type="button"
                    onClick={() => {
                      void navigator.clipboard
                        .writeText(proof)
                        .then(() => setCopied(true))
                        .catch(() => setCopied(false));
                    }}
                  >
                    {copy.copy}
                  </button>
                  {copied && <p role="status">{copy.copied}</p>}
                </>
              )}
            </div>
          )}
        </>
      )}
      <PublicAppointmentReschedule
        locale={locale}
        slug={slug}
        offerings={offerings}
        sessionEmail={sessionEmail}
      />
    </section>
  );
}
