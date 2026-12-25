import { useEffect, useRef, useState } from "react";
import type { Locale } from "../i18n/messages";
import {
  cancelAppointment,
  decideAppointment,
  listAppointments,
  type AppointmentDecision,
  type AppointmentItem,
  type AppointmentPage,
} from "./appointmentDecisionsApi";
import { CatalogError } from "./catalogApi";
import { WorkspaceAppointmentReschedule } from "./WorkspaceAppointmentReschedule";

type Copy = {
  heading: string;
  loading: string;
  empty: string;
  reload: string;
  previous: string;
  next: string;
  timeZone: string;
  deadline: string;
  reference: string;
  confirm: string;
  decline: string;
  cancel: string;
  saving: string;
  confirmed: string;
  declined: string;
  cancelled: string;
  conflict: string;
  entitlement: string;
  limited: string;
  unavailable: string;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    heading: "Pending appointment requests",
    loading: "Loading pending requests…",
    empty: "No pending appointment requests.",
    reload: "Reload requests",
    previous: "Previous requests",
    next: "Next requests",
    timeZone: "Location time zone",
    deadline: "Approval deadline",
    reference: "Reference",
    confirm: "Confirm",
    decline: "Decline",
    cancel: "Cancel appointment",
    saving: "Updating request…",
    confirmed: "Appointment request confirmed.",
    declined: "Appointment request declined.",
    cancelled: "Appointment cancelled.",
    conflict: "This request is no longer eligible. The list was refreshed.",
    entitlement: "Appointment scheduling is disabled for this workspace.",
    limited: "Wait a moment before trying again.",
    unavailable: "Could not complete the request. Please try again.",
  },
  ar: {
    heading: "طلبات المواعيد المعلقة",
    loading: "جارٍ تحميل الطلبات المعلقة…",
    empty: "لا توجد طلبات مواعيد معلقة.",
    reload: "إعادة تحميل الطلبات",
    previous: "الطلبات السابقة",
    next: "الطلبات التالية",
    timeZone: "المنطقة الزمنية للموقع",
    deadline: "مهلة الموافقة",
    reference: "المرجع",
    confirm: "تأكيد",
    decline: "رفض",
    cancel: "إلغاء الموعد",
    saving: "جارٍ تحديث الطلب…",
    confirmed: "تم تأكيد طلب الموعد.",
    declined: "تم رفض طلب الموعد.",
    cancelled: "تم إلغاء الموعد.",
    conflict: "لم يعد هذا الطلب مؤهلاً للتغيير. تم تحديث القائمة.",
    entitlement: "جدولة المواعيد غير مفعّلة في مساحة العمل هذه.",
    limited: "انتظر قليلًا قبل المحاولة مجددًا.",
    unavailable: "تعذر إكمال الطلب. حاول مرة أخرى.",
  },
};

function formatLocal(iso: string, locale: Locale, timeZone: string) {
  return new Intl.DateTimeFormat(locale, {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone,
  }).format(new Date(iso));
}

function isAuthorityError(error: unknown): boolean {
  return (
    error instanceof CatalogError &&
    (error.code === "authentication_required" ||
      error.code === "permission_denied" ||
      error.code === "not_found")
  );
}

export function WorkspaceAppointmentRequests({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = copyByLocale[locale];
  const [page, setPage] = useState<AppointmentPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<
    "entitlement" | "limited" | "unavailable" | null
  >(null);
  const [notice, setNotice] = useState<
    | "confirmed"
    | "declined"
    | "cancelled"
    | "conflict"
    | "limited"
    | "unavailable"
    | null
  >(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const intentKeys = useRef<Record<string, string>>({});

  useEffect(() => {
    const controller = new AbortController();
    listAppointments(
      locale,
      workspace,
      { status: "requested", cursor, limit: 25 },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setLoadError(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        if (isAuthorityError(error)) {
          window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
          return;
        }
        setLoadError(
          error instanceof CatalogError && error.code === "entitlement_required"
            ? "entitlement"
            : error instanceof CatalogError && error.code === "rate_limited"
              ? "limited"
              : "unavailable",
        );
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, revision]);

  function reload() {
    setLoading(true);
    setLoadError(null);
    setRevision((value) => value + 1);
  }

  async function decide(item: AppointmentItem, decision: AppointmentDecision) {
    if (busyId) return;
    const intentKeyId = `${item.id}:${decision}`;
    intentKeys.current[intentKeyId] ??= crypto.randomUUID();
    setBusyId(item.id);
    setNotice(null);
    try {
      await decideAppointment(
        locale,
        workspace,
        item.id,
        decision,
        intentKeys.current[intentKeyId],
      );
      delete intentKeys.current[intentKeyId];
      setNotice(decision === "confirm" ? "confirmed" : "declined");
      reload();
    } catch (error: unknown) {
      if (isAuthorityError(error)) {
        window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
        return;
      }
      if (
        error instanceof CatalogError &&
        error.code === "invalid_state_transition"
      ) {
        delete intentKeys.current[intentKeyId];
        setNotice("conflict");
        reload();
      } else if (
        error instanceof CatalogError &&
        error.code === "rate_limited"
      ) {
        setNotice("limited");
      } else {
        setNotice("unavailable");
      }
    } finally {
      setBusyId(null);
    }
  }

  async function cancel(item: AppointmentItem) {
    if (busyId) return;
    const intentKeyId = `${item.id}:cancel`;
    intentKeys.current[intentKeyId] ??= crypto.randomUUID();
    setBusyId(item.id);
    setNotice(null);
    try {
      await cancelAppointment(
        locale,
        workspace,
        item.id,
        intentKeys.current[intentKeyId],
      );
      delete intentKeys.current[intentKeyId];
      setNotice("cancelled");
      reload();
    } catch (error: unknown) {
      if (isAuthorityError(error)) {
        window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
        return;
      }
      if (
        error instanceof CatalogError &&
        error.code === "invalid_state_transition"
      ) {
        delete intentKeys.current[intentKeyId];
        setNotice("conflict");
        reload();
      } else if (
        error instanceof CatalogError &&
        error.code === "rate_limited"
      ) {
        setNotice("limited");
      } else {
        setNotice("unavailable");
      }
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section
      className="schedule-panel"
      aria-labelledby="appointment-requests-heading"
    >
      <h2 id="appointment-requests-heading">{copy.heading}</h2>
      {notice && (
        <p
          role={
            notice === "confirmed" ||
            notice === "declined" ||
            notice === "cancelled"
              ? "status"
              : "alert"
          }
        >
          {copy[notice]}
        </p>
      )}
      {loading ? (
        <p role="status">{copy.loading}</p>
      ) : loadError ? (
        <div>
          <p role="alert">{copy[loadError]}</p>
          {loadError !== "entitlement" && (
            <button type="button" onClick={reload}>
              {copy.reload}
            </button>
          )}
        </div>
      ) : !page || page.results.length === 0 ? (
        <p role="status">{copy.empty}</p>
      ) : (
        <>
          <ul className="location-list">
            {page.results.map((item) => {
              const isBusy = busyId === item.id;
              return (
                <li
                  key={item.id}
                  className="location-card"
                  data-testid={`appointment-request-${item.id}`}
                >
                  <p>
                    <time dateTime={item.starts_at}>
                      <bdi dir="ltr">
                        {formatLocal(item.starts_at, locale, item.time_zone)} –{" "}
                        {formatLocal(item.ends_at, locale, item.time_zone)}
                      </bdi>
                    </time>
                  </p>
                  <p className="profile-hint">
                    {copy.timeZone} <bdi dir="ltr">{item.time_zone}</bdi>
                  </p>
                  {item.approval_expires_at && (
                    <p>
                      {copy.deadline}{" "}
                      <time dateTime={item.approval_expires_at}>
                        <bdi dir="ltr">
                          {formatLocal(
                            item.approval_expires_at,
                            locale,
                            item.time_zone,
                          )}
                        </bdi>
                      </time>
                    </p>
                  )}
                  <p className="profile-hint">
                    {copy.reference} <bdi dir="ltr">{item.id}</bdi>
                  </p>
                  <div className="schedule-selectors">
                    <button
                      type="button"
                      data-testid={`appointment-confirm-${item.id}`}
                      disabled={busyId !== null}
                      onClick={() => void decide(item, "confirm")}
                    >
                      {isBusy ? copy.saving : copy.confirm}
                    </button>
                    <button
                      type="button"
                      data-testid={`appointment-decline-${item.id}`}
                      disabled={busyId !== null}
                      onClick={() => void decide(item, "decline")}
                    >
                      {isBusy ? copy.saving : copy.decline}
                    </button>
                    <button
                      type="button"
                      data-testid={`appointment-cancel-${item.id}`}
                      disabled={busyId !== null}
                      onClick={() => void cancel(item)}
                    >
                      {isBusy ? copy.saving : copy.cancel}
                    </button>
                  </div>
                  <WorkspaceAppointmentReschedule
                    locale={locale}
                    workspace={workspace}
                    item={item}
                    disabled={busyId !== null}
                    onRescheduled={reload}
                  />
                </li>
              );
            })}
          </ul>
          <div className="schedule-selectors">
            {page.previous && (
              <button
                type="button"
                disabled={busyId !== null}
                onClick={() => {
                  setLoading(true);
                  setCursor(page.previous);
                }}
              >
                {copy.previous}
              </button>
            )}
            {page.next && (
              <button
                type="button"
                disabled={busyId !== null}
                onClick={() => {
                  setLoading(true);
                  setCursor(page.next);
                }}
              >
                {copy.next}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
