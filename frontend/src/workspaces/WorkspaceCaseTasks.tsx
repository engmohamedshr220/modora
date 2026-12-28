import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { legalTasksMessages, type Locale } from "../i18n/messages";
import {
  CASE_TASK_PRIORITIES,
  CASE_TASK_STATUSES,
  createCaseTask,
  getCaseTask,
  LegalTasksApiError,
  listCaseTasks,
  listDeadlineQueue,
  transitionCaseTask,
  type CaseTask,
  type CaseTaskCreatePayload,
  type CaseTaskPriority,
  type CaseTaskStatus,
  type CaseTaskTransitionAction,
} from "./legalTasksApi";
import type { Membership } from "./staffApi";

function formatDateTime(value: string | null, locale: Locale): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" },
  ).format(parsed);
}

function isTaskOverdue(task: CaseTask): boolean {
  if (task.status !== "todo" && task.status !== "in_progress") return false;
  if (!task.due_at) return false;
  return Date.parse(task.due_at) < Date.now();
}

function toUtcIso(localDateTimeInput: string): string | null {
  const trimmed = localDateTimeInput.trim();
  if (!trimmed) return null;
  if (trimmed.endsWith("Z")) return trimmed;
  const parsed = new Date(`${trimmed}:00Z`);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString();
}

function mapTaskError(
  error: unknown,
  copy: (typeof legalTasksMessages)["en"] | (typeof legalTasksMessages)["ar"],
): string {
  if (error instanceof LegalTasksApiError) {
    if (error.code === "permission_denied") return copy.errors.denied;
    if (
      error.code === "precondition_failed" ||
      error.code === "precondition_required" ||
      error.code === "stale_version"
    )
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "validation_error") return copy.errors.validation;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
  }
  return copy.errors.failed;
}

export function WorkspaceCaseTasks({
  locale,
  workspace,
  caseId,
  caseArchived = false,
  canWrite = true,
  members = [],
}: {
  locale: Locale;
  workspace: string;
  caseId?: string;
  caseArchived?: boolean;
  canWrite?: boolean;
  members?: Membership[];
}) {
  const copy = legalTasksMessages[locale];
  const isQueueMode = !caseId;
  const [tasks, setTasks] = useState<CaseTask[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterStatus, setFilterStatus] = useState<"" | CaseTaskStatus>("");
  const [filterPriority, setFilterPriority] = useState<"" | CaseTaskPriority>(
    "",
  );
  const [filterAssignedToMe, setFilterAssignedToMe] = useState(false);
  const [filterOverdue, setFilterOverdue] = useState(false);

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Create form (case-scoped only)
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [priority, setPriority] = useState<CaseTaskPriority>("normal");
  const [dueAtInput, setDueAtInput] = useState("");
  const [assigneeId, setAssigneeId] = useState("");
  const [pendingCreate, setPendingCreate] = useState<{
    payload: CaseTaskCreatePayload;
    key: string;
  } | null>(null);

  // Transition dialog
  const [actionTarget, setActionTarget] = useState<{
    task: CaseTask;
    action: CaseTaskTransitionAction;
  } | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const transitionKeyRef = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  const generation = useRef(0);
  const alive = useRef(true);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setTasks([]);
    setNextCursor(null);
    setCursorHistory([]);
    setCurrentCursor(null);
    setPendingCreate(null);
    setActionTarget(null);
    transitionKeyRef.current = null;
  }, []);

  useEffect(() => {
    alive.current = true;
    const handleLost = () => concealAll();
    const handleSync = () => setRevision((v) => v + 1);
    window.addEventListener("workspace-authority-lost", handleLost);
    window.addEventListener("legal-tasks-updated", handleSync);
    return () => {
      alive.current = false;
      window.removeEventListener("workspace-authority-lost", handleLost);
      window.removeEventListener("legal-tasks-updated", handleSync);
    };
  }, [concealAll]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (actionTarget && !dialog.open) dialog.showModal();
    if (!actionTarget && dialog.open) dialog.close();
  }, [actionTarget]);

  const handleFatal = useCallback(
    (error: unknown): boolean => {
      if (error instanceof LegalTasksApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return true;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied"
        ) {
          concealAll();
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return true;
        }
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
      }
      return false;
    },
    [concealAll],
  );

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    const promise = caseId
      ? listCaseTasks(locale, workspace, caseId, {
          status: filterStatus || undefined,
          priority: filterPriority || undefined,
          limit: 20,
          cursor: currentCursor,
          signal: controller.signal,
        })
      : listDeadlineQueue(locale, workspace, {
          status: filterStatus || undefined,
          priority: filterPriority || undefined,
          assignedToMe: filterAssignedToMe || undefined,
          overdue: filterOverdue || undefined,
          limit: 20,
          cursor: currentCursor,
          signal: controller.signal,
        });

    void promise
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setTasks(page.items);
        setNextCursor(page.next_cursor);
        setEntitlementDisabled(false);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (!handleFatal(error)) {
          setErrorMsg(mapTaskError(error, copy));
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    caseId,
    filterStatus,
    filterPriority,
    filterAssignedToMe,
    filterOverdue,
    currentCursor,
    revision,
    handleFatal,
    copy,
  ]);

  const refreshList = useCallback(() => {
    setCursorHistory([]);
    setCurrentCursor(null);
    setRevision((v) => v + 1);
  }, []);

  async function executeCreate(payload: CaseTaskCreatePayload, key: string) {
    if (!caseId || busy || deadline || caseArchived) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingCreate({ payload, key });
    try {
      const result = await createCaseTask(locale, workspace, caseId, payload, {
        idempotencyKey: key,
      });
      if (!alive.current) return;
      setPendingCreate(null);
      setTitle("");
      setDescription("");
      setPriority("normal");
      setDueAtInput("");
      setAssigneeId("");
      setNotice(result.replayed ? copy.replayedNotice : copy.createdNotice);
      refreshList();
      window.dispatchEvent(new Event("legal-tasks-updated"));
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalTasksApiError &&
        (error.code === "rate_limited" ||
          error.code === "service_unavailable" ||
          error.code === "idempotency_in_progress" ||
          error.code === "transport_error")
      ) {
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
        setErrorMsg(mapTaskError(error, copy));
        return;
      }
      setPendingCreate(null);
      if (!handleFatal(error)) {
        setErrorMsg(mapTaskError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function handleCreateSubmit(event: FormEvent) {
    event.preventDefault();
    if (pendingCreate) {
      void executeCreate(pendingCreate.payload, pendingCreate.key);
      return;
    }
    const trimmed = title.trim();
    if (!trimmed) {
      setErrorMsg(copy.invalidForm);
      return;
    }
    const payload: CaseTaskCreatePayload = {
      title: trimmed,
      description: description.trim(),
      priority,
      due_at: toUtcIso(dueAtInput),
      assignee_account_id: assigneeId || null,
    };
    void executeCreate(payload, crypto.randomUUID());
  }

  async function executeTransition(
    task: CaseTask,
    action: CaseTaskTransitionAction,
  ) {
    if (busy || deadline) return;
    setActionTarget(null);
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      const fresh = await getCaseTask(locale, workspace, task.id);
      const fingerprint = JSON.stringify([task.id, action, fresh.etag]);
      const key =
        transitionKeyRef.current?.fingerprint === fingerprint
          ? transitionKeyRef.current.key
          : crypto.randomUUID();
      transitionKeyRef.current = { fingerprint, key };
      const result = await transitionCaseTask(
        locale,
        workspace,
        task.id,
        action,
        fresh.etag,
        { idempotencyKey: key },
      );
      if (!alive.current) return;
      transitionKeyRef.current = null;
      setNotice(result.replayed ? copy.replayedNotice : copy.updatedNotice);
      refreshList();
      window.dispatchEvent(new Event("legal-tasks-updated"));
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof LegalTasksApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version" ||
          error.code === "invalid_state_transition")
      ) {
        transitionKeyRef.current = null;
        refreshList();
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapTaskError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  const activeMembers = members.filter((m) => m.status === "active");
  const memberEmailByAccountId = new Map(
    members.map((m) => [m.user_id, m.user_email]),
  );
  const headingId = isQueueMode
    ? "legal-deadline-queue-heading"
    : `case-tasks-heading-${caseId}`;

  return (
    <section className="workspace-case-tasks" aria-labelledby={headingId}>
      <div className="legal-header">
        <div>
          {isQueueMode ? (
            <>
              <h2 id={headingId}>{copy.queueHeading}</h2>
              <p className="profile-hint">{copy.queueSubheading}</p>
            </>
          ) : (
            <h3 id={headingId}>{copy.caseHeading}</h3>
          )}
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? null : (
        <>
          {notice && (
            <p className="legal-notice" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="legal-error" role="alert">
              {errorMsg}
            </p>
          )}

          {pendingCreate && !busy && (
            <div className="legal-actions">
              <button
                type="button"
                className="legal-primary-btn"
                disabled={!!deadline}
                onClick={() =>
                  void executeCreate(pendingCreate.payload, pendingCreate.key)
                }
              >
                {copy.retryBtn}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPendingCreate(null);
                  setErrorMsg(null);
                }}
              >
                {copy.discardBtn}
              </button>
            </div>
          )}

          {caseId && canWrite && !caseArchived && (
            <form
              className="legal-panel"
              onSubmit={handleCreateSubmit}
              noValidate
            >
              <h4>{copy.createHeading}</h4>
              <div className="legal-form-grid">
                <label>
                  {copy.titleLabel}
                  <input
                    maxLength={200}
                    value={title}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setTitle(event.target.value);
                    }}
                  />
                </label>
                <label>
                  {copy.priorityLabel}
                  <select
                    value={priority}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setPriority(event.target.value as CaseTaskPriority);
                    }}
                  >
                    {CASE_TASK_PRIORITIES.map((p) => (
                      <option key={p} value={p}>
                        {copy.priorities[p]}
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {copy.dueAtLabel}
                  <input
                    type="datetime-local"
                    dir="ltr"
                    value={dueAtInput}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setDueAtInput(event.target.value);
                    }}
                  />
                </label>
                <label>
                  {copy.assigneeLabel}
                  <select
                    value={assigneeId}
                    disabled={busy}
                    onChange={(event) => {
                      setPendingCreate(null);
                      setAssigneeId(event.target.value);
                    }}
                  >
                    <option value="">{copy.unassigned}</option>
                    {activeMembers.map((member) => (
                      <option key={member.user_id} value={member.user_id}>
                        {member.user_email}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <label>
                {copy.descriptionLabel}
                <textarea
                  value={description}
                  disabled={busy}
                  onChange={(event) => {
                    setPendingCreate(null);
                    setDescription(event.target.value);
                  }}
                />
              </label>
              <div className="legal-actions">
                <button
                  type="submit"
                  className="legal-primary-btn"
                  disabled={busy || !!deadline}
                >
                  {copy.createBtn}
                </button>
              </div>
            </form>
          )}

          <div className="legal-filters">
            <label>
              {copy.filterStatus}
              <select
                value={filterStatus}
                onChange={(event) => {
                  setFilterStatus(event.target.value as "" | CaseTaskStatus);
                  setCursorHistory([]);
                  setCurrentCursor(null);
                }}
              >
                <option value="">{copy.filterAll}</option>
                {CASE_TASK_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {copy.statuses[st]}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {copy.filterPriority}
              <select
                value={filterPriority}
                onChange={(event) => {
                  setFilterPriority(
                    event.target.value as "" | CaseTaskPriority,
                  );
                  setCursorHistory([]);
                  setCurrentCursor(null);
                }}
              >
                <option value="">{copy.filterAll}</option>
                {CASE_TASK_PRIORITIES.map((p) => (
                  <option key={p} value={p}>
                    {copy.priorities[p]}
                  </option>
                ))}
              </select>
            </label>
            {isQueueMode && (
              <>
                <label className="legal-checkbox">
                  <input
                    type="checkbox"
                    checked={filterAssignedToMe}
                    onChange={(event) => {
                      setFilterAssignedToMe(event.target.checked);
                      setCursorHistory([]);
                      setCurrentCursor(null);
                    }}
                  />
                  {copy.filterAssignedToMe}
                </label>
                <label className="legal-checkbox">
                  <input
                    type="checkbox"
                    checked={filterOverdue}
                    onChange={(event) => {
                      setFilterOverdue(event.target.checked);
                      setCursorHistory([]);
                      setCurrentCursor(null);
                    }}
                  />
                  {copy.filterOverdue}
                </label>
              </>
            )}
          </div>

          {loading ? (
            <p role="status">{copy.loading}</p>
          ) : tasks.length === 0 ? (
            <p className="legal-empty">{copy.empty}</p>
          ) : (
            <ul className="legal-list">
              {tasks.map((task) => {
                const overdue = isTaskOverdue(task);
                return (
                  <li key={task.id} className="legal-card">
                    <div className="legal-card-header">
                      <div>
                        <strong>
                          <bdi>{task.title}</bdi>
                        </strong>
                        {isQueueMode && (
                          <div className="profile-hint">
                            {copy.caseNumberLabel}:{" "}
                            <span dir="ltr">{task.case_number}</span>
                          </div>
                        )}
                      </div>
                      <div className="legal-actions">
                        {overdue && (
                          <span className="legal-badge" data-overdue="true">
                            {copy.overdueBadge}
                          </span>
                        )}
                        <span
                          className="legal-badge"
                          data-priority={task.priority}
                        >
                          {copy.priorities[task.priority]}
                        </span>
                        <span className="legal-badge" data-status={task.status}>
                          {copy.statuses[task.status]}
                        </span>
                      </div>
                    </div>
                    {task.description && (
                      <p className="legal-description">
                        <bdi>{task.description}</bdi>
                      </p>
                    )}
                    <dl className="legal-meta-grid">
                      <div>
                        <dt>{copy.dueAtLabel}</dt>
                        <dd>
                          <time dateTime={task.due_at ?? undefined} dir="ltr">
                            {formatDateTime(task.due_at, locale)}
                          </time>
                        </dd>
                      </div>
                      <div>
                        <dt>{copy.assigneeLabel}</dt>
                        <dd dir="ltr">
                          {task.assignee_account_id
                            ? (memberEmailByAccountId.get(
                                task.assignee_account_id,
                              ) ?? task.assignee_account_id)
                            : copy.unassigned}
                        </dd>
                      </div>
                    </dl>
                    {canWrite &&
                      (task.status === "todo" ||
                        task.status === "in_progress") && (
                        <div className="legal-actions">
                          {task.status === "todo" && (
                            <button
                              type="button"
                              disabled={busy || !!deadline}
                              onClick={() =>
                                setActionTarget({ task, action: "start" })
                              }
                            >
                              {copy.actions.start}
                            </button>
                          )}
                          <button
                            type="button"
                            className="legal-primary-btn"
                            disabled={busy || !!deadline}
                            onClick={() =>
                              setActionTarget({ task, action: "complete" })
                            }
                          >
                            {copy.actions.complete}
                          </button>
                          <button
                            type="button"
                            className="legal-danger-btn"
                            disabled={busy || !!deadline}
                            onClick={() =>
                              setActionTarget({ task, action: "cancel" })
                            }
                          >
                            {copy.actions.cancel}
                          </button>
                        </div>
                      )}
                  </li>
                );
              })}
            </ul>
          )}

          {(cursorHistory.length > 0 || nextCursor) && (
            <div className="legal-pagination">
              <button
                type="button"
                disabled={cursorHistory.length === 0 || busy}
                onClick={() => {
                  const prev = cursorHistory[cursorHistory.length - 1] ?? null;
                  setCursorHistory((hist) => hist.slice(0, -1));
                  setCurrentCursor(prev);
                }}
              >
                {copy.previousPage}
              </button>
              <button
                type="button"
                disabled={!nextCursor || busy}
                onClick={() => {
                  if (!nextCursor) return;
                  setCursorHistory((hist) => [...hist, currentCursor]);
                  setCurrentCursor(nextCursor);
                }}
              >
                {copy.nextPage}
              </button>
            </div>
          )}

          <dialog
            ref={dialogRef}
            className="legal-dialog"
            onCancel={() => setActionTarget(null)}
          >
            {actionTarget && (
              <>
                <h3>
                  {actionTarget.action === "start"
                    ? copy.confirmDialogs.startTitle
                    : actionTarget.action === "complete"
                      ? copy.confirmDialogs.completeTitle
                      : copy.confirmDialogs.cancelTitle}
                </h3>
                <p>
                  {actionTarget.action === "start"
                    ? copy.confirmDialogs.startBody
                    : actionTarget.action === "complete"
                      ? copy.confirmDialogs.completeBody
                      : copy.confirmDialogs.cancelBody}
                </p>
                <p>
                  <strong>
                    <bdi>{actionTarget.task.title}</bdi>
                  </strong>
                </p>
                <div className="legal-dialog-actions">
                  <button type="button" onClick={() => setActionTarget(null)}>
                    {copy.confirmDialogs.cancel}
                  </button>
                  <button
                    type="button"
                    className={
                      actionTarget.action === "cancel"
                        ? "legal-danger-btn"
                        : "legal-primary-btn"
                    }
                    disabled={busy}
                    onClick={() =>
                      void executeTransition(
                        actionTarget.task,
                        actionTarget.action,
                      )
                    }
                  >
                    {copy.confirmDialogs.confirm}
                  </button>
                </div>
              </>
            )}
          </dialog>
        </>
      )}
    </section>
  );
}
