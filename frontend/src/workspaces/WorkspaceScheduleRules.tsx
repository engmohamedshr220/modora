import { useEffect, useRef, useState, type FormEvent } from "react";
import {
  scheduleMessages,
  scheduleRulesMessages,
  type Locale,
} from "../i18n/messages";
import {
  requestSchedule,
  scheduleFailureFor,
  type ScheduleFailure,
  type WeeklyInterval,
} from "./scheduleApi";
import {
  requestBreaks,
  requestDateRule,
  type DateMode,
  type DateRuleSnapshot,
} from "./scheduleRulesApi";

type Props = { locale: Locale; workspace: string };
type Draft = { id: string; weekday: number; start: string; end: string };
type WeekSnapshot = { etag: string; timeZone: string; hours: WeeklyInterval[] };

async function requestWeek(
  kind: "hours" | "breaks",
  locale: Locale,
  workspace: string,
  provider: string,
  location: string,
  signal: AbortSignal,
  edit?: { etag: string; hours: WeeklyInterval[] },
): Promise<WeekSnapshot> {
  if (kind === "breaks")
    return requestBreaks(locale, workspace, provider, location, signal, edit);
  const { schedule, etag } = await requestSchedule(
    locale,
    workspace,
    provider,
    location,
    signal,
    edit,
  );
  return { etag, timeZone: schedule.time_zone, hours: schedule.weekly_hours };
}

function clockTime(minute: number) {
  return [
    Math.floor(minute / 60)
      .toString()
      .padStart(2, "0"),
    (minute % 60).toString().padStart(2, "0"),
  ].join(":");
}

function minuteOfDay(time: string) {
  const [hour, minute] = time.split(":").map(Number);
  return hour * 60 + minute;
}

function draftHours(hours: WeeklyInterval[]): Draft[] {
  return hours.map((hour, index) => ({
    id: String(index),
    weekday: hour.weekday,
    start: clockTime(hour.start_minute),
    end: clockTime(hour.end_minute),
  }));
}

function validateHours(draft: Draft[]): WeeklyInterval[] | null {
  const hours = draft
    .map(({ weekday, start, end }) => ({
      weekday,
      start_minute: minuteOfDay(start),
      end_minute: minuteOfDay(end),
    }))
    .sort(
      (left, right) =>
        left.weekday - right.weekday || left.start_minute - right.start_minute,
    );
  for (const [index, row] of hours.entries()) {
    if (!(row.start_minute < row.end_minute)) return null;
    const previous = hours[index - 1];
    if (
      previous?.weekday === row.weekday &&
      previous.end_minute > row.start_minute
    ) {
      return null;
    }
  }
  return hours;
}

export function WeeklyScheduleEditor({
  locale,
  workspace,
  provider,
  location,
  kind = "hours",
}: Props & { provider: string; location: string; kind?: "hours" | "breaks" }) {
  const copy = scheduleMessages[locale];
  const text = kind === "breaks" ? scheduleRulesMessages[locale].breaks : copy;
  const [snapshot, setSnapshot] = useState<WeekSnapshot | null>(null);
  const [draft, setDraft] = useState<Draft[]>([]);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [failure, setFailure] = useState<ScheduleFailure | null>(null);
  const [reload, setReload] = useState(0);
  const operation = useRef<AbortController | null>(null);
  const currentLocale = useRef(locale);

  useEffect(() => {
    currentLocale.current = locale;
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    void requestWeek(
      kind,
      currentLocale.current,
      workspace,
      provider,
      location,
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setSnapshot(result);
        setDraft(draftHours(result.hours));
        setFailure(null);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => {
      controller.abort();
      operation.current?.abort();
    };
  }, [workspace, provider, location, kind, reload]);

  function updateHours(update: (previous: Draft[]) => Draft[]) {
    setDraft(update);
    setSaved(false);
    if (failure === "invalid" || failure === "unavailable") setFailure(null);
  }

  function updateInterval(
    id: string,
    values: Partial<Pick<Draft, "start" | "end">>,
  ) {
    updateHours((previous) =>
      previous.map((hour) => (hour.id === id ? { ...hour, ...values } : hour)),
    );
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!snapshot || operation.current || failure === "stale") return;
    const hours = validateHours(draft);
    if (!hours) {
      setSaved(false);
      setFailure("invalid");
      return;
    }
    const controller = new AbortController();
    operation.current = controller;
    setBusy(true);
    setSaved(false);
    setFailure(null);
    try {
      const result = await requestWeek(
        kind,
        locale,
        workspace,
        provider,
        location,
        controller.signal,
        {
          etag: snapshot.etag,
          hours,
        },
      );
      if (controller.signal.aborted) return;
      setSnapshot(result);
      setDraft(draftHours(result.hours));
      setSaved(true);
    } catch (error) {
      if (controller.signal.aborted) return;
      const feedback = scheduleFailureFor(error);
      if (feedback === "entitlement" || feedback === "missing") {
        setSnapshot(null);
        setDraft([]);
      }
      setFailure(feedback);
    } finally {
      operation.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  function reloadHours() {
    setSnapshot(null);
    setDraft([]);
    setFailure(null);
    setSaved(false);
    setReload((version) => version + 1);
  }

  return (
    <section
      className="schedule-editor"
      aria-label={
        kind === "breaks"
          ? scheduleRulesMessages[locale].breakHeading
          : undefined
      }
    >
      {!snapshot && !failure && <p role="status">{text.loading}</p>}
      {failure && (
        <div
          className={
            failure === "stale"
              ? "profile-banner schedule-stale"
              : "profile-banner"
          }
        >
          <p role="alert">{failure === "stale" ? text.stale : copy[failure]}</p>
          {(failure === "stale" ||
            (!snapshot &&
              (failure === "unavailable" || failure === "limited"))) && (
            <button type="button" onClick={reloadHours}>
              {text.reload}
            </button>
          )}
        </div>
      )}
      {snapshot && (
        <>
          <p className="schedule-zone">
            {copy.timeZone} <bdi>{snapshot.timeZone}</bdi>
          </p>
          <form onSubmit={(event) => void submit(event)}>
            {copy.days.map((day, index) => {
              const weekday = index + 1;
              const rows = draft.filter((hour) => hour.weekday === weekday);
              return (
                <fieldset
                  className="schedule-day"
                  key={weekday}
                  disabled={busy || failure === "stale"}
                >
                  <legend>{day}</legend>
                  {!rows.length && <p>{text.closed}</p>}
                  {rows.map((hour) => (
                    <IntervalFields
                      key={hour.id}
                      hour={hour}
                      context={day}
                      locale={locale}
                      onChange={(values) => updateInterval(hour.id, values)}
                      onRemove={() =>
                        updateHours((current) =>
                          current.filter(({ id }) => id !== hour.id),
                        )
                      }
                    />
                  ))}
                  <button
                    type="button"
                    disabled={rows.length >= 8}
                    onClick={() => {
                      const id = crypto.randomUUID();
                      updateHours((current) => [
                        ...current,
                        { id, weekday, start: "", end: "" },
                      ]);
                    }}
                  >
                    {text.add}
                  </button>
                </fieldset>
              );
            })}
            <button
              className="schedule-save"
              type="submit"
              disabled={busy || failure === "stale"}
            >
              {busy ? text.saving : text.save}
            </button>
          </form>
          {saved && <p role="status">{text.saved}</p>}
        </>
      )}
    </section>
  );
}

type IntervalFieldsProps = {
  hour: Draft;
  context: string;
  locale: Locale;
  onChange: (values: Partial<Pick<Draft, "start" | "end">>) => void;
  onRemove: () => void;
};

function IntervalFields({
  hour,
  context,
  locale,
  onChange,
  onRemove,
}: IntervalFieldsProps) {
  const copy = scheduleMessages[locale];
  return (
    <div className="schedule-interval">
      <label>
        {copy.start}
        <input
          dir="ltr"
          type="time"
          required
          value={hour.start}
          onChange={(event) => onChange({ start: event.target.value })}
        />
      </label>
      <label>
        {copy.end}
        {hour.end === "24:00" ? (
          <output dir="ltr">24:00</output>
        ) : (
          <input
            dir="ltr"
            type="time"
            required
            value={hour.end}
            onChange={(event) => onChange({ end: event.target.value })}
          />
        )}
      </label>
      <label className="schedule-midnight">
        <input
          type="checkbox"
          checked={hour.end === "24:00"}
          onChange={(event) =>
            onChange({ end: event.target.checked ? "24:00" : "" })
          }
        />
        {copy.midnight}
      </label>
      <button
        type="button"
        aria-label={`${copy.remove} ${context}`}
        onClick={onRemove}
      >
        {copy.remove}
      </button>
    </div>
  );
}

type RuleProps = Props & { provider: string | null; location: string };
type DateRuleProps = RuleProps & { date: string };

function DateRuleEditor({
  locale,
  workspace,
  provider,
  location,
  date,
}: DateRuleProps) {
  const copy = scheduleRulesMessages[locale];
  const [snapshot, setSnapshot] = useState<DateRuleSnapshot | null>(null);
  const [mode, setMode] = useState<DateMode>("inherit");
  const [hours, setHours] = useState<Draft[]>([]);
  const [failure, setFailure] = useState<ScheduleFailure | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const operation = useRef<AbortController | null>(null);
  const currentLocale = useRef(locale);

  useEffect(() => {
    currentLocale.current = locale;
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    void requestDateRule(
      currentLocale.current,
      workspace,
      provider,
      location,
      date,
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setSnapshot(result);
        setMode(result.rule.mode);
        setHours(
          draftHours(
            result.rule.hours.map((hour) => ({ ...hour, weekday: 1 })),
          ),
        );
        setFailure(null);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => {
      controller.abort();
      operation.current?.abort();
    };
  }, [workspace, provider, location, date, revision]);

  function editHours(update: (current: Draft[]) => Draft[]) {
    setHours(update);
    setSaved(false);
    if (failure === "invalid") setFailure(null);
  }

  function reload() {
    setSnapshot(null);
    setFailure(null);
    setSaved(false);
    setRevision((value) => value + 1);
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!snapshot || operation.current || failure === "stale") return;
    const intervals = mode === "custom" ? validateHours(hours) : [];
    if (!intervals || (mode === "custom" && !intervals.length)) {
      setFailure("invalid");
      setSaved(false);
      return;
    }
    const controller = new AbortController();
    operation.current = controller;
    setBusy(true);
    setFailure(null);
    setSaved(false);
    try {
      const result = await requestDateRule(
        locale,
        workspace,
        provider,
        location,
        date,
        controller.signal,
        {
          etag: snapshot.etag,
          mode,
          hours: intervals.map(({ start_minute, end_minute }) => ({
            start_minute,
            end_minute,
          })),
        },
      );
      if (controller.signal.aborted) return;
      setSnapshot(result);
      setHours(
        draftHours(result.rule.hours.map((hour) => ({ ...hour, weekday: 1 }))),
      );
      setSaved(true);
    } catch (error) {
      if (controller.signal.aborted) return;
      const feedback = scheduleFailureFor(error);
      if (feedback === "missing" || feedback === "entitlement")
        setSnapshot(null);
      setFailure(feedback);
    } finally {
      operation.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const common = scheduleMessages[locale];
  const effective = snapshot?.rule.effective_hours;
  return (
    <>
      {!snapshot && !failure && <p role="status">{copy.loading}</p>}
      {failure && (
        <p
          className={
            failure === "stale"
              ? "profile-banner schedule-stale"
              : "profile-banner"
          }
          role="alert"
        >
          {common[failure]}
        </p>
      )}
      {snapshot && (
        <>
          <p className="schedule-zone">
            {common.timeZone} <bdi>{snapshot.rule.time_zone}</bdi>
          </p>
          <form onSubmit={(event) => void save(event)}>
            <fieldset
              className="schedule-day"
              disabled={busy || failure === "stale"}
            >
              <label>
                {copy.mode}
                <select
                  value={mode}
                  onChange={(event) => {
                    setMode(event.target.value as DateMode);
                    setSaved(false);
                    if (failure === "invalid") setFailure(null);
                  }}
                >
                  <option value="inherit">{copy.inherit}</option>
                  <option value="closed">{copy.closed}</option>
                  {provider && <option value="custom">{copy.custom}</option>}
                </select>
              </label>
              {mode === "custom" && (
                <>
                  {hours.map((hour) => (
                    <IntervalFields
                      key={hour.id}
                      hour={hour}
                      context={date}
                      locale={locale}
                      onChange={(values) =>
                        editHours((items) =>
                          items.map((item) =>
                            item.id === hour.id ? { ...item, ...values } : item,
                          ),
                        )
                      }
                      onRemove={() =>
                        editHours((items) =>
                          items.filter((item) => item.id !== hour.id),
                        )
                      }
                    />
                  ))}
                  <button
                    type="button"
                    disabled={hours.length >= 8}
                    onClick={() => {
                      const id = crypto.randomUUID();
                      editHours((items) => [
                        ...items,
                        { id, weekday: 1, start: "", end: "" },
                      ]);
                    }}
                  >
                    {common.add}
                  </button>
                </>
              )}
            </fieldset>
            <button
              className="schedule-save"
              type="submit"
              disabled={busy || failure === "stale"}
            >
              {busy ? copy.saving : copy.save}
            </button>
          </form>
          {saved && <p role="status">{copy.saved}</p>}
          {effective && (
            <div className="schedule-effective" aria-live="polite">
              <strong>{copy.effective}</strong>
              {effective.length ? (
                <ul>
                  {effective.map(({ start_minute, end_minute }) => (
                    <li key={start_minute}>
                      <bdi>
                        {clockTime(start_minute)}–{clockTime(end_minute)}
                      </bdi>
                    </li>
                  ))}
                </ul>
              ) : (
                <p>{common.closed}</p>
              )}
            </div>
          )}
        </>
      )}
      {(snapshot || failure === "unavailable" || failure === "limited") && (
        <button type="button" disabled={busy} onClick={reload}>
          {copy.reload}
        </button>
      )}
    </>
  );
}

export function WorkspaceScheduleRules({
  locale,
  workspace,
  provider,
  location,
}: RuleProps) {
  const copy = scheduleRulesMessages[locale];
  const [opened, setOpened] = useState(false);
  const [date, setDate] = useState("");
  const [scope, setScope] = useState<"provider" | "location">(
    provider ? "provider" : "location",
  );
  return (
    <details
      className="schedule-rules"
      onToggle={(event) => {
        if (event.currentTarget.open) setOpened(true);
      }}
    >
      <summary>{copy.heading}</summary>
      {opened && (
        <>
          {provider && (
            <WeeklyScheduleEditor
              locale={locale}
              workspace={workspace}
              provider={provider}
              location={location}
              kind="breaks"
            />
          )}
          <section className="schedule-editor" aria-label={copy.dateHeading}>
            <h3>{copy.dateHeading}</h3>
            <p>{copy.precedence}</p>
            <div className="schedule-selectors">
              <label>
                {copy.date}
                <input
                  type="date"
                  value={date}
                  min="0001-01-01"
                  max="9999-12-31"
                  onChange={(event) => setDate(event.target.value)}
                />
              </label>
              <label>
                {copy.applies}
                <select
                  value={scope}
                  onChange={(event) =>
                    setScope(
                      event.target.value === "provider"
                        ? "provider"
                        : "location",
                    )
                  }
                >
                  <option value="location">{copy.locationScope}</option>
                  {provider && (
                    <option value="provider">{copy.providerScope}</option>
                  )}
                </select>
              </label>
            </div>
            {/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(date) && (
              <DateRuleEditor
                key={date + "/" + scope}
                locale={locale}
                workspace={workspace}
                location={location}
                provider={scope === "provider" ? provider : null}
                date={date}
              />
            )}
          </section>
        </>
      )}
    </details>
  );
}
