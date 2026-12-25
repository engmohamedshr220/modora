import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { flushSync } from "react-dom";
import { deliveryMessages, type Locale } from "../i18n/messages";
import {
  webhookEventName,
  webhookEventTypes,
  type WebhookEventType,
} from "./webhookApi";
import {
  DeliveryError,
  getWebhookDelivery,
  listWebhookDeliveries,
  replayWebhookDelivery,
  type DeliveryFilters,
  type DeliveryReplayCommand,
  type DeliveryStatus,
  type WebhookDeliveryDetail,
  type WebhookDeliveryPage,
  type WebhookDeliverySummary,
} from "./webhookDeliveryApi";

const emptyFilters: DeliveryFilters = {
  status: "",
  event_type: "",
  endpoint_id: "",
  created_from: "",
  created_to: "",
};

const statuses: readonly DeliveryStatus[] = [
  "pending",
  "delivering",
  "succeeded",
  "exhausted",
];

const isHidden = () => document.visibilityState === "hidden";

export function WorkspaceWebhookDeliveries({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = deliveryMessages[locale];
  const [draft, setDraft] = useState<DeliveryFilters>(emptyFilters);
  const [applied, setApplied] = useState<DeliveryFilters>(emptyFilters);
  const [page, setPage] = useState<WebhookDeliveryPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [listError, setListError] = useState<"failure" | "limited" | null>(
    null,
  );
  const [listDeadline, setListDeadline] = useState(0);
  const [detail, setDetail] = useState<WebhookDeliveryDetail | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<"failure" | "limited" | null>(
    null,
  );
  const [confirmation, setConfirmation] = useState<{
    id: string;
    label: string;
  } | null>(null);
  const [attempt, setAttempt] = useState<DeliveryReplayCommand | null>(null);
  const [notice, setNotice] = useState<
    | "replayed"
    | "alreadyReplayed"
    | "failure"
    | "limited"
    | "conflict"
    | "invalidFilter"
    | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);

  const generation = useRef(0);
  const pending = useRef<AbortController | null>(null);
  const detailPending = useRef<AbortController | null>(null);
  const dispatching = useRef(false);
  const confirmHeading = useRef<HTMLHeadingElement>(null);

  const refresh = useCallback(() => {
    setCursor(null);
    setRevision((value) => value + 1);
  }, []);

  const clear = useCallback(() => {
    generation.current += 1;
    pending.current?.abort();
    detailPending.current?.abort();
    dispatching.current = false;
    setDetail(null);
    setDetailLoading(false);
    setDetailError(null);
    setAttempt(null);
    setConfirmation(null);
    setNotice(null);
    setBusy(false);
  }, []);

  useEffect(() => {
    const hide = () => flushSync(clear);
    const visibility = () => {
      if (isHidden()) hide();
    };
    window.addEventListener("pagehide", hide);
    window.addEventListener("workspace-authority-lost", hide);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      generation.current += 1;
      pending.current?.abort();
      detailPending.current?.abort();
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("workspace-authority-lost", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [clear]);

  useEffect(() => {
    const controller = new AbortController();
    void listWebhookDeliveries(
      locale,
      workspace,
      applied,
      cursor,
      controller.signal,
    )
      .then((result) => {
        if (!controller.signal.aborted) {
          setPage(result);
          setListError(null);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setPage(null);
        setListError(
          error instanceof DeliveryError && error.code === "rate_limited"
            ? "limited"
            : "failure",
        );
        if (error instanceof DeliveryError && error.retryAfter > 0)
          setListDeadline(Date.now() + error.retryAfter * 1000);
        if (
          error instanceof DeliveryError &&
          [
            "authentication_required",
            "permission_denied",
            "not_found",
          ].includes(error.code)
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        }
      });
    return () => controller.abort();
  }, [locale, workspace, applied, cursor, revision]);

  useEffect(() => {
    if (confirmation) confirmHeading.current?.focus();
  }, [confirmation]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  useEffect(() => {
    if (!listDeadline) return;
    const timer = window.setTimeout(
      () => setListDeadline(0),
      Math.max(0, listDeadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [listDeadline]);

  function applyFilters(event: FormEvent) {
    event.preventDefault();
    const hasFrom = !!draft.created_from.trim();
    const hasTo = !!draft.created_to.trim();
    if (hasFrom !== hasTo) {
      setNotice("invalidFilter");
      return;
    }
    setNotice(null);
    setDetail(null);
    setCursor(null);
    setApplied({ ...draft });
  }

  function resetFilters() {
    setNotice(null);
    setDetail(null);
    setCursor(null);
    setDraft(emptyFilters);
    setApplied(emptyFilters);
  }

  async function inspectDelivery(row: WebhookDeliverySummary) {
    if (isHidden()) return;
    detailPending.current?.abort();
    const controller = new AbortController();
    detailPending.current = controller;
    setDetailLoading(true);
    setDetailError(null);
    try {
      const result = await getWebhookDelivery(
        locale,
        workspace,
        row.id,
        controller.signal,
      );
      if (controller.signal.aborted || isHidden()) return;
      setDetail(result);
    } catch (error) {
      if (controller.signal.aborted) return;
      if (
        error instanceof DeliveryError &&
        ["authentication_required", "permission_denied", "not_found"].includes(
          error.code,
        )
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else {
        setDetailError(
          error instanceof DeliveryError && error.code === "rate_limited"
            ? "limited"
            : "failure",
        );
      }
    } finally {
      if (!controller.signal.aborted) setDetailLoading(false);
    }
  }

  async function executeReplay(command: DeliveryReplayCommand) {
    if (dispatching.current || deadline || isHidden()) return;
    setNotice(null);
    setAttempt(command);
    setConfirmation(null);
    dispatching.current = true;
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    try {
      const result = await replayWebhookDelivery(
        locale,
        workspace,
        command,
        controller.signal,
      );
      if (
        started !== generation.current ||
        controller.signal.aborted ||
        isHidden()
      )
        return;
      setAttempt(null);
      setNotice(result.replayed ? "alreadyReplayed" : "replayed");
      refresh();
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof DeliveryError &&
        ["authentication_required", "permission_denied", "not_found"].includes(
          error.code,
        )
      ) {
        setAttempt(null);
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (
        error instanceof DeliveryError &&
        [
          "invalid_state_transition",
          "idempotency_key_reused",
          "idempotency_in_progress",
        ].includes(error.code)
      ) {
        setAttempt(null);
        setNotice("conflict");
        refresh();
      } else {
        const retry = error instanceof DeliveryError ? error.retryAfter : 0;
        if (retry > 0) setDeadline(Date.now() + retry * 1000);
        setNotice(retry > 0 ? "limited" : "failure");
      }
    } finally {
      if (started === generation.current) {
        dispatching.current = false;
        setBusy(false);
      }
    }
  }

  const eventName = (eventType: string) => webhookEventName(locale, eventType);

  const canReplay = (row: WebhookDeliverySummary) =>
    row.status === "exhausted" || row.status === "succeeded";

  return (
    <section
      className="workspace-webhook-deliveries"
      aria-labelledby="deliveries-heading"
    >
      <h2 id="deliveries-heading">{copy.heading}</h2>
      {notice && (
        <p
          role={
            notice === "replayed" || notice === "alreadyReplayed"
              ? "status"
              : "alert"
          }
        >
          {copy[notice]}
        </p>
      )}
      {attempt && !busy && (
        <div>
          <button
            type="button"
            disabled={!!deadline}
            onClick={() => void executeReplay(attempt)}
          >
            {copy.retry}
          </button>
          <button
            type="button"
            onClick={() => {
              setAttempt(null);
              setNotice(null);
              refresh();
            }}
          >
            {copy.discard}
          </button>
        </div>
      )}
      <form onSubmit={applyFilters} noValidate>
        <label>
          {copy.statusFilter}
          <select
            value={draft.status}
            onChange={(event) =>
              setDraft((current) => ({
                ...current,
                status: event.target.value as DeliveryStatus | "",
              }))
            }
          >
            <option value="">{copy.allStatuses}</option>
            {statuses.map((status) => (
              <option key={status} value={status}>
                {copy[status]}
              </option>
            ))}
          </select>
        </label>
        <label>
          {copy.eventFilter}
          <select
            value={draft.event_type}
            onChange={(event) =>
              setDraft((current) => ({
                ...current,
                event_type: event.target.value as WebhookEventType | "",
              }))
            }
          >
            <option value="">{copy.allEvents}</option>
            {webhookEventTypes.map((eventType) => (
              <option key={eventType} value={eventType}>
                {eventName(eventType)}
              </option>
            ))}
          </select>
        </label>
        <label>
          {copy.endpointFilter}
          <input
            dir="ltr"
            value={draft.endpoint_id}
            onChange={(event) =>
              setDraft((current) => ({
                ...current,
                endpoint_id: event.target.value,
              }))
            }
          />
        </label>
        <label>
          {copy.createdFrom}
          <input
            dir="ltr"
            placeholder="2026-12-23T00:00:00Z"
            value={draft.created_from}
            onChange={(event) =>
              setDraft((current) => ({
                ...current,
                created_from: event.target.value,
              }))
            }
          />
        </label>
        <label>
          {copy.createdTo}
          <input
            dir="ltr"
            placeholder="2026-12-24T00:00:00Z"
            value={draft.created_to}
            onChange={(event) =>
              setDraft((current) => ({
                ...current,
                created_to: event.target.value,
              }))
            }
          />
        </label>
        <div className="registration-actions">
          <button type="submit">{copy.applyFilters}</button>
          <button type="button" onClick={resetFilters}>
            {copy.resetFilters}
          </button>
        </div>
      </form>
      {confirmation && (
        <div>
          <h3 ref={confirmHeading} tabIndex={-1}>
            {copy.replay} <bdi>{confirmation.label}</bdi>
          </h3>
          <p>{copy.replayNotice}</p>
          <button
            type="button"
            onClick={() =>
              void executeReplay({
                id: confirmation.id,
                key: crypto.randomUUID(),
              })
            }
          >
            {copy.confirm}
          </button>
          <button type="button" onClick={() => setConfirmation(null)}>
            {copy.cancel}
          </button>
        </div>
      )}
      {listError ? (
        <div>
          <p role="alert">{copy[listError]}</p>
          <button type="button" disabled={!!listDeadline} onClick={refresh}>
            {copy.reload}
          </button>
        </div>
      ) : !page ? (
        <p role="status">{copy.loading}</p>
      ) : (
        <>
          {page.results.length === 0 ? (
            <p>{copy.empty}</p>
          ) : (
            <ul>
              {page.results.map((row) => (
                <li key={row.id}>
                  <p>
                    <bdi>{row.endpoint_label}</bdi> · {copy[row.status]}
                  </p>
                  <p>{eventName(row.event_type)}</p>
                  <p>
                    {copy.eventId} <span dir="ltr">{row.event_id}</span>
                  </p>
                  <p>
                    {copy.attemptsCount} {row.attempt_count}
                  </p>
                  <p>
                    {copy.createdAt}{" "}
                    <time dateTime={row.created_at} dir="ltr">
                      {row.created_at}
                    </time>
                  </p>
                  <button
                    type="button"
                    disabled={detailLoading}
                    onClick={() => void inspectDelivery(row)}
                  >
                    {copy.inspect}
                  </button>
                  {canReplay(row) && (
                    <button
                      type="button"
                      disabled={busy || !!attempt || !!deadline}
                      onClick={() =>
                        setConfirmation({
                          id: row.id,
                          label: row.endpoint_label,
                        })
                      }
                    >
                      {copy.replay}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            disabled={!page.previous || busy}
            onClick={() => setCursor(page.previous)}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={!page.next || busy}
            onClick={() => setCursor(page.next)}
          >
            {copy.next}
          </button>
        </>
      )}
      {detailLoading && <p role="status">{copy.loadingDetail}</p>}
      {detailError && <p role="alert">{copy[detailError]}</p>}
      {detail && (
        <div>
          <h3>
            {copy.detailHeading} <bdi>{detail.endpoint_label}</bdi>
          </h3>
          <p>
            {copy.eventId} <span dir="ltr">{detail.event_id}</span>
          </p>
          {detail.attempts.length === 0 ? (
            <p>{copy.noAttempts}</p>
          ) : (
            <ul>
              {detail.attempts.map((item) => (
                <li key={item.attempt_number}>
                  <p>
                    #{item.attempt_number} ·{" "}
                    <span dir="ltr">
                      {item.response_status ?? item.error_code ?? "—"}
                    </span>{" "}
                    · <span dir="ltr">{item.duration_ms}ms</span>
                  </p>
                  <p>
                    {copy.requestId} <span dir="ltr">{item.request_id}</span>
                  </p>
                  <p>
                    <time dateTime={item.finished_at} dir="ltr">
                      {item.finished_at}
                    </time>
                  </p>
                </li>
              ))}
            </ul>
          )}
          <button type="button" onClick={() => setDetail(null)}>
            {copy.closeDetail}
          </button>
        </div>
      )}
    </section>
  );
}
