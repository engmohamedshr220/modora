import { useEffect, useState, type FormEvent } from "react";
import { scheduleCoordinationMessages, type Locale } from "../i18n/messages";
import { listProviders, type ProviderRecord } from "./catalogApi";
import {
  coordinationLabel,
  getScheduleCoordination,
  ScheduleCoordinationError,
  type ScheduleCoordinationResponse,
} from "./scheduleCoordinationApi";

function isoToday(offsetDays = 0): string {
  const date = new Date();
  date.setUTCDate(date.getUTCDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

function daysBetweenInclusive(start: string, end: string): number {
  const s = Date.parse(start + "T00:00:00Z");
  const e = Date.parse(end + "T00:00:00Z");
  if (Number.isNaN(s) || Number.isNaN(e) || e < s) return -1;
  return Math.round((e - s) / 86400000) + 1;
}

export function WorkspaceScheduleCoordination({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = scheduleCoordinationMessages[locale];
  const [providers, setProviders] = useState<ProviderRecord[]>([]);
  const [providerId, setProviderId] = useState("");
  const [startDate, setStartDate] = useState(() => isoToday(0));
  const [endDate, setEndDate] = useState(() => isoToday(6));
  const [locationId, setLocationId] = useState("");
  const [result, setResult] = useState<ScheduleCoordinationResponse | null>(
    null,
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void listProviders(locale, workspace, { isActive: true }, controller.signal)
      .then((page) => {
        if (controller.signal.aborted) return;
        const rows = Array.isArray(page?.results) ? page.results : [];
        setProviders(rows.filter((row) => row.is_active));
      })
      .catch(() => {
        if (!controller.signal.aborted) setProviders([]);
      });
    return () => controller.abort();
  }, [locale, workspace]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (loading) return;
    setError("");
    const span = daysBetweenInclusive(startDate, endDate);
    if (!providerId || span < 1 || span > 7) {
      setError(copy.rangeError);
      return;
    }
    setLoading(true);
    try {
      const data = await getScheduleCoordination(locale, workspace, {
        provider_id: providerId,
        start_date: startDate,
        end_date: endDate,
        ...(locationId ? { location_id: locationId } : {}),
      });
      setResult(data);
    } catch (caught) {
      if (
        caught instanceof ScheduleCoordinationError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        setResult(null);
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      if (caught instanceof ScheduleCoordinationError) {
        if (caught.code === "validation_error") setError(copy.rangeError);
        else if (caught.code === "entitlement_required")
          setError(copy.entitlementError);
        else if (caught.code === "rate_limited") setError(copy.rateLimited);
        else setError(copy.unavailable);
      } else {
        setError(copy.unavailable);
      }
    } finally {
      setLoading(false);
    }
  }

  return (
    <section
      className="workspace-schedule-coordination"
      aria-labelledby="schedule-coordination-heading"
    >
      <h2 id="schedule-coordination-heading">{copy.heading}</h2>
      {providers.length === 0 ? (
        <p>{copy.emptyProviders}</p>
      ) : (
        <form onSubmit={(event) => void handleSubmit(event)} noValidate>
          <label>
            {copy.provider}
            <select
              value={providerId}
              disabled={loading}
              onChange={(event) => {
                setProviderId(event.target.value);
                setLocationId("");
              }}
            >
              <option value="">{copy.selectProvider}</option>
              {providers.map((provider) => (
                <option key={provider.id} value={provider.id}>
                  {coordinationLabel(provider.display_name, locale) ||
                    provider.id}
                </option>
              ))}
            </select>
          </label>
          <label>
            {copy.startDate}
            <input
              type="date"
              dir="ltr"
              value={startDate}
              disabled={loading}
              onChange={(event) => setStartDate(event.target.value)}
            />
          </label>
          <label>
            {copy.endDate}
            <input
              type="date"
              dir="ltr"
              value={endDate}
              disabled={loading}
              onChange={(event) => setEndDate(event.target.value)}
            />
          </label>
          {result && result.locations.length > 1 && (
            <label>
              {copy.locationFilter}
              <select
                value={locationId}
                disabled={loading}
                onChange={(event) => setLocationId(event.target.value)}
              >
                <option value="">{copy.allLocations}</option>
                {result.locations.map((loc) => (
                  <option key={loc.location_id} value={loc.location_id}>
                    {coordinationLabel(loc.location_name, locale) ||
                      loc.location_id}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button type="submit" disabled={loading}>
            {loading ? copy.loading : copy.load}
          </button>
        </form>
      )}

      {error && <p role="alert">{error}</p>}

      {result && (
        <>
          <h3>
            <bdi>
              {coordinationLabel(result.provider_display_name, locale) ||
                result.provider_id}
            </bdi>
          </h3>
          {result.locations.length === 0 ? (
            <p>{copy.emptyLocations}</p>
          ) : (
            <ul className="location-list">
              {result.locations.map((loc) => (
                <li key={loc.location_id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{coordinationLabel(loc.location_name, locale)}</bdi>
                    </strong>
                    <span className="location-badge">
                      {copy.timeZone}: <bdi dir="ltr">{loc.time_zone}</bdi>
                    </span>
                  </div>
                  <ul>
                    {loc.days.map((day) => (
                      <li key={day.local_date}>
                        <bdi dir="ltr">{day.local_date}</bdi>:{" "}
                        {day.effective_hours.length === 0 ? (
                          copy.noHours
                        ) : (
                          <bdi dir="ltr">
                            {day.effective_hours
                              .map((h) => `${h.start}–${h.end}`)
                              .join(", ")}
                          </bdi>
                        )}{" "}
                        {day.has_conflict && (
                          <span className="location-badge">
                            {copy.conflict}
                          </span>
                        )}
                      </li>
                    ))}
                  </ul>
                  <h4>{copy.appointments}</h4>
                  {loc.appointments.length === 0 ? (
                    <p>{copy.noAppointments}</p>
                  ) : (
                    <ul>
                      {loc.appointments.map((appt) => (
                        <li key={appt.id}>
                          <bdi dir="ltr">
                            {appt.local_starts_at} – {appt.local_ends_at}
                          </bdi>{" "}
                          ({appt.status})
                        </li>
                      ))}
                    </ul>
                  )}
                </li>
              ))}
            </ul>
          )}

          <h3>{copy.opaqueHeading}</h3>
          {result.opaque_busy_intervals.length === 0 ? (
            <p>{copy.noOpaque}</p>
          ) : (
            <ul className="location-list" aria-label={copy.opaqueHeading}>
              {result.opaque_busy_intervals.map((block) => (
                <li
                  key={`${block.occupied_start}-${block.occupied_end}`}
                  className="location-card"
                >
                  <div className="location-card-header">
                    <span className="location-badge">{copy.opaqueLabel}</span>
                    <bdi dir="ltr">
                      {block.occupied_start} – {block.occupied_end}
                    </bdi>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </section>
  );
}
