import { useEffect, useRef, useState, type FormEvent } from "react";
import { appointmentBookingMessages, type Locale } from "../i18n/messages";
import { currentWorkspace } from "./api";
import type {
  AppointmentOffering,
  AvailableSlot,
} from "./appointmentAvailabilityApi";
import {
  reserveAppointment,
  type RecordedAppointment,
} from "./appointmentReservationApi";
import { CatalogError } from "./catalogApi";
import { CustomerError, listCustomers, type CustomerPage } from "./customerApi";
import { scheduleFailureFor, type ScheduleFailure } from "./scheduleApi";

type Props = {
  locale: Locale;
  workspace: string;
  offering: AppointmentOffering;
  slot: AvailableSlot;
  resourceIds?: string[];
  resourceLabels?: string[];
  startLabel: string;
  endLabel: string;
  onSaving: (value: boolean) => void;
  onBooked: (appointment: RecordedAppointment) => void;
  onConflict: () => void;
};

export function WorkspaceAppointmentBooking({
  locale,
  workspace,
  offering,
  slot,
  resourceIds = [],
  resourceLabels = [],
  startLabel,
  endLabel,
  onSaving,
  onBooked,
  onConflict,
}: Props) {
  const copy = appointmentBookingMessages[locale];
  const [page, setPage] = useState<CustomerPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [customer, setCustomer] = useState("");
  const [loadFailure, setLoadFailure] = useState<ScheduleFailure | null>(null);
  const [error, setError] = useState<ScheduleFailure | null>(null);
  const [busy, setBusy] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const intentKey = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const language = useRef(locale);

  useEffect(() => {
    heading.current?.focus();
    return () => pending.current?.abort();
  }, []);

  const resourceKey = [...resourceIds].sort().join(",");

  useEffect(() => {
    intentKey.current = null;
  }, [resourceKey]);

  useEffect(() => {
    language.current = locale;
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    listCustomers(
      language.current,
      workspace,
      { cursor, isActive: true },
      controller.signal,
    )
      .then((value) => {
        if (controller.signal.aborted) return;
        setPage(value);
        setLoadFailure(null);
      })
      .catch((failure: unknown) => {
        if (controller.signal.aborted) return;
        if (failure instanceof CustomerError && failure.code === "not_found")
          window.dispatchEvent(new Event("workspace-authority-lost"));
        setLoadFailure(
          scheduleFailureFor(
            failure instanceof CustomerError
              ? new CatalogError(failure.code)
              : failure,
          ),
        );
      });
    return () => controller.abort();
  }, [workspace, cursor, revision]);

  function changeCustomer(value: string) {
    setCustomer(value);
    setError(null);
    intentKey.current = null;
  }

  function changePage(value: string | null) {
    changeCustomer("");
    setPage(null);
    setLoadFailure(null);
    setCursor(value);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (
      !customer ||
      pending.current ||
      !page?.results.some((item) => item.is_active && item.id === customer)
    )
      return;
    const controller = new AbortController();
    pending.current = controller;
    intentKey.current ??= crypto.randomUUID();
    setBusy(true);
    onSaving(true);
    setError(null);
    try {
      const appointment = await reserveAppointment(
        locale,
        workspace,
        {
          service_id: offering.service_id,
          provider_id: offering.provider_id,
          location_id: offering.location_id,
          customer_id: customer,
          starts_at: slot.starts_at,
          ...(resourceIds.length > 0 ? { resource_ids: resourceIds } : {}),
        },
        intentKey.current,
        controller.signal,
      );
      if (!controller.signal.aborted) onBooked(appointment);
    } catch (failure: unknown) {
      if (controller.signal.aborted) return;
      if (
        failure instanceof CatalogError &&
        failure.code === "booking_conflict"
      ) {
        onConflict();
      } else {
        if (failure instanceof CatalogError && failure.code === "not_found") {
          setPage(null);
          try {
            await currentWorkspace(locale, workspace, controller.signal);
          } catch {
            if (!controller.signal.aborted)
              window.dispatchEvent(new Event("workspace-authority-lost"));
            return;
          }
          if (controller.signal.aborted) return;
          setPage(page);
        }
        setError(scheduleFailureFor(failure));
      }
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
        onSaving(false);
      }
    }
  }

  const names = [
    offering.service_name,
    offering.provider_name,
    offering.location_name,
  ].map((name) => name[locale] || name.en || name.ar);
  const activeCustomers = page?.results.filter((row) => row.is_active) ?? [];
  return (
    <section aria-label={copy.heading} className="appointment-entry">
      <h3 ref={heading} tabIndex={-1}>
        {copy.heading}
      </h3>
      <p>
        {names.join(" · ")} <bdi>{offering.time_zone}</bdi>
      </p>
      <p>
        <bdi>
          {startLabel} – {endLabel}
        </bdi>
      </p>
      {resourceLabels.length > 0 && (
        <p className="profile-hint">
          {copy.selectedResources}: <bdi>{resourceLabels.join(" · ")}</bdi>
        </p>
      )}
      {!page && !loadFailure && <p role="status">{copy.loading}</p>}
      {loadFailure && (
        <div>
          <p role="alert">{copy[loadFailure]}</p>
          <button
            type="button"
            onClick={() => {
              setLoadFailure(null);
              setRevision((value) => value + 1);
            }}
          >
            {copy.reload}
          </button>
        </div>
      )}
      {page && (
        <form onSubmit={(event) => void submit(event)}>
          {activeCustomers.length ? (
            <label>
              {copy.customer}
              <select
                data-testid="appointment-customer"
                value={customer}
                required
                disabled={busy}
                onChange={(event) => changeCustomer(event.target.value)}
              >
                <option value="">{copy.selectCustomer}</option>
                {activeCustomers.map((row) => (
                  <option key={row.id} value={row.id}>
                    {[row.full_name, row.email || row.phone]
                      .filter(Boolean)
                      .join(" · ")}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p role="status">{copy.empty}</p>
          )}
          <div className="schedule-selectors">
            {page.previous && (
              <button
                type="button"
                disabled={busy}
                onClick={() => changePage(page.previous)}
              >
                {copy.previous}
              </button>
            )}
            {page.next && (
              <button
                type="button"
                disabled={busy}
                onClick={() => changePage(page.next)}
              >
                {copy.next}
              </button>
            )}
          </div>
          {error && <p role="alert">{copy[error]}</p>}
          <button
            type="submit"
            className="schedule-save"
            data-testid="appointment-submit"
            disabled={busy || !customer}
          >
            {busy
              ? copy.saving
              : error === "unavailable"
                ? copy.retry
                : copy.record}
          </button>
        </form>
      )}
    </section>
  );
}
