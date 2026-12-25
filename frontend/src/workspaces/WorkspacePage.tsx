import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { flushSync } from "react-dom";
import {
  settingsMessages,
  workspaceMessages,
  type Locale,
} from "../i18n/messages";
import {
  currentSession,
  SessionError,
  type CurrentSession,
} from "../session/api";
import {
  createWorkspace,
  currentWorkspace,
  ownedWorkspace,
  WorkspaceError,
  type CreateCommand,
  type SettingsSnapshot,
  type Workspace,
} from "./api";

import { WorkspaceSettings } from "./WorkspaceSettings";
import { WorkspaceProfile } from "./WorkspaceProfile";
import { WorkspaceLocations } from "./WorkspaceLocations";
import { WorkspaceServices } from "./WorkspaceServices";
import { WorkspaceAppointmentPolicy } from "./WorkspaceAppointmentPolicy";
import { WorkspaceAppointmentAvailability } from "./WorkspaceAppointmentAvailability";
import { WorkspaceAppointmentRequests } from "./WorkspaceAppointmentRequests";
import { WorkspaceAppointmentCalendar } from "./WorkspaceAppointmentCalendar";
import { WorkspaceSchedule } from "./WorkspaceSchedule";
import { WorkspaceProviders } from "./WorkspaceProviders";
import { WorkspaceCustomers } from "./WorkspaceCustomers";
import { WorkspaceOnboarding } from "./WorkspaceOnboarding";
import { WorkspaceCredentials } from "./WorkspaceCredentials";
import { WorkspaceWebhooks } from "./WorkspaceWebhooks";
import { WorkspaceWebhookDeliveries } from "./WorkspaceWebhookDeliveries";
import { WorkspaceDailySummary } from "./WorkspaceDailySummary";
import { WorkspacePlanAccess } from "./WorkspacePlanAccess";
import { WorkspaceSupportAccess } from "./WorkspaceSupportAccess";
import {
  fetchWorkspacePlanAccess,
  type WorkspacePlanAccessSnapshot,
} from "./planAccessApi";
import { useWorkspaceSettings } from "./useWorkspaceSettings";

export function WorkspacePage({ locale }: { locale: Locale }) {
  const copy = workspaceMessages[locale];
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [snapshot, setSnapshot] = useState<SettingsSnapshot | null>(null);
  const [planAccessState, setPlanAccessState] = useState<{
    workspaceId: string;
    data: WorkspacePlanAccessSnapshot | null;
  } | null>(null);
  const planAccess =
    workspace && planAccessState?.workspaceId === workspace.id
      ? planAccessState.data
      : null;
  const [scopeDenied, setScopeDenied] = useState(false);
  const [session, setSession] = useState<CurrentSession | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [name, setName] = useState("");
  const [invalid, setInvalid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState<CreateCommand | null>(null);
  const [deadline, setDeadline] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const localeRef = useRef(locale);
  const authority = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const dispatching = useRef(false);
  const focusSaved = useRef(false);
  const commandRef = useRef<CreateCommand | null>(null);

  const commitSnapshot = useCallback((next: SettingsSnapshot) => {
    setSnapshot(next);
    setWorkspace(next.workspace);
  }, []);
  const editor = useWorkspaceSettings(commitSnapshot);
  const {
    conceal: concealEditor,
    reset: resetEditor,
    accept: acceptEditor,
  } = editor;

  useEffect(() => {
    localeRef.current = locale;
  }, [locale]);

  useEffect(() => {
    if (!workspace) {
      return;
    }
    let cancelled = false;
    const workspaceId = workspace.id;
    fetchWorkspacePlanAccess(workspaceId)
      .then(({ data }) => {
        if (!cancelled) setPlanAccessState({ workspaceId, data });
      })
      .catch(() => {
        if (!cancelled) setPlanAccessState({ workspaceId, data: null });
      });
    return () => {
      cancelled = true;
    };
  }, [workspace]);

  const conceal = useCallback(() => {
    generation.current += 1;
    concealEditor();
    pending.current?.abort();
    dispatching.current = false;
    setBusy(false);
    setReady(false);
    setSession(null);
    setWorkspace(null);
    setSnapshot(null);
    setScopeDenied(false);
    setFailed(false);
  }, [concealEditor]);

  const revalidate = useCallback(() => {
    conceal();
    if (document.visibilityState === "hidden") return;
    const controller = new AbortController();
    pending.current = controller;
    async function load() {
      try {
        const current = await currentSession(
          localeRef.current,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        if (!current) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          window.location.replace("/sign-in");
          return;
        }
        if (authority.current && authority.current !== current.account.email) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          setName("");
          setInvalid(false);
          setDeadline(0);
        }
        authority.current = current.account.email;
        const owned = await ownedWorkspace(
          localeRef.current,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        let verified: SettingsSnapshot | null = null;
        if (owned) {
          try {
            verified = await currentWorkspace(
              localeRef.current,
              owned.id,
              controller.signal,
            );
          } catch (error) {
            if (controller.signal.aborted) return;
            if (
              error instanceof WorkspaceError &&
              (error.code === "not_found" || error.code === "permission_denied")
            ) {
              resetEditor();
              setSession(current);
              setScopeDenied(true);
              setReady(true);
              return;
            }
            throw error;
          }
        }
        if (controller.signal.aborted) return;
        setSession(current);
        setWorkspace(verified?.workspace ?? null);
        setSnapshot(verified);
        if (verified) acceptEditor(verified);
        else resetEditor();
        if (owned) {
          commandRef.current = null;
          setAttempt(null);
          setFailed(false);
        } else if (commandRef.current) {
          setFailed(true);
        }
        setReady(true);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof WorkspaceError && error.code === "not_found") {
          resetEditor();
          setScopeDenied(true);
          setReady(true);
          return;
        }
        if (
          (error instanceof WorkspaceError || error instanceof SessionError) &&
          error.code === "authentication_required"
        ) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          window.location.replace("/sign-in");
        } else setFailed(true);
      }
    }
    void load();
  }, [conceal, resetEditor, acceptEditor]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) revalidate();
    });
    const hide = () => flushSync(conceal);
    const show = (event: PageTransitionEvent) => {
      if (event.persisted) revalidate();
    };
    const visibility = () => {
      if (document.visibilityState === "hidden") conceal();
      else revalidate();
    };
    window.addEventListener("workspace-authority-lost", revalidate);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      generation.current += 1;
      pending.current?.abort();
      window.removeEventListener("workspace-authority-lost", revalidate);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [conceal, revalidate]);

  useEffect(() => {
    if (!session) return;
    const expires = Math.min(
      Date.parse(session.idle_expires_at),
      Date.parse(session.absolute_expires_at),
    );
    const timer = window.setTimeout(
      revalidate,
      Math.max(0, expires - Date.parse(session.server_time)),
    );
    return () => window.clearTimeout(timer);
  }, [session, revalidate]);

  useEffect(() => {
    if (workspace && focusSaved.current) {
      heading.current?.focus();
      focusSaved.current = false;
    }
  }, [workspace]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (dispatching.current || deadline) return;
    const normalized = name.normalize("NFC").trim();
    if (
      !attempt &&
      (!normalized ||
        [...normalized].length > 120 ||
        /[\p{Cc}\p{Cs}\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u.test(
          normalized,
        ))
    ) {
      setInvalid(true);
      input.current?.focus();
      return;
    }
    const command = attempt ?? {
      name: normalized,
      default_locale: locale,
      key: crypto.randomUUID(),
    };
    const started = ++generation.current;
    commandRef.current = command;
    setAttempt(command);
    dispatching.current = true;
    setBusy(true);
    setFailed(false);
    try {
      await createWorkspace(locale, command);
      if (started !== generation.current) return;
      focusSaved.current = true;
      revalidate();
      commandRef.current = null;
      setAttempt(null);
      setDeadline(0);
    } catch (error) {
      if (started !== generation.current) return;
      if (
        error instanceof WorkspaceError &&
        error.code === "authentication_required"
      ) {
        commandRef.current = null;
        setAttempt(null);
        conceal();
        window.location.replace("/sign-in");
      } else if (
        error instanceof WorkspaceError &&
        (error.code === "workspace_already_owned" ||
          error.code === "idempotency_key_reused")
      ) {
        commandRef.current = null;
        setAttempt(null);
        revalidate();
      } else if (
        error instanceof WorkspaceError &&
        error.code === "validation_error"
      ) {
        commandRef.current = null;
        setAttempt(null);
        setInvalid(true);
        window.setTimeout(() => input.current?.focus(), 0);
      } else {
        setFailed(true);
        if (error instanceof WorkspaceError && error.retryAfter > 0)
          setDeadline(Date.now() + error.retryAfter * 1000);
      }
    } finally {
      if (started === generation.current) {
        dispatching.current = false;
        setBusy(false);
      }
    }
  }

  return (
    <section className="registration">
      <h1>{copy.heading}</h1>
      <p>
        <a href="/account">{copy.back}</a>
      </p>
      {!ready && !failed && <p role="status">{copy.loading}</p>}
      {ready && scopeDenied && (
        <p role="alert">{settingsMessages[locale].unavailable}</p>
      )}
      {ready && workspace && snapshot && (
        <>
          <h2 tabIndex={-1} ref={heading}>
            {copy.saved}
          </h2>
          <p>
            <bdi>{workspace.name}</bdi>
          </p>
          <p>
            {copy.identifier} <bdi>{workspace.id}</bdi>
          </p>
          <WorkspaceSettings locale={locale} editor={editor} />
          {session && (
            <>
              <WorkspaceProfile
                key={"profile:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceLocations
                key={"locations:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
                defaultTimeZone={workspace.time_zone}
              />
              <WorkspaceServices
                key={"services:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
                defaultCurrency={workspace.currency}
              />
              <WorkspaceProviders
                key={"providers:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceSchedule
                key={"schedule:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceAppointmentPolicy
                key={
                  "booking-policy:" + workspace.id + ":" + session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceAppointmentAvailability
                key={
                  "availability:" + workspace.id + ":" + session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceAppointmentRequests
                key={
                  "appointment-requests:" +
                  workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceAppointmentCalendar
                key={
                  "appointment-calendar:" +
                  workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceCustomers
                key={"customers:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceOnboarding
                key={"onboarding:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceCredentials
                key={"cred:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceWebhooks
                key={"webhooks:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceWebhookDeliveries
                key={"deliveries:" + workspace.id + ":" + session.account.email}
                locale={locale}
                workspace={workspace.id}
              />
              <WorkspaceDailySummary
                key={
                  "daily-summary:" + workspace.id + ":" + session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
              {planAccess && (
                <WorkspacePlanAccess
                  key={
                    "plan-access:" + workspace.id + ":" + session.account.email
                  }
                  locale={locale}
                  snapshot={planAccess}
                />
              )}
              <WorkspaceSupportAccess
                key={
                  "support-access:" + workspace.id + ":" + session.account.email
                }
                locale={locale}
                workspace={workspace.id}
              />
            </>
          )}
        </>
      )}
      {ready && !workspace && !scopeDenied && (
        <form onSubmit={(event) => void submit(event)} noValidate>
          <label>
            {copy.name}
            <input
              ref={input}
              value={name}
              disabled={busy}
              readOnly={!!attempt}
              aria-invalid={invalid}
              aria-describedby={invalid ? "workspace-error" : undefined}
              onChange={(event) => {
                setName(event.target.value);
                setInvalid(false);
              }}
            />
          </label>
          {invalid && (
            <p id="workspace-error" role="alert">
              {copy.invalid}
            </p>
          )}
          {failed && (
            <p role="alert">{deadline ? copy.waiting : copy.unavailable}</p>
          )}
          <button type="submit" disabled={busy || !!deadline}>
            {attempt ? copy.retry : copy.create}
          </button>
        </form>
      )}
      {failed && !ready && (
        <>
          <p role="alert">{copy.unavailable}</p>
          <button type="button" onClick={revalidate}>
            {copy.retry}
          </button>
        </>
      )}
    </section>
  );
}
