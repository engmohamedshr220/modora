import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { flushSync } from "react-dom";
import { credentialMessages, type Locale } from "../i18n/messages";
import {
  CredentialError,
  credentialScopes,
  listCredentials,
  manageCredential,
  type Credential,
  type CredentialCommand,
  type CredentialPage,
  type Scope,
} from "./credentialApi";

type Page = {
  results: Credential[];
  next: string | null;
  previous: string | null;
};
type Confirmation = { action: "rotate" | "revoke"; id: string; label: string };
const scopeLabelKeys = {
  "workspace_settings:read": "read",
  "workspace_settings:write": "write",
  "catalog:read": "catalogRead",
  "catalog:write": "catalogWrite",
  "customers:read": "customersRead",
  "customers:write": "customersWrite",
  "booking_policy:read": "bookingPolicyRead",
  "booking_policy:write": "bookingPolicyWrite",
  "appointments:read": "appointmentsRead",
  "appointments:write": "appointmentsWrite",
  "capacity:read": "capacityRead",
  "capacity:write": "capacityWrite",
  "crm:read": "crmRead",
  "crm:write": "crmWrite",
  "deals:read": "dealsRead",
  "deals:write": "dealsWrite",
  "pipeline:write": "pipelineWrite",
  "workspace_metrics:read": "workspaceMetricsRead",
  "follow_ups:read": "followUpsRead",
  "follow_ups:write": "followUpsWrite",
  "follow_ups:complete": "followUpsComplete",
  "billing:read": "billingRead",
  "billing:write": "billingWrite",
  "payments:read": "paymentsRead",
  "payments:write": "paymentsWrite",
  "payments:refund": "paymentsRefund",
  "menu:read": "menuRead",
  "menu:write": "menuWrite",
  "orders:read": "ordersRead",
  "orders:write": "ordersWrite",
  "legal_cases:read": "legalCasesRead",
  "legal_cases:write": "legalCasesWrite",
  "legal_documents:read": "legalDocumentsRead",
  "legal_documents:write": "legalDocumentsWrite",
  "legal_tasks:read": "legalTasksRead",
  "legal_tasks:write": "legalTasksWrite",
} as const satisfies Record<Scope, keyof (typeof credentialMessages)["en"]>;
const isHidden = () => document.visibilityState === "hidden";

export function WorkspaceCredentials({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = credentialMessages[locale];
  const [page, setPage] = useState<Page | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [label, setLabel] = useState("");
  const [scopes, setScopes] = useState<Scope[]>([]);
  const [secret, setSecret] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<Confirmation | null>(null);
  const [attempt, setAttempt] = useState<CredentialCommand | null>(null);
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
    setAttempt(null);
    setConfirmation(null);
    setNotice(null);
    setBusy(false);
    setLabel("");
    setScopes([]);
  }, []);

  useEffect(() => {
    const hide = () => flushSync(clear);
    const visibility = () => {
      if (isHidden()) hide();
    };
    window.addEventListener("pagehide", hide);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      generation.current += 1;
      pending.current?.abort();
      window.removeEventListener("pagehide", hide);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [clear]);

  useEffect(() => {
    const controller = new AbortController();
    void listCredentials(locale, workspace, cursor, controller.signal)
      .then((result: CredentialPage) => {
        if (!controller.signal.aborted) {
          setPage(result);
          setListError(null);
        }
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setPage(null);
        setListError(
          error instanceof CredentialError && error.code === "rate_limited"
            ? "limited"
            : "failure",
        );
        if (error instanceof CredentialError && error.retryAfter > 0)
          setListDeadline(Date.now() + error.retryAfter * 1000);
        if (
          error instanceof CredentialError &&
          [
            "authentication_required",
            "permission_denied",
            "not_found",
          ].includes(error.code)
        ) {
          setSecret(null);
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

  async function execute(command: CredentialCommand) {
    if (dispatching.current || deadline || isHidden()) return;
    setSecret(null);
    setNotice(null);
    setAttempt(command);
    setConfirmation(null);
    dispatching.current = true;
    setBusy(true);
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    try {
      const result = await manageCredential(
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
      setAttempt(null);
      setLabel("");
      setScopes([]);
      if (result.replayed) setNotice("lost");
      refresh();
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof CredentialError &&
        ["authentication_required", "permission_denied", "not_found"].includes(
          error.code,
        )
      ) {
        setAttempt(null);
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (
        error instanceof CredentialError &&
        ["invalid_state_transition", "idempotency_key_reused"].includes(
          error.code,
        )
      ) {
        setAttempt(null);
        setNotice("conflict");
        refresh();
      } else if (
        error instanceof CredentialError &&
        error.code === "validation_error"
      ) {
        setAttempt(null);
        setNotice("invalid");
      } else {
        const retry = error instanceof CredentialError ? error.retryAfter : 0;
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

  function issue(event: FormEvent) {
    event.preventDefault();
    setSecret(null);
    const normalized = label.normalize("NFC").trim();
    if (
      !normalized ||
      [...normalized].length > 80 ||
      !scopes.length ||
      /[\p{Cc}\p{Cf}\p{Cs}]/u.test(label)
    ) {
      setNotice("invalid");
      return;
    }
    void execute({
      action: "issue",
      label: normalized,
      scopes: [...scopes].sort(),
      key: crypto.randomUUID(),
    });
  }

  function choose(action: "rotate" | "revoke", row: Credential) {
    setSecret(null);
    setNotice(null);
    setConfirmation({ action, id: row.id, label: row.label });
  }

  function confirm() {
    if (!confirmation) return;
    void execute({
      action: confirmation.action,
      id: confirmation.id,
      ...(confirmation.action === "rotate" ? { key: crypto.randomUUID() } : {}),
    });
  }

  function toggle(scope: Scope) {
    setSecret(null);
    setScopes((current) =>
      current.includes(scope)
        ? current.filter((item) => item !== scope)
        : [...current, scope],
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

  const scopeName = (scope: Scope) => copy[scopeLabelKeys[scope]];
  return (
    <section
      className="workspace-credentials"
      aria-labelledby="credentials-heading"
    >
      <h2 id="credentials-heading">{copy.heading}</h2>
      {notice && <p role="status">{copy[notice]}</p>}
      {secret && (
        <div>
          <p>{copy.secret}</p>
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
      <form onSubmit={issue}>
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
        <fieldset disabled={busy || !!attempt}>
          <legend>{copy.heading}</legend>
          {credentialScopes.map((scope) => (
            <label key={scope}>
              <input
                type="checkbox"
                checked={scopes.includes(scope)}
                onChange={() => toggle(scope)}
              />
              {scopeName(scope)}
            </label>
          ))}
        </fieldset>
        <button type="submit" disabled={busy || !!attempt || !!deadline}>
          {copy.issue}
        </button>
      </form>
      {confirmation && (
        <div>
          <h3 ref={confirmHeading} tabIndex={-1}>
            {copy[confirmation.action]} <bdi>{confirmation.label}</bdi>
          </h3>
          <p>{copy.immediate}</p>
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
          <p role="status">{copy[listError]}</p>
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
                  <p>{row.scopes.map(scopeName).join(", ")}</p>
                  <p>
                    {copy.expires}{" "}
                    <time dateTime={row.expires_at} dir="ltr">
                      {row.expires_at}
                    </time>
                  </p>
                  {row.status === "active" && (
                    <>
                      <button
                        type="button"
                        disabled={busy || !!attempt}
                        onClick={() => choose("rotate", row)}
                      >
                        {copy.rotate}
                      </button>
                      <button
                        type="button"
                        disabled={busy || !!attempt}
                        onClick={() => choose("revoke", row)}
                      >
                        {copy.revoke}
                      </button>
                    </>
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
