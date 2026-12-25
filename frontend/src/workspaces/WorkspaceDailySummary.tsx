import { useEffect, useState } from "react";
import type { Locale } from "../i18n/messages";
import { CatalogError, type LocalizedText } from "./catalogApi";
import {
  getDailySummary,
  type DailyNextActionKind,
  type DailySummaryResponse,
} from "./dailySummaryApi";

type Copy = {
  heading: string;
  dateLabel: string;
  refresh: string;
  loading: string;
  empty: string;
  unavailable: string;
  nextActionsHeading: string;
  noNextActions: string;
  bookingsHeading: string;
  total: string;
  requested: string;
  confirmed: string;
  checkedIn: string;
  completed: string;
  noShow: string;
  truncated: string;
  actionLabels: Record<DailyNextActionKind, string>;
  statuses: Record<string, string>;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    heading: "Daily bookings & next actions",
    dateLabel: "Date",
    refresh: "Refresh",
    loading: "Loading daily summary…",
    empty: "No appointments scheduled for this day.",
    unavailable: "Could not load today's bookings. Please try again.",
    nextActionsHeading: "Next actions",
    noNextActions: "You're all caught up for this day.",
    bookingsHeading: "Bookings",
    total: "Total",
    requested: "Requested",
    confirmed: "Confirmed",
    checkedIn: "Checked in",
    completed: "Completed",
    noShow: "No-show",
    truncated: "Showing the first 50 appointments for this day.",
    actionLabels: {
      confirm_pending: "Confirm pending requests",
      check_in_due: "Check in upcoming appointments",
      complete_checked_in: "Complete checked-in appointments",
      mark_no_show: "Review overdue appointments for no-show",
      publish_profile: "Publish your public profile",
      add_availability: "Add provider weekly availability",
    },
    statuses: {
      requested: "Requested",
      confirmed: "Confirmed",
      checked_in: "Checked in",
      completed: "Completed",
      no_show: "No-show",
      cancelled: "Cancelled",
      declined: "Declined",
      expired: "Expired",
    },
  },
  ar: {
    heading: "حجوزات اليوم والإجراءات التالية",
    dateLabel: "التاريخ",
    refresh: "تحديث",
    loading: "جارٍ تحميل ملخص اليوم…",
    empty: "لا توجد مواعيد مجدولة في هذا اليوم.",
    unavailable: "تعذر تحميل حجوزات اليوم. حاول مرة أخرى.",
    nextActionsHeading: "الإجراءات التالية",
    noNextActions: "لا توجد إجراءات معلّقة لهذا اليوم.",
    bookingsHeading: "الحجوزات",
    total: "الإجمالي",
    requested: "بانتظار الموافقة",
    confirmed: "مؤكد",
    checkedIn: "تم الحضور",
    completed: "مكتمل",
    noShow: "لم يحضر",
    truncated: "يتم عرض أول 50 موعدًا لهذا اليوم.",
    actionLabels: {
      confirm_pending: "تأكيد الطلبات المعلّقة",
      check_in_due: "تسجيل حضور المواعيد القادمة",
      complete_checked_in: "إكمال المواعيد التي تم حضورها",
      mark_no_show: "مراجعة المواعيد المتأخرة كعدم حضور",
      publish_profile: "نشر صفحتك العامة",
      add_availability: "إضافة أوقات العمل الأسبوعية",
    },
    statuses: {
      requested: "بانتظار الموافقة",
      confirmed: "مؤكد",
      checked_in: "تم الحضور",
      completed: "مكتمل",
      no_show: "لم يحضر",
      cancelled: "ملغى",
      declined: "مرفوض",
      expired: "منتهي",
    },
  },
};

function labelFor(value: LocalizedText, locale: Locale): string {
  return (
    value[locale]?.trim() || value[locale === "ar" ? "en" : "ar"]?.trim() || ""
  );
}

function todayIso(): string {
  return new Date().toISOString().slice(0, 10);
}

function isSessionExpiredError(error: unknown): boolean {
  return (
    error instanceof CatalogError && error.code === "authentication_required"
  );
}

export function WorkspaceDailySummary({
  locale,
  workspace,
  initialDate,
}: {
  locale: Locale;
  workspace: string;
  initialDate?: string;
}) {
  const copy = copyByLocale[locale];
  const [date, setDate] = useState(initialDate ?? todayIso());
  const [revision, setRevision] = useState(0);
  const requestKey = `${locale}:${workspace}:${date}:${revision}`;
  const [resultState, setResultState] = useState<{
    key: string;
    summary: DailySummaryResponse | null;
    error: boolean;
  }>({ key: "", summary: null, error: false });

  const loading = resultState.key !== requestKey;
  const summary = resultState.summary;
  const error = !loading && resultState.error;

  useEffect(() => {
    const controller = new AbortController();
    getDailySummary(locale, workspace, date, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setResultState({ key: requestKey, summary: result, error: false });
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (isSessionExpiredError(caught)) {
          window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
          return;
        }
        setResultState({ key: requestKey, summary: null, error: true });
      });
    return () => controller.abort();
  }, [locale, workspace, date, revision, requestKey]);

  return (
    <section
      className="workspace-panel"
      aria-labelledby="daily-summary-heading"
      dir={locale === "ar" ? "rtl" : "ltr"}
    >
      <div className="workspace-panel-header">
        <h2 id="daily-summary-heading">{copy.heading}</h2>
        <div className="workspace-controls">
          <label>
            <span>{copy.dateLabel}</span>
            <input
              type="date"
              value={date}
              onChange={(event) => setDate(event.target.value)}
            />
          </label>
          <button
            type="button"
            className="secondary-button"
            onClick={() => setRevision((value) => value + 1)}
          >
            {copy.refresh}
          </button>
        </div>
      </div>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && error && (
        <p role="alert" className="form-error">
          {copy.unavailable}
        </p>
      )}

      {!loading && !error && summary && (
        <>
          <div className="summary-counts" aria-label={copy.bookingsHeading}>
            <div>
              <span>{copy.total}</span>
              <strong>{summary.counts.total}</strong>
            </div>
            <div>
              <span>{copy.requested}</span>
              <strong>{summary.counts.requested}</strong>
            </div>
            <div>
              <span>{copy.confirmed}</span>
              <strong>{summary.counts.confirmed}</strong>
            </div>
            <div>
              <span>{copy.checkedIn}</span>
              <strong>{summary.counts.checked_in}</strong>
            </div>
            <div>
              <span>{copy.completed}</span>
              <strong>{summary.counts.completed}</strong>
            </div>
            <div>
              <span>{copy.noShow}</span>
              <strong>{summary.counts.no_show}</strong>
            </div>
          </div>

          <h3>{copy.nextActionsHeading}</h3>
          {summary.next_actions.length === 0 ? (
            <p>{copy.noNextActions}</p>
          ) : (
            <ul className="next-actions-list">
              {summary.next_actions.map((action) => (
                <li key={action.kind}>
                  <span>{copy.actionLabels[action.kind]}</span>
                  <strong>{action.count}</strong>
                </li>
              ))}
            </ul>
          )}

          <h3>{copy.bookingsHeading}</h3>
          {summary.appointments.length === 0 ? (
            <p>{copy.empty}</p>
          ) : (
            <ul className="daily-bookings-list">
              {summary.appointments.map((item) => (
                <li key={item.id}>
                  <div>
                    <strong>{labelFor(item.service_name, locale)}</strong>
                    <span>{labelFor(item.provider_name, locale)}</span>
                    <span>{labelFor(item.location_name, locale)}</span>
                    {item.customer_name && <span>{item.customer_name}</span>}
                  </div>
                  <div>
                    <time dateTime={item.starts_at}>
                      {item.local_starts_at.slice(11, 16)}
                    </time>
                    <span>{copy.statuses[item.status] ?? item.status}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {summary.truncated && <p>{copy.truncated}</p>}
        </>
      )}
    </section>
  );
}
