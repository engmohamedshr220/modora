import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { dealMessages, type Locale } from "../i18n/messages";
import {
  createFollowUp,
  cursorFromFollowUpLink,
  FollowUpApiError,
  getFollowUp,
  listDealFollowUps,
  listFollowUpAssignees,
  listFollowUps,
  updateFollowUp,
  type FollowUp,
  type FollowUpAssignee,
  type FollowUpStatus,
} from "./followUpApi";

type Props = { locale: Locale; workspace: string; timeZone: string };
const denied = (error: unknown) =>
  error instanceof FollowUpApiError &&
  [
    "authentication_required",
    "permission_denied",
    "entitlement_required",
    "not_found",
  ].includes(error.code);
const sessionLost = (error: unknown) =>
  error instanceof FollowUpApiError && error.code === "authentication_required";

function localInput(iso: string, timeZone: string): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(iso));
  const values = Object.fromEntries(
    parts.map((part) => [part.type, part.value]),
  );
  return `${values.year}-${values.month}-${values.day}T${values.hour}:${values.minute}`;
}

function formatDue(iso: string, timeZone: string, locale: Locale): string {
  return new Intl.DateTimeFormat(locale === "ar" ? "ar" : "en", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone,
  }).format(new Date(iso));
}

function offsetLabel(minutes: number): string {
  const sign = minutes >= 0 ? "+" : "−";
  const absolute = Math.abs(minutes);
  return `UTC${sign}${String(Math.floor(absolute / 60)).padStart(2, "0")}:${String(absolute % 60).padStart(2, "0")}`;
}

export function DealFollowUps({
  locale,
  workspace,
  timeZone,
  canManage,
  actorMembershipId,
  dealId,
}: Props & { dealId: string; canManage: boolean; actorMembershipId?: string }) {
  const c = dealMessages[locale];
  const [rows, setRows] = useState<FollowUp[]>([]);
  const [assignees, setAssignees] = useState<FollowUpAssignee[]>([]);
  const [assigneeNext, setAssigneeNext] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [assignee, setAssignee] = useState("");
  const [dueLocal, setDueLocal] = useState("");
  const [offset, setOffset] = useState<number | null>(null);
  const [createAllowedOffsets, setCreateAllowedOffsets] = useState<number[]>(
    [],
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState<FollowUp | null>(null);
  const [detailTag, setDetailTag] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState("");
  const [editAssignee, setEditAssignee] = useState("");
  const [editDue, setEditDue] = useState("");
  const [editDueBaseline, setEditDueBaseline] = useState("");
  const [editOffset, setEditOffset] = useState<number | null>(null);
  const [editAllowedOffsets, setEditAllowedOffsets] = useState<number[]>([]);
  const [status, setStatus] = useState<FollowUpStatus>("open");
  const [cursor, setCursor] = useState<string | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const generation = useRef(0);
  const mutationGeneration = useRef(0);
  const authorityEpoch = useRef(0);
  const attempt = useRef<{ fingerprint: string; key: string } | null>(null);
  const mutationAttempt = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );
  const selectedDetailId = useRef<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  const conceal = useCallback((broadcast = false) => {
    ++generation.current;
    ++mutationGeneration.current;
    ++authorityEpoch.current;
    setBusy(false);
    controller.current?.abort();
    setRows([]);
    setAssignees([]);
    setAssigneeNext(null);
    setDetail(null);
    selectedDetailId.current = null;
    setDetailTag(null);
    setTitle("");
    setAssignee("");
    setDueLocal("");
    setEditTitle("");
    setEditAssignee("");
    setEditDue("");
    setCursor(null);
    setNext(null);
    setCreateAllowedOffsets([]);
    setEditAllowedOffsets([]);
    attempt.current = null;
    mutationAttempt.current = null;
    if (broadcast)
      window.dispatchEvent(new Event("workspace-follow-up-authority-lost"));
  }, []);

  const loadedLocale = useRef(locale);
  useEffect(() => {
    if (loadedLocale.current === locale) return;
    loadedLocale.current = locale;
    setRows([]);
    setCursor(null);
    setNext(null);
  }, [locale]);

  const load = useCallback(() => {
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    const current = ++generation.current;
    const authority = authorityEpoch.current;
    void listDealFollowUps(
      locale,
      workspace,
      dealId,
      status,
      cursor,
      request.signal,
    )
      .then((page) => {
        if (generation.current !== current) return;
        setRows((currentRows) =>
          cursor ? [...currentRows, ...page.data.results] : page.data.results,
        );
        setNext(cursorFromFollowUpLink(page.data.next));
      })
      .catch((caught: unknown) => {
        if (denied(caught) && authorityEpoch.current === authority) {
          conceal(true);
          if (sessionLost(caught))
            window.dispatchEvent(new Event("workspace-authority-lost"));
        }
        if (generation.current !== current) return;
        setError(
          caught instanceof FollowUpApiError &&
            caught.code === "permission_denied"
            ? c.denied
            : c.followUpFailed,
        );
      });
    if (canManage) {
      void listFollowUpAssignees(locale, workspace, dealId, request.signal)
        .then((members) => {
          if (generation.current !== current) return;
          setAssignees(members.data.results);
          setAssigneeNext(cursorFromFollowUpLink(members.data.next));
          if (members.data.results[0])
            setAssignee(
              (currentValue) => currentValue || members.data.results[0].id,
            );
        })
        .catch((caught: unknown) => {
          if (denied(caught) && authorityEpoch.current === authority) {
            conceal(true);
            if (sessionLost(caught))
              window.dispatchEvent(new Event("workspace-authority-lost"));
          }
          if (generation.current !== current) return;
          setAssignees([]);
          setAssigneeNext(null);
        });
    }
    return () => request.abort();
  }, [
    canManage,
    c.denied,
    c.followUpFailed,
    conceal,
    cursor,
    dealId,
    locale,
    status,
    workspace,
  ]);

  useEffect(() => {
    const lost = () => {
      conceal();
      setError(c.denied);
    };
    window.addEventListener("workspace-follow-up-authority-lost", lost);
    return () =>
      window.removeEventListener("workspace-follow-up-authority-lost", lost);
  }, [c.denied, conceal]);

  useEffect(() => {
    const cleanup = load();
    return () => cleanup?.();
  }, [load, refresh]);

  useEffect(() => {
    const changed = () => {
      setCursor(null);
      setNext(null);
      setRefresh((value) => value + 1);
    };
    window.addEventListener("follow-ups-changed", changed);
    return () => window.removeEventListener("follow-ups-changed", changed);
  }, []);

  useEffect(() => {
    const lost = () => {
      ++generation.current;
      controller.current?.abort();
      conceal();
      setError(c.denied);
    };
    window.addEventListener("workspace-authority-lost", lost);
    return () => window.removeEventListener("workspace-authority-lost", lost);
  }, [c.denied, conceal]);

  async function open(id: string) {
    const current = generation.current;
    const authority = authorityEpoch.current;
    selectedDetailId.current = id;
    const request = new AbortController();
    try {
      const result = await getFollowUp(locale, workspace, id, request.signal);
      if (generation.current !== current || selectedDetailId.current !== id)
        return;
      setDetail(result.data);
      setDetailTag(result.etag);
      setEditTitle(result.data.title);
      setEditAssignee(result.data.assignee_membership_id);
      setEditDue(localInput(result.data.due_at, timeZone));
      setEditDueBaseline(localInput(result.data.due_at, timeZone));
      setEditAllowedOffsets([]);
    } catch (caught) {
      if (sessionLost(caught)) {
        if (authorityEpoch.current === authority) conceal(true);
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      if (denied(caught)) {
        if (authorityEpoch.current === authority) conceal(true);
        return;
      }
      if (generation.current !== current) return;
      if (selectedDetailId.current !== id) return;
      setError(c.followUpFailed);
    }
  }

  async function create(event: FormEvent) {
    event.preventDefault();
    if (busy || !assignee || !dueLocal) return;
    const fingerprint = JSON.stringify([
      title.trim(),
      assignee,
      dueLocal,
      timeZone,
      offset,
    ]);
    if (attempt.current?.fingerprint !== fingerprint)
      attempt.current = { fingerprint, key: crypto.randomUUID() };
    const mutation = ++mutationGeneration.current;
    setBusy(true);
    setError("");
    try {
      await createFollowUp(
        locale,
        workspace,
        dealId,
        {
          title,
          assignee_membership_id: assignee,
          due_local: dueLocal,
          time_zone: timeZone,
          ...(offset === null ? {} : { utc_offset_minutes: offset }),
        },
        attempt.current.key,
        new AbortController().signal,
      );
      if (mutationGeneration.current !== mutation) return;
      attempt.current = null;
      setTitle("");
      setDueLocal("");
      setOffset(null);
      setCreateAllowedOffsets([]);
      window.dispatchEvent(new Event("follow-ups-changed"));
      window.dispatchEvent(new Event("deals-changed"));
    } catch (caught) {
      if (mutationGeneration.current !== mutation) return;
      if (denied(caught)) {
        conceal(true);
      }
      if (sessionLost(caught))
        window.dispatchEvent(new Event("workspace-authority-lost"));
      if (
        caught instanceof FollowUpApiError &&
        caught.code === "ambiguous_local_time"
      ) {
        setCreateAllowedOffsets(caught.allowedOffsets);
        setOffset(null);
        setError(c.followUpAmbiguous);
      } else if (
        caught instanceof FollowUpApiError &&
        caught.code === "nonexistent_local_time"
      ) {
        setError(c.followUpNonexistent);
      } else if (
        caught instanceof FollowUpApiError &&
        caught.code === "workspace_time_zone_changed"
      ) {
        setError(c.followUpTimezoneChanged);
      } else setError(c.followUpFailed);
    } finally {
      if (mutationGeneration.current === mutation) setBusy(false);
    }
  }

  async function loadMoreAssignees() {
    if (!assigneeNext || busy) return;
    const current = generation.current;
    const authority = authorityEpoch.current;
    try {
      const members = await listFollowUpAssignees(
        locale,
        workspace,
        dealId,
        new AbortController().signal,
        assigneeNext,
      );
      if (generation.current !== current) return;
      setAssignees((previous) => {
        const existing = new Set(previous.map((member) => member.id));
        return [
          ...previous,
          ...members.data.results.filter((member) => !existing.has(member.id)),
        ];
      });
      setAssigneeNext(cursorFromFollowUpLink(members.data.next));
    } catch (caught) {
      if (denied(caught) && authorityEpoch.current === authority) {
        conceal(true);
        if (sessionLost(caught))
          window.dispatchEvent(new Event("workspace-authority-lost"));
      }
      if (generation.current !== current) return;
      setError(c.followUpFailed);
    }
  }

  async function resolve(nextStatus: "completed" | "cancelled") {
    if (!detail || !detailTag || busy) return;
    const mutation = ++mutationGeneration.current;
    const body = { status: nextStatus };
    const fingerprint = JSON.stringify([detail.id, detailTag, body]);
    if (mutationAttempt.current?.fingerprint !== fingerprint)
      mutationAttempt.current = { fingerprint, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      const result = await updateFollowUp(
        locale,
        workspace,
        detail.id,
        body,
        detailTag,
        mutationAttempt.current.key,
        new AbortController().signal,
      );
      if (mutationGeneration.current !== mutation) return;
      if (selectedDetailId.current === result.data.id) {
        setDetail(result.data);
        setDetailTag(result.etag);
      }
      mutationAttempt.current = null;
      setRows((current) =>
        status === nextStatus
          ? current.map((row) =>
              row.id === result.data.id ? result.data : row,
            )
          : current.filter((row) => row.id !== result.data.id),
      );
      window.dispatchEvent(new Event("follow-ups-changed"));
      window.dispatchEvent(new Event("deals-changed"));
    } catch (caught) {
      if (mutationGeneration.current !== mutation) return;
      if (denied(caught)) {
        conceal(true);
      }
      if (sessionLost(caught))
        window.dispatchEvent(new Event("workspace-authority-lost"));
      setError(
        caught instanceof FollowUpApiError &&
          caught.code === "precondition_failed"
          ? c.stale
          : c.followUpFailed,
      );
      if (
        caught instanceof FollowUpApiError &&
        caught.status >= 400 &&
        caught.status < 500
      )
        mutationAttempt.current = null;
    } finally {
      if (mutationGeneration.current === mutation) setBusy(false);
    }
  }

  async function saveDetail() {
    if (!detail || !detailTag || busy) return;
    const mutation = ++mutationGeneration.current;
    const body: Parameters<typeof updateFollowUp>[3] = {};
    if (editTitle !== detail.title) body.title = editTitle;
    if (editAssignee !== detail.assignee_membership_id)
      body.assignee_membership_id = editAssignee;
    if (editDue !== editDueBaseline) {
      body.due_local = editDue;
      body.time_zone = timeZone;
      if (editOffset !== null) body.utc_offset_minutes = editOffset;
    }
    if (Object.keys(body).length === 0) return;
    const fingerprint = JSON.stringify([detail.id, detailTag, body]);
    if (mutationAttempt.current?.fingerprint !== fingerprint)
      mutationAttempt.current = { fingerprint, key: crypto.randomUUID() };
    setBusy(true);
    setError("");
    try {
      const result = await updateFollowUp(
        locale,
        workspace,
        detail.id,
        body,
        detailTag,
        mutationAttempt.current.key,
        new AbortController().signal,
      );
      if (mutationGeneration.current !== mutation) return;
      if (selectedDetailId.current === result.data.id) {
        setDetail(result.data);
        setDetailTag(result.etag);
      }
      mutationAttempt.current = null;
      if (selectedDetailId.current === result.data.id) {
        const nextDueLocal = localInput(result.data.due_at, timeZone);
        setEditDueBaseline(nextDueLocal);
        setEditDue(nextDueLocal);
      }
      setRows((current) =>
        current.map((row) => (row.id === result.data.id ? result.data : row)),
      );
      setEditOffset(null);
      setEditAllowedOffsets([]);
      window.dispatchEvent(new Event("follow-ups-changed"));
      window.dispatchEvent(new Event("deals-changed"));
    } catch (caught) {
      if (mutationGeneration.current !== mutation) return;
      if (denied(caught)) {
        conceal(true);
      }
      if (sessionLost(caught))
        window.dispatchEvent(new Event("workspace-authority-lost"));
      if (
        caught instanceof FollowUpApiError &&
        caught.code === "ambiguous_local_time"
      ) {
        setEditAllowedOffsets(caught.allowedOffsets);
        setError(c.followUpAmbiguous);
      } else if (
        caught instanceof FollowUpApiError &&
        caught.code === "nonexistent_local_time"
      ) {
        setError(c.followUpNonexistent);
      } else if (
        caught instanceof FollowUpApiError &&
        caught.code === "workspace_time_zone_changed"
      ) {
        setError(c.followUpTimezoneChanged);
      } else {
        setError(
          caught instanceof FollowUpApiError &&
            caught.code === "precondition_failed"
            ? c.stale
            : c.followUpFailed,
        );
      }
      if (
        caught instanceof FollowUpApiError &&
        caught.status >= 400 &&
        caught.status < 500
      )
        mutationAttempt.current = null;
    } finally {
      if (mutationGeneration.current === mutation) setBusy(false);
    }
  }

  return (
    <section
      className="workspace-follow-ups"
      aria-labelledby={`follow-ups-${dealId}`}
    >
      <div className="workspace-follow-ups-heading">
        <h4 id={`follow-ups-${dealId}`}>{c.followUps}</h4>
      </div>
      <label>
        {c.followUpStatus}
        <select
          value={status}
          onChange={(event) => {
            setRows([]);
            setCursor(null);
            setNext(null);
            setStatus(event.target.value as FollowUpStatus);
          }}
        >
          {(["open", "completed", "cancelled"] as const).map((value) => (
            <option key={value} value={value}>
              {c.followUpStatuses[value]}
            </option>
          ))}
        </select>
      </label>
      {rows.length === 0 ? (
        <p className="workspace-follow-ups-empty">{c.followUpEmpty}</p>
      ) : (
        <ul className="workspace-follow-ups-list">
          {rows.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                className="workspace-follow-up-open"
                onClick={() => void open(row.id)}
              >
                <span>{row.title}</span>
                <time dateTime={row.due_at}>
                  {formatDue(row.due_at, timeZone, locale)}
                </time>
                {row.is_overdue && <strong>{c.followUpOverdue}</strong>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {next && (
        <button type="button" onClick={() => setCursor(next)}>
          {c.followUpNext}
        </button>
      )}
      {canManage && (
        <form
          className="workspace-follow-up-form"
          onSubmit={(event) => void create(event)}
        >
          <label>
            {c.followUpTitle}
            <input
              required
              maxLength={160}
              value={title}
              onChange={(event) => setTitle(event.target.value)}
            />
          </label>
          <label>
            {c.followUpAssignee}
            <select
              required
              value={assignee}
              onChange={(event) => setAssignee(event.target.value)}
            >
              <option value="">{c.followUpSelectAssignee}</option>
              {assignees.map((member) => (
                <option key={member.id} value={member.id}>
                  {member.label}
                </option>
              ))}
            </select>
          </label>
          {assigneeNext && (
            <button type="button" onClick={() => void loadMoreAssignees()}>
              {c.followUpNext}
            </button>
          )}
          <label>
            {c.followUpDue}
            <input
              required
              type="datetime-local"
              value={dueLocal}
              onChange={(event) => {
                setDueLocal(event.target.value);
                setOffset(null);
                setCreateAllowedOffsets([]);
              }}
            />
          </label>
          <p className="workspace-follow-up-zone">
            {c.followUpWorkspaceTime}: {timeZone}
          </p>
          {createAllowedOffsets.length > 0 && (
            <label>
              {c.followUpOffset}
              <select
                required
                value={offset ?? ""}
                onChange={(event) => setOffset(Number(event.target.value))}
              >
                <option value="">{c.followUpChooseOffset}</option>
                {createAllowedOffsets.map((value) => (
                  <option key={value} value={value}>
                    {offsetLabel(value)}
                  </option>
                ))}
              </select>
            </label>
          )}
          <button type="submit" disabled={busy || !assignees.length}>
            {busy ? c.followUpSaving : c.followUpCreate}
          </button>
          {error && <p role="alert">{error}</p>}
        </form>
      )}
      {detail && (
        <div
          className="workspace-follow-up-detail"
          role="dialog"
          aria-label={c.followUpDetail}
        >
          <div className="workspace-follow-ups-heading">
            <h5>{detail.title}</h5>
            <button
              type="button"
              onClick={() => {
                setDetail(null);
                setDetailTag(null);
                selectedDetailId.current = null;
              }}
            >
              {c.close}
            </button>
          </div>
          <p>
            {c.followUpAssignee}:{" "}
            {detail.assignee_available
              ? detail.assignee_label
              : c.followUpUnavailable}
          </p>
          <p>
            {c.followUpDue}: {formatDue(detail.due_at, timeZone, locale)}
            {detail.is_overdue ? ` · ${c.followUpOverdue}` : ""}
          </p>
          <p>
            {c.followUpStatus}: {c.followUpStatuses[detail.status]}
          </p>
          {(detail.resolved_at ??
            (detail.status === "open" ? null : detail.updated_at)) && (
            <p>
              {c.followUpResolvedAt}:{" "}
              {formatDue(
                detail.resolved_at ?? detail.updated_at,
                timeZone,
                locale,
              )}
            </p>
          )}
          {canManage && detail.status === "open" && (
            <div className="workspace-follow-up-form">
              <label>
                {c.followUpTitle}
                <input
                  maxLength={160}
                  value={editTitle}
                  onChange={(event) => setEditTitle(event.target.value)}
                />
              </label>
              <label>
                {c.followUpAssignee}
                <select
                  value={editAssignee}
                  onChange={(event) => setEditAssignee(event.target.value)}
                >
                  {assignees.map((member) => (
                    <option key={member.id} value={member.id}>
                      {member.label}
                    </option>
                  ))}
                  {!detail.assignee_available && (
                    <option value={detail.assignee_membership_id}>
                      {c.followUpUnavailable}
                    </option>
                  )}
                </select>
              </label>
              <label>
                {c.followUpDue}
                <input
                  type="datetime-local"
                  value={editDue}
                  onChange={(event) => {
                    setEditDue(event.target.value);
                    setEditOffset(null);
                    setEditAllowedOffsets([]);
                  }}
                />
              </label>
              {editAllowedOffsets.length > 0 && (
                <label>
                  {c.followUpOffset}
                  <select
                    value={editOffset ?? ""}
                    onChange={(event) =>
                      setEditOffset(Number(event.target.value))
                    }
                  >
                    <option value="">{c.followUpChooseOffset}</option>
                    {editAllowedOffsets.map((value) => (
                      <option key={value} value={value}>
                        {offsetLabel(value)}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <button
                type="button"
                disabled={busy}
                onClick={() => void saveDetail()}
              >
                {c.followUpSave}
              </button>
            </div>
          )}
          {detail.status === "open" &&
            (canManage ||
              detail.assignee_membership_id === actorMembershipId) && (
              <div className="workspace-follow-ups-actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void resolve("completed")}
                >
                  {c.followUpComplete}
                </button>
                {canManage && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void resolve("cancelled")}
                  >
                    {c.followUpCancel}
                  </button>
                )}
              </div>
            )}
        </div>
      )}
    </section>
  );
}

export function WorkspaceFollowUps({
  locale,
  workspace,
  timeZone,
  canManage,
  actorMembershipId,
}: Props & { canManage: boolean; actorMembershipId?: string }) {
  const c = dealMessages[locale];
  const [status, setStatus] = useState<FollowUpStatus>("open");
  const [assignedToMe, setAssignedToMe] = useState(!canManage);
  const [dealId, setDealId] = useState("");
  const [cursor, setCursor] = useState<string | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [rows, setRows] = useState<FollowUp[]>([]);
  const [detail, setDetail] = useState<FollowUp | null>(null);
  const [detailTag, setDetailTag] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const generation = useRef(0);
  const mutationGeneration = useRef(0);
  const authorityEpoch = useRef(0);
  const controller = useRef<AbortController | null>(null);
  const selectedDetailId = useRef<string | null>(null);
  const mutationAttempt = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  const conceal = useCallback((broadcast = false) => {
    ++generation.current;
    ++mutationGeneration.current;
    ++authorityEpoch.current;
    setBusy(false);
    controller.current?.abort();
    setRows([]);
    setDetail(null);
    selectedDetailId.current = null;
    setDetailTag(null);
    setCursor(null);
    setNext(null);
    mutationAttempt.current = null;
    if (broadcast)
      window.dispatchEvent(new Event("workspace-follow-up-authority-lost"));
  }, []);

  const loadedLocale = useRef(locale);
  useEffect(() => {
    if (loadedLocale.current === locale) return;
    loadedLocale.current = locale;
    setRows([]);
    setCursor(null);
    setNext(null);
  }, [locale]);

  const load = useCallback(() => {
    controller.current?.abort();
    const request = new AbortController();
    controller.current = request;
    const current = ++generation.current;
    const authority = authorityEpoch.current;
    void listFollowUps(
      locale,
      workspace,
      { status, assignedToMe, dealId: dealId || undefined, cursor },
      request.signal,
    )
      .then((result) => {
        if (generation.current !== current) return;
        setRows((currentRows) =>
          cursor
            ? [...currentRows, ...result.data.results]
            : result.data.results,
        );
        setNext(cursorFromFollowUpLink(result.data.next));
      })
      .catch((caught: unknown) => {
        if (denied(caught) && authorityEpoch.current === authority) {
          conceal(true);
          if (sessionLost(caught))
            window.dispatchEvent(new Event("workspace-authority-lost"));
        }
        if (generation.current !== current) return;
        setRows([]);
        setError(
          caught instanceof FollowUpApiError &&
            caught.code === "permission_denied"
            ? c.denied
            : c.followUpFailed,
        );
      });
    return () => request.abort();
  }, [
    assignedToMe,
    c.denied,
    c.followUpFailed,
    conceal,
    cursor,
    dealId,
    locale,
    status,
    workspace,
  ]);

  useEffect(() => {
    const cleanup = load();
    return () => cleanup();
  }, [load, refresh]);
  useEffect(() => {
    const changed = () => {
      setCursor(null);
      setNext(null);
      setRows([]);
      setRefresh((value) => value + 1);
    };
    window.addEventListener("follow-ups-changed", changed);
    return () => window.removeEventListener("follow-ups-changed", changed);
  }, []);
  useEffect(() => {
    const lost = () => {
      conceal();
      setError(c.denied);
    };
    window.addEventListener("workspace-follow-up-authority-lost", lost);
    return () =>
      window.removeEventListener("workspace-follow-up-authority-lost", lost);
  }, [c.denied, conceal]);
  useEffect(() => {
    const lost = () => {
      conceal();
      setError(c.denied);
    };
    window.addEventListener("workspace-authority-lost", lost);
    return () => window.removeEventListener("workspace-authority-lost", lost);
  }, [c.denied, conceal]);

  async function open(id: string) {
    const current = generation.current;
    const authority = authorityEpoch.current;
    selectedDetailId.current = id;
    const result = await getFollowUp(
      locale,
      workspace,
      id,
      new AbortController().signal,
    ).catch((caught: unknown) => {
      if (sessionLost(caught)) {
        if (authorityEpoch.current === authority) conceal(true);
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return null;
      }
      if (denied(caught)) {
        if (authorityEpoch.current === authority) conceal(true);
        return null;
      }
      if (generation.current !== current || selectedDetailId.current !== id)
        return null;
      setError(c.followUpFailed);
      return null;
    });
    if (
      result &&
      generation.current === current &&
      selectedDetailId.current === id
    ) {
      setDetail(result.data);
      setDetailTag(result.etag);
    }
  }

  async function resolve(nextStatus: "completed" | "cancelled") {
    if (!detail || !detailTag || busy) return;
    const mutation = ++mutationGeneration.current;
    const body = { status: nextStatus };
    const fingerprint = JSON.stringify([detail.id, detailTag, body]);
    if (mutationAttempt.current?.fingerprint !== fingerprint)
      mutationAttempt.current = { fingerprint, key: crypto.randomUUID() };
    setBusy(true);
    try {
      const result = await updateFollowUp(
        locale,
        workspace,
        detail.id,
        body,
        detailTag,
        mutationAttempt.current.key,
        new AbortController().signal,
      );
      if (mutationGeneration.current !== mutation) return;
      if (selectedDetailId.current === result.data.id) {
        setDetail(result.data);
        setDetailTag(result.etag);
      }
      mutationAttempt.current = null;
      setRows((current) =>
        status === nextStatus
          ? current.map((row) =>
              row.id === result.data.id ? result.data : row,
            )
          : current.filter((row) => row.id !== result.data.id),
      );
      window.dispatchEvent(new Event("follow-ups-changed"));
      window.dispatchEvent(new Event("deals-changed"));
    } catch (caught) {
      if (mutationGeneration.current !== mutation) return;
      if (denied(caught)) {
        conceal(true);
      }
      if (sessionLost(caught))
        window.dispatchEvent(new Event("workspace-authority-lost"));
      setError(
        caught instanceof FollowUpApiError &&
          caught.code === "precondition_failed"
          ? c.stale
          : c.followUpFailed,
      );
      if (
        caught instanceof FollowUpApiError &&
        caught.status >= 400 &&
        caught.status < 500
      )
        mutationAttempt.current = null;
    } finally {
      if (mutationGeneration.current === mutation) setBusy(false);
    }
  }

  return (
    <section
      className="workspace-follow-ups"
      aria-labelledby="workspace-follow-ups-heading"
    >
      <div className="workspace-follow-ups-heading">
        <h2 id="workspace-follow-ups-heading">{c.followUps}</h2>
      </div>
      <div className="workspace-follow-up-filters">
        <label>
          {c.followUpStatus}
          <select
            value={status}
            onChange={(event) => {
              setNext(null);
              setCursor(null);
              setStatus(event.target.value as FollowUpStatus);
            }}
          >
            {(["open", "completed", "cancelled"] as const).map((value) => (
              <option key={value} value={value}>
                {c.followUpStatuses[value]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {c.followUpDealFilter}
          <input
            value={dealId}
            onChange={(event) => {
              setNext(null);
              setCursor(null);
              setDealId(event.target.value);
            }}
          />
        </label>
        <label className="workspace-follow-up-check">
          <input
            type="checkbox"
            checked={assignedToMe}
            onChange={(event) => {
              setNext(null);
              setCursor(null);
              setAssignedToMe(event.target.checked);
            }}
          />
          {c.followUpAssignedToMe}
        </label>
      </div>
      {error && <p role="alert">{error}</p>}
      {rows.length === 0 && !error ? (
        <p className="workspace-follow-ups-empty">{c.followUpEmpty}</p>
      ) : (
        <ul className="workspace-follow-ups-list">
          {rows.map((row) => (
            <li key={row.id}>
              <button
                type="button"
                className="workspace-follow-up-open"
                onClick={() => void open(row.id)}
              >
                <span>{row.title}</span>
                <span>{row.assignee_label}</span>
                <time dateTime={row.due_at}>
                  {formatDue(row.due_at, timeZone, locale)}
                </time>
                {row.is_overdue && <strong>{c.followUpOverdue}</strong>}
              </button>
            </li>
          ))}
        </ul>
      )}
      {next && (
        <button type="button" onClick={() => setCursor(next)}>
          {c.followUpNext}
        </button>
      )}
      {detail && (
        <div
          className="workspace-follow-up-detail"
          role="dialog"
          aria-label={c.followUpDetail}
        >
          <div className="workspace-follow-ups-heading">
            <h3>{detail.title}</h3>
            <button
              type="button"
              onClick={() => {
                setDetail(null);
                setDetailTag(null);
                selectedDetailId.current = null;
              }}
            >
              {c.close}
            </button>
          </div>
          <p>
            {c.followUpAssignee}:{" "}
            {detail.assignee_available
              ? detail.assignee_label
              : c.followUpUnavailable}
          </p>
          <p>
            {c.followUpDue}: {formatDue(detail.due_at, timeZone, locale)}
            {detail.is_overdue ? ` · ${c.followUpOverdue}` : ""}
          </p>
          <p>
            {c.followUpStatus}: {c.followUpStatuses[detail.status]}
          </p>
          {(detail.resolved_at ??
            (detail.status === "open" ? null : detail.updated_at)) && (
            <p>
              {c.followUpResolvedAt}:{" "}
              {formatDue(
                detail.resolved_at ?? detail.updated_at,
                timeZone,
                locale,
              )}
            </p>
          )}
          {detail.status === "open" &&
            (canManage ||
              detail.assignee_membership_id === actorMembershipId) && (
              <div className="workspace-follow-ups-actions">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void resolve("completed")}
                >
                  {c.followUpComplete}
                </button>
                {canManage && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void resolve("cancelled")}
                  >
                    {c.followUpCancel}
                  </button>
                )}
              </div>
            )}
        </div>
      )}
    </section>
  );
}
