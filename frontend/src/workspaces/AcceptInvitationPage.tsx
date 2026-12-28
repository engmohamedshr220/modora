import { useEffect, useRef, useState, type FormEvent } from "react";
import { staffMessages, type Locale } from "../i18n/messages";
import { currentSession, type CurrentSession } from "../session/api";
import {
  acceptStaffInvitation,
  StaffApiError,
  type AcceptedInvitation,
} from "./staffApi";

const TOKEN_STORAGE_KEY = "modora.pending_invitation_token";
const TOKEN_PATTERN = /^msi_[A-Za-z0-9_-]{43}$/;

function readInitialToken(): string {
  try {
    const rawHash = window.location.hash;
    if (rawHash.startsWith("#")) {
      const params = new URLSearchParams(rawHash.slice(1));
      const hashToken = params.get("token")?.trim() ?? "";
      if (hashToken) {
        try {
          window.sessionStorage.setItem(TOKEN_STORAGE_KEY, hashToken);
        } catch {
          // Ignore storage failures in restricted contexts.
        }
        window.history.replaceState(null, "", "/accept-invitation");
        return hashToken;
      }
    }
    return window.sessionStorage.getItem(TOKEN_STORAGE_KEY) ?? "";
  } catch {
    return "";
  }
}

export function AcceptInvitationPage({ locale }: { locale: Locale }) {
  const copy = staffMessages[locale];
  const [token, setToken] = useState<string>(() => readInitialToken());
  const [session, setSession] = useState<CurrentSession | null>(null);
  const [sessionChecked, setSessionChecked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [accepted, setAccepted] = useState<AcceptedInvitation | null>(null);
  const attemptKeyRef = useRef<string | null>(null);
  const lastTokenRef = useRef<string>("");

  useEffect(() => {
    const controller = new AbortController();
    void currentSession(locale, controller.signal)
      .then((current) => {
        if (!controller.signal.aborted) {
          setSession(current);
          setSessionChecked(true);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setSession(null);
          setSessionChecked(true);
        }
      });
    return () => controller.abort();
  }, [locale]);

  function handleTokenChange(next: string) {
    setToken(next);
    setError("");
    try {
      const trimmed = next.trim();
      if (trimmed) {
        window.sessionStorage.setItem(TOKEN_STORAGE_KEY, trimmed);
      } else {
        window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      }
    } catch {
      // Ignore storage errors.
    }
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !session) return;
    const trimmed = token.trim();
    if (!TOKEN_PATTERN.test(trimmed)) {
      setError(copy.acceptValidation);
      return;
    }
    if (lastTokenRef.current !== trimmed || !attemptKeyRef.current) {
      lastTokenRef.current = trimmed;
      attemptKeyRef.current = crypto.randomUUID();
    }
    setBusy(true);
    setError("");
    try {
      const { result } = await acceptStaffInvitation(
        locale,
        trimmed,
        attemptKeyRef.current,
      );
      try {
        window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      } catch {
        // Ignore storage errors.
      }
      setAccepted(result);
    } catch (caught) {
      if (caught instanceof StaffApiError) {
        if (caught.code === "authentication_required") {
          setSession(null);
          setError(copy.acceptSignInPrompt);
        } else if (caught.code === "not_found") {
          setError(copy.acceptNotFound);
        } else if (caught.code === "invalid_state_transition") {
          setError(copy.acceptInvalidState);
        } else if (caught.code === "validation_error") {
          setError(copy.acceptValidation);
        } else if (caught.code === "rate_limited") {
          setError(copy.acceptRateLimited);
        } else {
          setError(copy.acceptUnavailable);
        }
      } else {
        setError(copy.acceptUnavailable);
      }
    } finally {
      setBusy(false);
    }
  }

  if (accepted) {
    return (
      <section className="registration">
        <h1>{copy.acceptSuccessHeading}</h1>
        <p role="status">
          {copy.acceptSuccessBody}{" "}
          <strong>
            <bdi>{accepted.workspace.name}</bdi>
          </strong>{" "}
          ({copy.roles[accepted.membership.role]}).
        </p>
        <div className="registration-actions">
          <a
            href={`/account/workspace?workspace=${encodeURIComponent(accepted.workspace.id)}`}
          >
            {copy.acceptOpenWorkspace}
          </a>
          <a href="/account">{copy.acceptBackAccount}</a>
        </div>
      </section>
    );
  }

  return (
    <section className="registration">
      <h1>{copy.acceptHeading}</h1>
      <p>{copy.acceptIntro}</p>

      {!sessionChecked && <p role="status">{copy.loading}</p>}

      {sessionChecked && !session && (
        <>
          <p role="status">{copy.acceptSignInPrompt}</p>
          <div className="registration-actions">
            <a href="/sign-in?next=%2Faccept-invitation">{copy.acceptSignIn}</a>
            <a href="/register?next=%2Faccept-invitation">
              {copy.acceptRegister}
            </a>
          </div>
        </>
      )}

      {sessionChecked && session && (
        <>
          <p>
            {copy.acceptSignedInAs}{" "}
            <strong>
              <bdi dir="ltr">{session.account.email}</bdi>
            </strong>
          </p>
          <form onSubmit={(event) => void submit(event)} noValidate>
            <label>
              {copy.acceptCodeLabel}
              <input
                type="text"
                dir="ltr"
                autoComplete="off"
                required
                maxLength={64}
                aria-describedby="accept-code-hint"
                value={token}
                disabled={busy}
                onChange={(event) => handleTokenChange(event.target.value)}
              />
            </label>
            <p id="accept-code-hint" className="profile-hint">
              {copy.acceptCodeHint}
            </p>
            {error && <p role="alert">{error}</p>}
            <button type="submit" disabled={busy}>
              {busy ? copy.acceptBusy : copy.acceptSubmit}
            </button>
          </form>
        </>
      )}
    </section>
  );
}
