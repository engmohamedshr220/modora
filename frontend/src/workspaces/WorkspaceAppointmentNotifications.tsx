import { useEffect, useState } from "react";
import type { Locale } from "../i18n/messages";
import {
  listAppointmentNotifications,
  type AppointmentNotificationPage,
} from "./appointmentNotificationsApi";
import { CatalogError } from "./catalogApi";

type Copy = {
  summary: string;
  loading: string;
  empty: string;
  unavailable: string;
  previous: string;
  next: string;
  attempts: string;
  sentAt: string;
  statuses: Record<string, string>;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    summary: "Notification history",
    loading: "Loading notifications…",
    empty: "No notification deliveries recorded.",
    unavailable: "Could not load notification history.",
    previous: "Previous",
    next: "Next",
    attempts: "Attempts",
    sentAt: "Sent",
    statuses: {
      pending: "Pending",
      sending: "Sending",
      sent: "Sent",
      failed: "Failed",
      skipped: "Skipped",
    },
  },
  ar: {
    summary: "سجل الإشعارات",
    loading: "جارٍ تحميل الإشعارات…",
    empty: "لا توجد إشعارات مسجلة.",
    unavailable: "تعذر تحميل سجل الإشعارات.",
    previous: "السابق",
    next: "التالي",
    attempts: "المحاولات",
    sentAt: "تاريخ الإرسال",
    statuses: {
      pending: "قيد الانتظار",
      sending: "جارٍ الإرسال",
      sent: "تم الإرسال",
      failed: "فشل",
      skipped: "تم التجاوز",
    },
  },
};

export function WorkspaceAppointmentNotifications({
  locale,
  workspace,
  appointmentId,
}: {
  locale: Locale;
  workspace: string;
  appointmentId: string;
}) {
  const copy = copyByLocale[locale];
  const [open, setOpen] = useState(false);
  const [cursor, setCursor] = useState<string | null>(null);
  const [page, setPage] = useState<AppointmentNotificationPage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    listAppointmentNotifications(
      locale,
      workspace,
      appointmentId,
      { cursor, limit: 25 },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setError(false);
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (
          caught instanceof CatalogError &&
          (caught.code === "authentication_required" ||
            caught.code === "permission_denied" ||
            caught.code === "not_found")
        ) {
          window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
          return;
        }
        setError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [open, locale, workspace, appointmentId, cursor]);

  return (
    <details
      data-testid={`appointment-notifications-${appointmentId}`}
      open={open}
      onToggle={(event) => {
        const nextOpen = (event.currentTarget as HTMLDetailsElement).open;
        setOpen(nextOpen);
        if (nextOpen) setLoading(true);
      }}
    >
      <summary>{copy.summary}</summary>
      {loading && <p role="status">{copy.loading}</p>}
      {error && <p role="alert">{copy.unavailable}</p>}
      {!loading &&
        !error &&
        page &&
        (page.results.length === 0 ? (
          <p role="status">{copy.empty}</p>
        ) : (
          <>
            <ul className="location-list">
              {page.results.map((item) => (
                <li
                  key={item.id}
                  data-testid={`notification-row-${item.id}`}
                  className="profile-hint"
                >
                  <strong>{item.kind}</strong> ·{" "}
                  {copy.statuses[item.status] ?? item.status} ·{" "}
                  <bdi dir="ltr">{item.locale}</bdi> · {copy.attempts}:{" "}
                  {item.attempt_count}
                  {item.sent_at && (
                    <>
                      {" "}
                      · {copy.sentAt}:{" "}
                      <time dateTime={item.sent_at} dir="ltr">
                        {item.sent_at}
                      </time>
                    </>
                  )}
                  {item.last_error_code && (
                    <>
                      {" "}
                      · <bdi dir="ltr">{item.last_error_code}</bdi>
                    </>
                  )}
                </li>
              ))}
            </ul>
            <div className="schedule-selectors">
              {page.previous && (
                <button
                  type="button"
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
        ))}
    </details>
  );
}
