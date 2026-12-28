import { useEffect, useRef, useState } from "react";
import type { Locale } from "../i18n/messages";
import {
  getAppointmentCalendar,
  type AppointmentCalendarItem,
  type AppointmentCalendarPage,
} from "./appointmentCalendarApi";
import {
  recordAppointmentOutcome,
  type AppointmentOutcome,
} from "./appointmentDecisionsApi";
import { CatalogError, type LocalizedText } from "./catalogApi";
import {
  listResources,
  resourceLocalizedLabel,
  type BookableResourceRecord,
} from "./resourceApi";
import { WorkspaceAppointmentNotifications } from "./WorkspaceAppointmentNotifications";

type Copy = {
  summary: string;
  from: string;
  to: string;
  status: string;
  allStatuses: string;
  resourceFilter: string;
  allResources: string;
  resourcesLabel: string;
  load: string;
  loading: string;
  empty: string;
  previous: string;
  next: string;
  checkIn: string;
  complete: string;
  noShow: string;
  saving: string;
  checkedIn: string;
  completed: string;
  noShowDone: string;
  conflict: string;
  unavailable: string;
  rangeError: string;
  statuses: Record<string, string>;
};

const copyByLocale: Record<Locale, Copy> = {
  en: {
    summary: "Appointment calendar & history",
    from: "From date (UTC)",
    to: "To date (UTC)",
    status: "Status",
    allStatuses: "All statuses",
    resourceFilter: "Resource",
    allResources: "All resources",
    resourcesLabel: "Resources",
    load: "Load calendar",
    loading: "Loading calendar…",
    empty: "No appointments in this date range.",
    previous: "Previous page",
    next: "Next page",
    checkIn: "Check in",
    complete: "Complete",
    noShow: "No-show",
    saving: "Updating…",
    checkedIn: "Appointment checked in.",
    completed: "Appointment completed.",
    noShowDone: "Appointment marked as no-show.",
    conflict: "This appointment is no longer eligible for that action.",
    unavailable: "Could not load the calendar. Please try again.",
    rangeError: "Select a valid range of up to 31 days.",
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
    summary: "تقويم المواعيد والسجل",
    from: "من تاريخ (UTC)",
    to: "إلى تاريخ (UTC)",
    status: "الحالة",
    allStatuses: "جميع الحالات",
    resourceFilter: "المورد",
    allResources: "جميع الموارد",
    resourcesLabel: "الموارد",
    load: "عرض التقويم",
    loading: "جارٍ تحميل التقويم…",
    empty: "لا توجد مواعيد في هذا النطاق الزمني.",
    previous: "الصفحة السابقة",
    next: "الصفحة التالية",
    checkIn: "تسجيل الحضور",
    complete: "إكمال الموعد",
    noShow: "لم يحضر",
    saving: "جارٍ التحديث…",
    checkedIn: "تم تسجيل حضور الموعد.",
    completed: "تم إكمال الموعد.",
    noShowDone: "تم تسجيل عدم حضور الموعد.",
    conflict: "لم يعد هذا الموعد مؤهلاً لهذا الإجراء.",
    unavailable: "تعذر تحميل التقويم. حاول مرة أخرى.",
    rangeError: "اختر نطاقًا زمنيًا صالحًا بحد أقصى 31 يومًا.",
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

function defaultRange() {
  const start = new Date();
  start.setUTCHours(0, 0, 0, 0);
  const end = new Date(start.getTime() + 7 * 24 * 60 * 60 * 1000);
  return {
    from: start.toISOString().slice(0, 10),
    to: end.toISOString().slice(0, 10),
  };
}

function isAuthorityError(error: unknown): boolean {
  return (
    error instanceof CatalogError &&
    (error.code === "authentication_required" ||
      error.code === "permission_denied" ||
      error.code === "not_found")
  );
}

export function WorkspaceAppointmentCalendar({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = copyByLocale[locale];
  const initial = defaultRange();
  const [open, setOpen] = useState(false);
  const [fromDate, setFromDate] = useState(initial.from);
  const [toDate, setToDate] = useState(initial.to);
  const [status, setStatus] = useState("");
  const [resourceId, setResourceId] = useState("");
  const [resources, setResources] = useState<BookableResourceRecord[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [page, setPage] = useState<AppointmentCalendarPage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<"rangeError" | "unavailable" | null>(null);
  const [notice, setNotice] = useState<
    "checkedIn" | "completed" | "noShowDone" | "conflict" | "unavailable" | null
  >(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const intentKeys = useRef<Record<string, string>>({});

  const startsFrom = `${fromDate}T00:00:00Z`;
  const startsTo = `${toDate}T23:59:59Z`;
  const diffMs = Date.parse(startsTo) - Date.parse(startsFrom);
  const rangeInvalid =
    !Number.isFinite(diffMs) || diffMs <= 0 || diffMs > 31 * 86400 * 1000;

  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    void listResources(locale, workspace, {
      status: "active",
      limit: 100,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) setResources(res.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setResources([]);
      });
    return () => controller.abort();
  }, [open, locale, workspace]);

  useEffect(() => {
    if (!open || rangeInvalid) return;
    const controller = new AbortController();
    getAppointmentCalendar(
      locale,
      workspace,
      {
        startsFrom,
        startsTo,
        status: status || undefined,
        resourceId: resourceId || undefined,
        cursor,
        limit: 25,
      },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setError(null);
        setLoading(false);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        if (isAuthorityError(caught)) {
          window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
          return;
        }
        setError("unavailable");
        setLoading(false);
      });
    return () => controller.abort();
  }, [
    open,
    rangeInvalid,
    startsFrom,
    startsTo,
    locale,
    workspace,
    status,
    resourceId,
    cursor,
    revision,
  ]);

  async function applyOutcome(
    item: AppointmentCalendarItem,
    action: AppointmentOutcome,
  ) {
    if (busyId) return;
    const keyId = `${item.id}:${action}`;
    intentKeys.current[keyId] ??= crypto.randomUUID();
    setBusyId(item.id);
    setNotice(null);
    try {
      await recordAppointmentOutcome(
        locale,
        workspace,
        item.id,
        action,
        intentKeys.current[keyId],
      );
      delete intentKeys.current[keyId];
      setNotice(
        action === "check_in"
          ? "checkedIn"
          : action === "complete"
            ? "completed"
            : "noShowDone",
      );
      setRevision((v) => v + 1);
    } catch (caught: unknown) {
      if (isAuthorityError(caught)) {
        window.dispatchEvent(new CustomEvent("workspace-authority-lost"));
        return;
      }
      if (
        caught instanceof CatalogError &&
        caught.code === "invalid_state_transition"
      ) {
        delete intentKeys.current[keyId];
        setNotice("conflict");
        setRevision((v) => v + 1);
      } else {
        setNotice("unavailable");
      }
    } finally {
      setBusyId(null);
    }
  }

  return (
    <details
      className="schedule-panel"
      data-testid="appointment-calendar-details"
      open={open}
      onToggle={(event) =>
        setOpen((event.currentTarget as HTMLDetailsElement).open)
      }
    >
      <summary>{copy.summary}</summary>
      <div className="schedule-selectors">
        <label>
          {copy.from}
          <input
            type="date"
            dir="ltr"
            data-testid="calendar-from"
            value={fromDate}
            onChange={(event) => {
              setFromDate(event.target.value);
              setCursor(null);
            }}
          />
        </label>
        <label>
          {copy.to}
          <input
            type="date"
            dir="ltr"
            data-testid="calendar-to"
            value={toDate}
            onChange={(event) => {
              setToDate(event.target.value);
              setCursor(null);
            }}
          />
        </label>
        <label>
          {copy.status}
          <select
            data-testid="calendar-status"
            value={status}
            onChange={(event) => {
              setStatus(event.target.value);
              setCursor(null);
            }}
          >
            <option value="">{copy.allStatuses}</option>
            {Object.entries(copy.statuses).map(([key, label]) => (
              <option key={key} value={key}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {resources.length > 0 && (
          <label>
            {copy.resourceFilter}
            <select
              data-testid="calendar-resource"
              value={resourceId}
              onChange={(event) => {
                setResourceId(event.target.value);
                setCursor(null);
              }}
            >
              <option value="">{copy.allResources}</option>
              {resources.map((res) => (
                <option key={res.id} value={res.id}>
                  {resourceLocalizedLabel(res.name, locale)} ({res.code})
                </option>
              ))}
            </select>
          </label>
        )}
        <button
          type="button"
          data-testid="calendar-load"
          onClick={() => {
            setCursor(null);
            setRevision((v) => v + 1);
          }}
        >
          {copy.load}
        </button>
      </div>
      {notice && (
        <p
          role={
            notice === "conflict" || notice === "unavailable"
              ? "alert"
              : "status"
          }
        >
          {copy[notice]}
        </p>
      )}
      {loading && !rangeInvalid && <p role="status">{copy.loading}</p>}
      {(rangeInvalid || error) && (
        <p role="alert">{copy[rangeInvalid ? "rangeError" : error!]}</p>
      )}
      {!loading &&
        !rangeInvalid &&
        !error &&
        page &&
        (page.results.length === 0 ? (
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
                    data-testid={`calendar-item-${item.id}`}
                  >
                    <p>
                      <strong>
                        <bdi>{labelFor(item.service_name, locale)}</bdi>
                      </strong>{" "}
                      · <bdi>{labelFor(item.provider_name, locale)}</bdi> ·{" "}
                      <bdi>{labelFor(item.location_name, locale)}</bdi>
                    </p>
                    <p>
                      <time dateTime={item.starts_at} dir="ltr">
                        {item.local_starts_at} – {item.local_ends_at}
                      </time>{" "}
                      <bdi dir="ltr">{item.time_zone}</bdi>
                    </p>
                    <p className="profile-hint">
                      {copy.statuses[item.status] ?? item.status}
                      {item.customer_name && (
                        <>
                          {" "}
                          · <bdi>{item.customer_name}</bdi>
                        </>
                      )}
                    </p>
                    {((item.resources && item.resources.length > 0) ||
                      (item.resource_ids && item.resource_ids.length > 0)) && (
                      <div className="location-badges">
                        {item.resources && item.resources.length > 0 ? (
                          item.resources.map((res) => (
                            <span key={res.id} className="location-badge">
                              <bdi>{labelFor(res.name, locale)}</bdi> (
                              <bdi dir="ltr">{res.code}</bdi>)
                            </span>
                          ))
                        ) : (
                          <span className="location-badge">
                            {copy.resourcesLabel}: {item.resource_ids?.length}
                          </span>
                        )}
                      </div>
                    )}
                    <div className="schedule-selectors">
                      {item.status === "confirmed" && (
                        <>
                          <button
                            type="button"
                            data-testid={`appointment-check-in-${item.id}`}
                            disabled={busyId !== null}
                            onClick={() => void applyOutcome(item, "check_in")}
                          >
                            {isBusy ? copy.saving : copy.checkIn}
                          </button>
                          <button
                            type="button"
                            data-testid={`appointment-no-show-${item.id}`}
                            disabled={busyId !== null}
                            onClick={() => void applyOutcome(item, "no_show")}
                          >
                            {isBusy ? copy.saving : copy.noShow}
                          </button>
                        </>
                      )}
                      {item.status === "checked_in" && (
                        <button
                          type="button"
                          data-testid={`appointment-complete-${item.id}`}
                          disabled={busyId !== null}
                          onClick={() => void applyOutcome(item, "complete")}
                        >
                          {isBusy ? copy.saving : copy.complete}
                        </button>
                      )}
                    </div>
                    <WorkspaceAppointmentNotifications
                      locale={locale}
                      workspace={workspace}
                      appointmentId={item.id}
                    />
                  </li>
                );
              })}
            </ul>
            <div className="schedule-selectors">
              {page.previous && (
                <button type="button" onClick={() => setCursor(page.previous)}>
                  {copy.previous}
                </button>
              )}
              {page.next && (
                <button type="button" onClick={() => setCursor(page.next)}>
                  {copy.next}
                </button>
              )}
            </div>
          </>
        ))}
    </details>
  );
}
