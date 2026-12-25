import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { appointmentPolicyMessages, type Locale } from "../i18n/messages";
import { listServices, type ServicePage } from "./catalogApi";
import { scheduleFailureFor, type ScheduleFailure } from "./scheduleApi";
import {
  bookingPolicy,
  serviceBuffers,
  type BufferValues,
  type PolicyValues,
} from "./appointmentPolicyApi";

type Props = { locale: Locale; workspace: string };
type Copy = (typeof appointmentPolicyMessages)[Locale];
type Snapshot<T> = { snapshot: T; etag: string };
type RequestPolicy<T, Payload> = (
  locale: Locale,
  workspace: string,
  signal: AbortSignal,
  edit?: { etag: string; body: Payload },
) => Promise<Snapshot<T>>;

function usePolicyEditor<T, Payload>(
  { locale, workspace }: Props,
  request: RequestPolicy<T, Payload>,
) {
  const [resource, setResource] = useState<Snapshot<T> | null>(null);
  const [draft, setDraft] = useState<T | null>(null);
  const [failure, setFailure] = useState<ScheduleFailure | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [revision, setRevision] = useState(0);
  const pending = useRef<AbortController | null>(null);
  const currentLocale = useRef(locale);

  useEffect(() => {
    currentLocale.current = locale;
  }, [locale]);

  useEffect(() => {
    const controller = new AbortController();
    request(currentLocale.current, workspace, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setResource(result);
        setDraft(result.snapshot);
        setFailure(null);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => {
      controller.abort();
      pending.current?.abort();
      pending.current = null;
    };
  }, [workspace, request, revision]);

  function reload() {
    setDraft(null);
    setResource(null);
    setFailure(null);
    setSaved(false);
    setRevision((value) => value + 1);
  }

  function change(next: T) {
    setDraft(next);
    if (failure === "invalid") setFailure(null);
    setSaved(false);
  }

  async function save(body: Payload) {
    if (!resource || pending.current || failure === "stale") return;
    const controller = new AbortController();
    pending.current = controller;
    setSaving(true);
    setSaved(false);
    setFailure(null);
    try {
      const result = await request(locale, workspace, controller.signal, {
        etag: resource.etag,
        body,
      });
      if (controller.signal.aborted) return;
      setResource(result);
      setDraft(result.snapshot);
      setSaved(true);
    } catch (error) {
      if (controller.signal.aborted) return;
      const feedback = scheduleFailureFor(error);
      if (feedback === "missing" || feedback === "entitlement") setDraft(null);
      setFailure(feedback);
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setSaving(false);
      }
    }
  }
  return { draft, failure, saving, saved, reload, change, save };
}

function Feedback({
  copy,
  failure,
  loading,
  saved,
  reload,
}: {
  copy: Copy;
  failure: ScheduleFailure | null;
  loading: boolean;
  saved: boolean;
  reload: () => void;
}) {
  return (
    <>
      {loading && !failure && <p role="status">{copy.loading}</p>}
      {failure && (
        <div
          className={
            failure === "stale"
              ? "profile-banner schedule-stale"
              : "profile-banner"
          }
        >
          <p role="alert">{copy[failure]}</p>
          {failure !== "invalid" && failure !== "entitlement" && (
            <button type="button" onClick={reload}>
              {copy.reload}
            </button>
          )}
        </div>
      )}
      {saved && <p role="status">{copy.saved}</p>}
    </>
  );
}

function MinutesField({
  label,
  value,
  min = 0,
  max,
  required,
  change,
}: {
  label: string;
  value: number | null;
  min?: number;
  max: number;
  required?: boolean;
  change: (value: number | null) => void;
}) {
  return (
    <label>
      {label}
      <input
        type="number"
        inputMode="numeric"
        dir="ltr"
        min={min}
        max={max}
        step={1}
        required={required}
        value={value ?? ""}
        onChange={(event) =>
          change(event.target.value === "" ? null : event.target.valueAsNumber)
        }
      />
    </label>
  );
}

function WorkspacePolicy(props: Props) {
  const copy = appointmentPolicyMessages[props.locale];
  const editor = usePolicyEditor(props, bookingPolicy);
  const draft = editor.draft;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    const body: PolicyValues = {
      buffer_before_minutes: draft.buffer_before_minutes,
      buffer_after_minutes: draft.buffer_after_minutes,
      public_booking_enabled: draft.public_booking_enabled,
      approval_required: draft.approval_required,
      approval_timeout_minutes: draft.approval_timeout_minutes,
      public_change_cutoff_minutes: draft.public_change_cutoff_minutes,
    };
    void editor.save(body);
  }

  return (
    <section aria-label={copy.workspaceHeading} className="schedule-editor">
      <h3>{copy.workspaceHeading}</h3>
      <Feedback
        copy={copy}
        loading={!draft}
        failure={editor.failure}
        saved={editor.saved}
        reload={editor.reload}
      />
      {draft && (
        <form onSubmit={submit}>
          <fieldset
            className="schedule-day"
            disabled={editor.saving || editor.failure === "stale"}
          >
            <div className="schedule-selectors">
              <MinutesField
                label={copy.before}
                max={1440}
                value={draft.buffer_before_minutes}
                required
                change={(value) =>
                  editor.change({ ...draft, buffer_before_minutes: value ?? 0 })
                }
              />
              <MinutesField
                label={copy.after}
                max={1440}
                value={draft.buffer_after_minutes}
                required
                change={(value) =>
                  editor.change({ ...draft, buffer_after_minutes: value ?? 0 })
                }
              />
            </div>
            <label>
              <input
                type="checkbox"
                checked={draft.public_booking_enabled}
                onChange={(event) =>
                  editor.change({
                    ...draft,
                    public_booking_enabled: event.target.checked,
                  })
                }
              />
              {copy.enable}
            </label>
            <label>
              <input
                type="checkbox"
                checked={draft.approval_required}
                onChange={(event) =>
                  editor.change({
                    ...draft,
                    approval_required: event.target.checked,
                  })
                }
              />
              {copy.approval}
            </label>
            <div className="schedule-selectors">
              <MinutesField
                label={copy.deadline}
                min={1}
                max={10080}
                value={draft.approval_timeout_minutes}
                required={
                  draft.public_booking_enabled && draft.approval_required
                }
                change={(value) =>
                  editor.change({ ...draft, approval_timeout_minutes: value })
                }
              />
              <MinutesField
                label={copy.cutoff}
                max={10080}
                value={draft.public_change_cutoff_minutes}
                required={draft.public_booking_enabled}
                change={(value) =>
                  editor.change({
                    ...draft,
                    public_change_cutoff_minutes: value,
                  })
                }
              />
            </div>
          </fieldset>
          <button
            className="schedule-save"
            disabled={editor.saving || editor.failure === "stale"}
          >
            {copy.savePolicy}
          </button>
        </form>
      )}
    </section>
  );
}

function ServiceBufferEditor({
  serviceId,
  ...props
}: Props & { serviceId: string }) {
  const copy = appointmentPolicyMessages[props.locale];
  const request = useCallback(
    (
      locale: Locale,
      workspace: string,
      signal: AbortSignal,
      edit?: { etag: string; body: BufferValues },
    ) => serviceBuffers(locale, workspace, serviceId, signal, edit),
    [serviceId],
  );
  const editor = usePolicyEditor(props, request);
  const draft = editor.draft;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (!draft) return;
    void editor.save({
      buffer_before_minutes: draft.buffer_before_minutes,
      buffer_after_minutes: draft.buffer_after_minutes,
    });
  }

  const inherited = draft?.buffer_before_minutes === null;
  return (
    <>
      <Feedback
        copy={copy}
        loading={!draft}
        failure={editor.failure}
        saved={editor.saved}
        reload={editor.reload}
      />
      {draft && (
        <form onSubmit={submit}>
          <fieldset
            className="schedule-day"
            disabled={editor.saving || editor.failure === "stale"}
          >
            <label>
              <input
                type="checkbox"
                checked={inherited}
                onChange={(event) =>
                  editor.change({
                    ...draft,
                    buffer_before_minutes: event.target.checked
                      ? null
                      : draft.effective_buffer_before_minutes,
                    buffer_after_minutes: event.target.checked
                      ? null
                      : draft.effective_buffer_after_minutes,
                  })
                }
              />
              {copy.inherit}
            </label>
            {inherited ? (
              <p>
                {copy.effective}{" "}
                <bdi>
                  {draft.effective_buffer_before_minutes} /{" "}
                  {draft.effective_buffer_after_minutes}
                </bdi>
              </p>
            ) : (
              <div className="schedule-selectors">
                <MinutesField
                  label={copy.before}
                  max={1440}
                  value={draft.buffer_before_minutes}
                  required
                  change={(value) =>
                    editor.change({
                      ...draft,
                      buffer_before_minutes: value ?? 0,
                    })
                  }
                />
                <MinutesField
                  label={copy.after}
                  max={1440}
                  value={draft.buffer_after_minutes}
                  required
                  change={(value) =>
                    editor.change({
                      ...draft,
                      buffer_after_minutes: value ?? 0,
                    })
                  }
                />
              </div>
            )}
          </fieldset>
          <button
            className="schedule-save"
            disabled={editor.saving || editor.failure === "stale"}
          >
            {copy.saveBuffers}
          </button>
        </form>
      )}
    </>
  );
}

function ServicePolicies(props: Props) {
  const { locale, workspace } = props;
  const copy = appointmentPolicyMessages[locale];
  const [page, setPage] = useState<ServicePage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [serviceId, setServiceId] = useState("");
  const [failure, setFailure] = useState<ScheduleFailure | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    listServices(
      locale,
      workspace,
      { cursor, bookingModel: "appointment", isActive: true },
      controller.signal,
    )
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setFailure(null);
      })
      .catch((error: unknown) => {
        if (!controller.signal.aborted) setFailure(scheduleFailureFor(error));
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, revision]);

  function changePage(next: string | null) {
    setCursor(next);
    setServiceId("");
    setPage(null);
  }

  return (
    <section aria-label={copy.serviceHeading} className="schedule-editor">
      <h3>{copy.serviceHeading}</h3>
      <Feedback
        copy={copy}
        loading={!page}
        failure={failure}
        saved={false}
        reload={() => setRevision((value) => value + 1)}
      />
      {page && (
        <>
          <label>
            {copy.service}
            <select
              value={serviceId}
              onChange={(event) => setServiceId(event.target.value)}
            >
              <option value="">{copy.selectService}</option>
              {page.results.map((row) => (
                <option key={row.id} value={row.id}>
                  {row.name[locale] || row.name.en || row.name.ar}
                </option>
              ))}
            </select>
          </label>
          <div className="schedule-selectors">
            {page.previous && (
              <button type="button" onClick={() => changePage(page.previous)}>
                {copy.previous}
              </button>
            )}
            {page.next && (
              <button type="button" onClick={() => changePage(page.next)}>
                {copy.next}
              </button>
            )}
          </div>
          {!page.results.length && <p>{copy.empty}</p>}
          {serviceId && (
            <ServiceBufferEditor
              key={serviceId}
              serviceId={serviceId}
              {...props}
            />
          )}
        </>
      )}
    </section>
  );
}

export function WorkspaceAppointmentPolicy(props: Props) {
  const [opened, setOpened] = useState(false);
  return (
    <section className="workspace-appointment-policy">
      <details
        onToggle={(event) => {
          if (event.currentTarget.open) setOpened(true);
        }}
      >
        <summary>{appointmentPolicyMessages[props.locale].heading}</summary>
        {opened && (
          <>
            <WorkspacePolicy {...props} />
            <ServicePolicies {...props} />
          </>
        )}
      </details>
    </section>
  );
}
