import { flushSync } from "react-dom";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  organizationMessages,
  sessionMessages,
  staffMessages,
  workspaceMessages,
  type Locale,
} from "../i18n/messages";
import {
  listAccessibleWorkspaces,
  type AccessibleWorkspaceItem,
} from "../workspaces/staffApi";
import {
  currentSession,
  recordActivity,
  revokeSession,
  SessionError,
  type CurrentSession,
} from "./api";

export function AccountPage({ locale }: { locale: Locale }) {
  const copy = sessionMessages[locale];
  const staffCopy = staffMessages[locale];
  const orgCopy = organizationMessages[locale];
  const [session, setSession] = useState<CurrentSession | null>(null);
  const [workspaces, setWorkspaces] = useState<AccessibleWorkspaceItem[]>([]);
  const [failed, setFailed] = useState(false);
  const [actionFailed, setActionFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const mutation = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);

  const check = useCallback(() => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    void currentSession(locale, controller.signal)
      .then((current) => {
        if (controller.signal.aborted) return;
        if (!current) {
          window.location.replace("/sign-in");
          return;
        }
        setSession(current);
        setFailed(false);
        void listAccessibleWorkspaces(locale, { signal: controller.signal })
          .then((page) => {
            if (!controller.signal.aborted) setWorkspaces(page.results);
          })
          .catch(() => {
            if (!controller.signal.aborted) setWorkspaces([]);
          });
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
  }, [locale]);

  const revalidate = useCallback(() => {
    generation.current += 1;
    pending.current?.abort();
    setSession(null);
    setWorkspaces([]);
    setFailed(false);
    if (document.visibilityState !== "hidden") check();
  }, [check]);

  useEffect(() => {
    check();
    const visibility = () => revalidate();
    const hide = () => {
      generation.current += 1;
      pending.current?.abort();
      flushSync(() => {
        setSession(null);
        setWorkspaces([]);
      });
    };
    const show = (event: PageTransitionEvent) => {
      if (event.persisted) revalidate();
    };
    const focus = () => revalidate();
    document.addEventListener("visibilitychange", visibility);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    window.addEventListener("focus", focus);
    return () => {
      generation.current += 1;
      pending.current?.abort();
      document.removeEventListener("visibilitychange", visibility);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      window.removeEventListener("focus", focus);
    };
  }, [check, revalidate]);

  useEffect(() => {
    if (!session) return;
    const deadline = Math.min(
      Date.parse(session.idle_expires_at),
      Date.parse(session.absolute_expires_at),
    );
    const delay = Math.max(0, deadline - Date.parse(session.server_time));
    const timer = window.setTimeout(revalidate, delay);
    return () => window.clearTimeout(timer);
  }, [session, revalidate]);

  async function staySignedIn() {
    if (mutation.current) return;
    mutation.current = true;
    const started = generation.current;
    setBusy(true);
    setActionFailed(false);
    try {
      const current = await recordActivity(locale);
      if (started === generation.current) setSession(current);
    } catch (error) {
      if (started === generation.current) {
        if (
          error instanceof SessionError &&
          error.code === "authentication_required"
        )
          revalidate();
        else setActionFailed(true);
      }
    } finally {
      mutation.current = false;
      setBusy(false);
    }
  }

  async function signOut(all: boolean) {
    if (mutation.current) return;
    dialog.current?.close();
    mutation.current = true;
    setBusy(true);
    setActionFailed(false);
    try {
      await revokeSession(locale, all);
      generation.current += 1;
      pending.current?.abort();
      flushSync(() => setSession(null));
      window.location.replace("/sign-in");
    } catch (error) {
      if (
        error instanceof SessionError &&
        error.code === "authentication_required"
      )
        revalidate();
      else setActionFailed(true);
    } finally {
      mutation.current = false;
      setBusy(false);
    }
  }

  return (
    <section className="registration">
      <h1>{copy.account}</h1>
      {session && (
        <>
          <p>
            <bdi>{session.account.email}</bdi>
          </p>
          <p>
            <a href="/account/workspace">{workspaceMessages[locale].link}</a>
          </p>
          {workspaces.length > 0 && (
            <section aria-labelledby="accessible-workspaces-heading">
              <h2 id="accessible-workspaces-heading">
                {staffCopy.workspacesHeading}
              </h2>
              <ul className="location-list">
                {workspaces.map((item) => (
                  <li key={item.workspace.id} className="location-card">
                    <div className="location-card-header">
                      <bdi>{item.workspace.name}</bdi>
                      <div className="location-badges">
                        <span className="location-badge">
                          {staffCopy.roles[item.membership.role]}
                        </span>
                        {(item.membership.branch_id ||
                          item.membership.department_id) && (
                          <span className="location-badge">
                            {item.membership.department_id
                              ? orgCopy.scopeDepartment
                              : orgCopy.scopeBranch}
                          </span>
                        )}
                      </div>
                    </div>
                    <a
                      href={`/account/workspace?workspace=${encodeURIComponent(item.workspace.id)}`}
                    >
                      {staffCopy.openWorkspace}
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          )}
          <div className="registration-actions">
            <button
              type="button"
              disabled={busy}
              onClick={() => void staySignedIn()}
            >
              {copy.stay}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => void signOut(false)}
            >
              {copy.signOut}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => dialog.current?.showModal()}
            >
              {copy.signOutAll}
            </button>
          </div>
          <dialog
            ref={dialog}
            aria-labelledby="sign-out-title"
            aria-describedby="sign-out-description"
          >
            <h2 id="sign-out-title">{copy.confirmTitle}</h2>
            <p id="sign-out-description">{copy.confirmText}</p>
            <div className="registration-actions">
              <button type="button" onClick={() => dialog.current?.close()}>
                {copy.cancel}
              </button>
              <button type="button" onClick={() => void signOut(true)}>
                {copy.confirm}
              </button>
            </div>
          </dialog>
        </>
      )}
      {actionFailed && <p role="alert">{copy.failure}</p>}
      {failed && (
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
