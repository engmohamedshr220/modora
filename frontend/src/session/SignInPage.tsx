import { useEffect, useState, type FormEvent } from "react";
import {
  recoveryMessages,
  sessionMessages,
  type Locale,
} from "../i18n/messages";
import { currentSession, SessionError, signIn } from "./api";

export function SignInPage({ locale }: { locale: Locale }) {
  const copy = sessionMessages[locale];
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const next = new URLSearchParams(window.location.search).get("next");
  const returnPath =
    next &&
    (next === "/accept-invitation" ||
      /^\/p\/[a-z0-9][a-z0-9-]{0,62}\/?$/i.test(next))
      ? next
      : "/account";

  useEffect(() => {
    const controller = new AbortController();
    void currentSession(locale, controller.signal)
      .then((session) => {
        if (session && !controller.signal.aborted)
          window.location.replace(returnPath);
      })
      .catch(() => {
        // The form remains available when the passive check is unavailable.
      });
    return () => controller.abort();
  }, [locale, returnPath]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await signIn(locale, email, password);
      setPassword("");
      window.location.assign(returnPath);
    } catch (caught) {
      if (
        caught instanceof SessionError &&
        caught.code === "session_already_active"
      ) {
        try {
          if (await currentSession(locale)) {
            setPassword("");
            window.location.assign(returnPath);
            return;
          }
        } catch {
          // Show the same recoverable failure below.
        }
      }
      setError(
        caught instanceof SessionError && caught.code === "invalid_credentials"
          ? copy.invalid
          : caught instanceof SessionError && caught.code === "rate_limited"
            ? copy.limited
            : copy.failure,
      );
      setPassword("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="registration">
      <h1>{copy.signIn}</h1>
      <form onSubmit={(event) => void submit(event)}>
        <label>
          {copy.email}
          <input
            type="text"
            inputMode="email"
            autoComplete="username"
            dir="ltr"
            required
            maxLength={254}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
          />
        </label>
        <label>
          {copy.password}
          <input
            type="password"
            autoComplete="current-password"
            required
            maxLength={256}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button type="submit" disabled={busy}>
          {busy ? copy.busy : copy.signIn}
        </button>
      </form>
      <p>
        <a href="/recover-account">{recoveryMessages[locale].link}</a>
      </p>
    </section>
  );
}
