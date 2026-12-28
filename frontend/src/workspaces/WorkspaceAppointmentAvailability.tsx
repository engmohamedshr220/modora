import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  appointmentAvailabilityMessages,
  appointmentBookingMessages,
  type Locale,
} from "../i18n/messages";
import {
  appointmentAvailability,
  appointmentOfferings,
  type AppointmentAvailability,
  type AppointmentOffering,
  type AvailableSlot,
  type OfferingPage,
} from "./appointmentAvailabilityApi";
import { scheduleFailureFor, type ScheduleFailure } from "./scheduleApi";
import { WorkspaceAppointmentBooking } from "./WorkspaceAppointmentBooking";
import type { RecordedAppointment } from "./appointmentReservationApi";
import {
  listResources,
  resourceLocalizedLabel,
  type BookableResourceRecord,
} from "./resourceApi";

type Props = { locale: Locale; workspace: string };
function offeringKey(item: AppointmentOffering) {
  return [item.provider_id, item.service_id, item.location_id].join("/");
}
function displayInstant(instant: string) {
  return instant.replace("T", " ").replace(/:\d{2}(?:\.\d+)?(?=[+-])/, " ");
}

function AvailabilityLookup({ locale, workspace }: Props) {
  const copy = appointmentAvailabilityMessages[locale];
  const bookingCopy = appointmentBookingMessages[locale];
  const [slotChoice, setSlotChoice] = useState<AvailableSlot | null>(null);
  const [recorded, setRecorded] = useState<RecordedAppointment | null>(null);
  const [conflict, setConflict] = useState(false);
  const [conflictWithResources, setConflictWithResources] = useState(false);
  const [saving, setSaving] = useState(false);
  const [page, setPage] = useState<OfferingPage | null>(null);
  const [pageCursor, setPageCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [selection, setSelection] = useState("");
  const [date, setDate] = useState("");
  const [locationResources, setLocationResources] = useState<
    BookableResourceRecord[]
  >([]);
  const [selectedResourceIds, setSelectedResourceIds] = useState<string[]>([]);
  const [result, setResult] = useState<AppointmentAvailability | null>(null);
  const [failure, setFailure] = useState<ScheduleFailure | null>(null);
  const [loading, setLoading] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const currentLocale = useRef(locale);
  useEffect(() => {
    currentLocale.current = locale;
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    appointmentOfferings(
      currentLocale.current,
      workspace,
      controller.signal,
      pageCursor,
    )
      .then((value) => {
        if (!controller.signal.aborted) setPage(value);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => {
      controller.abort();
      pending.current?.abort();
      pending.current = null;
    };
  }, [workspace, pageCursor, revision]);

  function clearResult() {
    pending.current?.abort();
    pending.current = null;
    setLoading(false);
    setResult(null);
    setFailure(null);
    setSlotChoice(null);
    setRecorded(null);
    setConflict(false);
  }
  function changePage(cursor: string | null) {
    clearResult();
    setPage(null);
    setSelection("");
    setPageCursor(cursor);
  }
  const selected = page?.results.find(
    (item) => offeringKey(item) === selection,
  );
  const selectedLocationId = selected?.location_id ?? "";

  useEffect(() => {
    if (!selectedLocationId) return;
    const controller = new AbortController();
    void listResources(currentLocale.current, workspace, {
      locationId: selectedLocationId,
      status: "active",
      limit: 100,
      signal: controller.signal,
    })
      .then((res) => {
        if (!controller.signal.aborted) setLocationResources(res.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setLocationResources([]);
      });
    return () => controller.abort();
  }, [workspace, selectedLocationId]);

  const selectedResourceLabels = selectedResourceIds
    .map((id) => {
      const found = locationResources.find((item) => item.id === id);
      if (!found) return null;
      const label = resourceLocalizedLabel(found.name, locale);
      return label ? `${label} (${found.code})` : found.code;
    })
    .filter((value): value is string => Boolean(value));

  async function refreshAvailability() {
    if (!selected || !date || pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setResult(null);
    setFailure(null);
    try {
      const available = await appointmentAvailability(
        locale,
        workspace,
        controller.signal,
        selected,
        date,
        selectedResourceIds,
      );
      if (!controller.signal.aborted) setResult(available);
    } catch (error) {
      if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setLoading(false);
      }
    }
  }

  function query(event: FormEvent) {
    event.preventDefault();
    setSlotChoice(null);
    setRecorded(null);
    setConflict(false);
    void refreshAvailability();
  }

  function chooseSlot(slot: AvailableSlot) {
    setSlotChoice(slot);
    setRecorded(null);
    setConflict(false);
  }

  return (
    <>
      {!page && !failure && <p role="status">{copy.loading}</p>}
      {failure && <p role="alert">{copy[failure]}</p>}
      <button
        type="button"
        disabled={saving}
        onClick={() => {
          clearResult();
          setPage(null);
          setSelection("");
          setRevision((value) => value + 1);
        }}
      >
        {copy.reload}
      </button>
      {page && (
        <>
          {page.results.length ? (
            <form onSubmit={(event) => void query(event)}>
              <div className="schedule-selectors">
                <label>
                  {copy.offering}
                  <select
                    value={selection}
                    disabled={saving}
                    required
                    onChange={(event) => {
                      clearResult();
                      setSelection(event.target.value);
                      setSelectedResourceIds([]);
                      setLocationResources([]);
                    }}
                  >
                    <option value="">{copy.select}</option>
                    {page.results.map((item) => (
                      <option key={offeringKey(item)} value={offeringKey(item)}>
                        {[
                          item.service_name,
                          item.provider_name,
                          item.location_name,
                        ]
                          .map((name) => name[locale] || name.en || name.ar)
                          .join(" · ")}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.date}
                  <input
                    type="date"
                    disabled={saving}
                    dir="ltr"
                    required
                    min="0002-01-01"
                    max="9998-12-31"
                    value={date}
                    onChange={(event) => {
                      clearResult();
                      setDate(event.target.value);
                    }}
                  />
                </label>
              </div>
              {selected && (
                <p>
                  {copy.zone} <bdi>{selected.time_zone}</bdi>
                </p>
              )}
              {selected && locationResources.length > 0 && (
                <fieldset
                  className="location-card"
                  data-testid="availability-resources"
                >
                  <legend>{copy.resources}</legend>
                  <p className="profile-hint">{copy.resourcesHint}</p>
                  <div className="location-badges">
                    {locationResources.map((res) => {
                      const checked = selectedResourceIds.includes(res.id);
                      const label = resourceLocalizedLabel(res.name, locale);
                      return (
                        <label key={res.id} className="location-checkbox">
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={saving}
                            onChange={(event) => {
                              clearResult();
                              setSelectedResourceIds((prev) =>
                                event.target.checked
                                  ? [...prev, res.id].sort()
                                  : prev.filter((id) => id !== res.id),
                              );
                            }}
                          />
                          <span>
                            <bdi>{label}</bdi> (<bdi dir="ltr">{res.code}</bdi>)
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </fieldset>
              )}
              <button type="submit" disabled={!selected || loading || saving}>
                {copy.check}
              </button>
            </form>
          ) : (
            <p role="status">{copy.emptyOfferings}</p>
          )}
          <div className="schedule-selectors">
            {page.previous && (
              <button
                type="button"
                disabled={saving}
                onClick={() => changePage(page.previous)}
              >
                {copy.previous}
              </button>
            )}
            {page.next && (
              <button
                type="button"
                disabled={saving}
                onClick={() => changePage(page.next)}
              >
                {copy.next}
              </button>
            )}
          </div>
        </>
      )}
      {recorded && (
        <p
          role="status"
          className="availability-result"
          data-testid="appointment-confirmation"
        >
          {bookingCopy.confirmed} <bdi>{recorded.id}</bdi>
        </p>
      )}
      {conflict && (
        <p
          role="alert"
          className="schedule-stale"
          data-testid="appointment-conflict"
        >
          {conflictWithResources
            ? bookingCopy.resourceConflict
            : bookingCopy.conflict}
        </p>
      )}
      {loading && <p role="status">{copy.loadingSlots}</p>}
      {result && (
        <div className="availability-result" aria-live="polite">
          <p>{copy.advisory}</p>
          {result.slots.length ? (
            <ul className="availability-slots" aria-label={copy.slots}>
              {result.slots.map((slot, index) => (
                <li key={slot.starts_at}>
                  <button
                    type="button"
                    className="appointment-slot"
                    data-testid={`appointment-slot-${index}`}
                    aria-pressed={slotChoice?.starts_at === slot.starts_at}
                    disabled={saving}
                    onClick={() => chooseSlot(slot)}
                  >
                    <time dateTime={slot.starts_at} dir="ltr">
                      {displayInstant(slot.local_starts_at)}
                    </time>
                    <span aria-hidden="true"> – </span>
                    <time dateTime={slot.ends_at} dir="ltr">
                      {displayInstant(slot.local_ends_at)}
                    </time>
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p role="status">{copy.empty}</p>
          )}
        </div>
      )}
      {selected && slotChoice && (
        <WorkspaceAppointmentBooking
          key={`${slotChoice.starts_at}:${selectedResourceIds.join(",")}`}
          locale={locale}
          workspace={workspace}
          offering={selected}
          slot={slotChoice}
          resourceIds={selectedResourceIds}
          resourceLabels={selectedResourceLabels}
          startLabel={displayInstant(slotChoice.local_starts_at)}
          endLabel={displayInstant(slotChoice.local_ends_at)}
          onSaving={setSaving}
          onBooked={(appointment) => {
            setSlotChoice(null);
            setRecorded(appointment);
            void refreshAvailability();
          }}
          onConflict={() => {
            setSlotChoice(null);
            setConflictWithResources(selectedResourceIds.length > 0);
            setConflict(true);
            void refreshAvailability();
          }}
        />
      )}
    </>
  );
}

export function WorkspaceAppointmentAvailability(props: Props) {
  const [opened, setOpened] = useState(false);
  return (
    <section className="workspace-appointment-availability">
      <details
        onToggle={(event) => {
          if (event.currentTarget.open) setOpened(true);
        }}
      >
        <summary>
          {appointmentAvailabilityMessages[props.locale].heading}
        </summary>
        {opened && <AvailabilityLookup {...props} />}
      </details>
    </section>
  );
}
