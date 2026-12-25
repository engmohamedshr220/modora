import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { flushSync } from "react-dom";
import { webhookMessages, type Locale } from "../i18n/messages";
import {
  WebhookError,
  webhookEventName,
  webhookEventTypes,
  listWebhooks,
  manageWebhook,
  type WebhookCommand,
  type WebhookEndpoint,
  type WebhookEndpointPage,
  type WebhookEventType,
} from "./webhookApi";

type Page = {
  results: WebhookEndpoint[];
  next: string | null;
  previous: string | null;
};

type Confirmation = {
  action: "rotate_secret" | "disable";
  id: string;
  label: string;
};

const isHidden = () => document.visibilityState === "hidden";

export function WorkspaceWebhooks({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = webhookMessages[locale];
  const [page, setPage] = useState<Page | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [label, setLabel] = useState("");
  const [url, setUrl] = useState("");
  const [selectedEvents, setSelectedEvents] = useState<WebhookEventType[]>([]);
  const [secret, setSecret] = useState<string | null>(null);
  const [overlapUntil, setOverlapUntil] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [attempt, setAttempt] = useState<WebhookCommand | null>(null);
  const [notice, setNotice] = useState<
    | "lost"
    | "failure"
    | "limited"
    | "conflict"
    | "invalid"
    | "copied"
    | "copyFailed"
    | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [listError, setListError] = useState<"failure" | "limited" | null>(
    null,
  );
  const [listDeadline, setListDeadline] = useState(0);
  const generation = useRef(0);
  const pending = useRef<AbortController | null>(null);
  const dispatching = useRef(false);
  const confirmHeading = useRef<HTMLHeadingElement>(null);

  const refresh = useCallback(() => {
    setCursor(null);
    setRevision((value) => value + 1);
  }, []);

  const clear = useCallback(() => {
    generation.current += 1;
    pending.current?.abort();
    dispatching.current = false;
    setSecret(null);
    setOverlapUntil(null);
    setAttempt(null);
    setConfirmation(null);
    setNotice(null);
    setBusy(false);
    setLabel("");
    setUrl("");
    setSelectedEvents([]);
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
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("workspace-authority-lost", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [clear]);

  useEffect(() => {
    const controller = new AbortController();
    void listWebhooks(locale, workspace, cursor, controller.signal)
      .then((result: WebhookEndpointPage) => {
        if (!controller.signal.aborted) {
          setPage(result);
          setListError(null);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setPage(null);
        setListError(
          error instanceof WebhookError && error.code === "rate_limited"
            ? "limited"
            : "failure",
        );
        if (error instanceof WebhookError && error.retryAfter > 0)
          setListDeadline(Date.now() + error.retryAfter * 1000);
        if (
          error instanceof WebhookError &&
          [
            "authentication_required",
            "permission_denied",
            "not_found",
          ].includes(error.code)
        ) {
          setSecret(null);
          setOverlapUntil(null);
          window.dispatchEvent(new Event("workspace-authority-lost"));
        }
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, revision]);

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

  async function execute(command: WebhookCommand) {
    if (dispatching.current || deadline || isHidden()) return;
    setSecret(null);
    setOverlapUntil(null);
    setNotice(null);
    setAttempt(command);
    setConfirmation(null);
    dispatching.current = true;
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    try {
      const result = await manageWebhook(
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
      setSecret(result.secret);
      setOverlapUntil(
        command.action === "rotate_secret"
          ? result.metadata.signing_secret_overlap_until
          : null,
      );
      setAttempt(null);
      if (command.action === "create") {
        setLabel("");
        setUrl("");
        setSelectedEvents([]);
      }
      if (result.replayed) setNotice("lost");
      refresh();
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof WebhookError &&
        ["authentication_required", "permission_denied", "not_found"].includes(
          error.code,
        )
      ) {
        setAttempt(null);
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (
        error instanceof WebhookError &&
        ["invalid_state_transition", "idempotency_key_reused"].includes(
          error.code,
        )
      ) {
        setAttempt(null);
        setNotice("conflict");
        refresh();
      } else if (
        error instanceof WebhookError &&
        error.code === "validation_error"
      ) {
        setAttempt(null);
        setNotice("invalid");
      } else {
        const retry = error instanceof WebhookError ? error.retryAfter : 0;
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

  function create(event: FormEvent) {
    event.preventDefault();
    setSecret(null);
    setOverlapUntil(null);
    const normalizedLabel = label.normalize("NFC").trim();
    const normalizedUrl = url.trim();
    if (
      !normalizedLabel ||
      [...normalizedLabel].length > 80 ||
      /[\p{Cc}\p{Cf}\p{Cs}]/u.test(label) ||
      !normalizedUrl ||
      !normalizedUrl.startsWith("https://") ||
      !selectedEvents.length
    ) {
      setNotice("invalid");
      return;
    }
    void execute({
      action: "create",
      label: normalizedLabel,
      url: normalizedUrl,
      event_types: [...selectedEvents].sort(),
      key: crypto.randomUUID(),
    });
  }

  function choose(action: "rotate_secret" | "disable", row: WebhookEndpoint) {
    setSecret(null);
    setOverlapUntil(null);
    setNotice(null);
    setConfirmation({ action, id: row.id, label: row.label });
  }

  function confirm() {
    if (!confirmation) return;
    if (confirmation.action === "rotate_secret") {
      void execute({
        action: "rotate_secret",
        id: confirmation.id,
        key: crypto.randomUUID(),
      });
    } else {
      void execute({
        action: "disable",
        id: confirmation.id,
      });
    }
  }

  function toggleEvent(eventType: WebhookEventType) {
    setSecret(null);
    setOverlapUntil(null);
    setSelectedEvents((current) =>
      current.includes(eventType)
        ? current.filter((item) => item !== eventType)
        : [...current, eventType],
    );
  }

  async function copySecret() {
    if (!secret) return;
    try {
      await navigator.clipboard.writeText(secret);
      setNotice("copied");
    } catch {
      setNotice("copyFailed");
    }
  }

  const eventName = (eventType: string) => webhookEventName(locale, eventType);

  return (
    <section className="workspace-webhooks" aria-labelledby="webhooks-heading">
      <h2 id="webhooks-heading">{copy.heading}</h2>
      {notice && (
        <p role={notice === "copied" ? "status" : "alert"}>{copy[notice]}</p>
      )}
      {secret && (
        <div>
          <p>{copy.secret}</p>
          {overlapUntil && (
            <p>
              {copy.overlapNotice}{" "}
              <time dateTime={overlapUntil} dir="ltr">
                {overlapUntil}
              </time>
            </p>
          )}
          <p>
            <code dir="ltr">{secret}</code>
          </p>
          <button type="button" onClick={() => void copySecret()}>
            {copy.copy}
          </button>
          <button
            type="button"
            onClick={() => {
              setSecret(null);
              setOverlapUntil(null);
              setNotice(null);
            }}
          >
            {copy.dismiss}
          </button>
        </div>
      )}
      {attempt && !busy && (
        <div>
          <button
            type="button"
            disabled={!!deadline}
            onClick={() => void execute(attempt)}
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
      <form onSubmit={create} noValidate>
        <label>
          {copy.label}
          <input
            value={label}
            maxLength={160}
            disabled={busy || !!attempt}
            onFocus={() => setSecret(null)}
            onChange={(event) => setLabel(event.target.value)}
          />
        </label>
        <label>
          {copy.url}
          <input
            type="url"
            dir="ltr"
            value={url}
            maxLength={2048}
            placeholder="https://hooks.example.com/modora"
            disabled={busy || !!attempt}
            onFocus={() => setSecret(null)}
            onChange={(event) => setUrl(event.target.value)}
          />
        </label>
        <fieldset disabled={busy || !!attempt}>
          <legend>{copy.events}</legend>
          {webhookEventTypes.map((eventType) => (
            <label key={eventType}>
              <input
                type="checkbox"
                checked={selectedEvents.includes(eventType)}
                onChange={() => toggleEvent(eventType)}
              />
              {eventName(eventType)}
            </label>
          ))}
        </fieldset>
        <button type="submit" disabled={busy || !!attempt || !!deadline}>
          {copy.create}
        </button>
      </form>
      {confirmation && (
        <div>
          <h3 ref={confirmHeading} tabIndex={-1}>
            {confirmation.action === "rotate_secret"
              ? copy.rotate
              : copy.disable}{" "}
            <bdi>{confirmation.label}</bdi>
          </h3>
          <p>
            {confirmation.action === "rotate_secret"
              ? copy.rotateNotice
              : copy.disableNotice}
          </p>
          <button type="button" onClick={confirm}>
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
                    <bdi>{row.label}</bdi> · {copy[row.status]}
                  </p>
                  <p>
                    <span dir="ltr">{row.url}</span>
                  </p>
                  <p>{row.event_types.map(eventName).join(", ")}</p>
                  <p>
                    {copy.secretPrefix}{" "}
                    <span dir="ltr">{row.signing_secret_prefix}</span>
                  </p>
                  {row.signing_secret_overlap_until && (
                    <p>
                      {copy.overlapUntil}{" "}
                      <time
                        dateTime={row.signing_secret_overlap_until}
                        dir="ltr"
                      >
                        {row.signing_secret_overlap_until}
                      </time>
                    </p>
                  )}
                  <button
                    type="button"
                    disabled={busy || !!attempt}
                    onClick={() => choose("rotate_secret", row)}
                  >
                    {copy.rotate}
                  </button>
                  {row.status === "active" ? (
                    <button
                      type="button"
                      disabled={busy || !!attempt}
                      onClick={() => choose("disable", row)}
                    >
                      {copy.disable}
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busy || !!attempt}
                      onClick={() =>
                        void execute({ action: "enable", id: row.id })
                      }
                    >
                      {copy.enable}
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
          <button
            type="button"
            disabled={!page.previous || busy}
            onClick={() => {
              setSecret(null);
              setOverlapUntil(null);
              setCursor(page.previous);
            }}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={!page.next || busy}
            onClick={() => {
              setSecret(null);
              setOverlapUntil(null);
              setCursor(page.next);
            }}
          >
            {copy.next}
          </button>
        </>
      )}
    </section>
  );
}
