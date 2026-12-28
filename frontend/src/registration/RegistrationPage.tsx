import { useEffect, useState, type FormEvent } from "react";
import {
  registrationMessages,
  sessionMessages,
  type Locale,
} from "../i18n/messages";
import { register, RegistrationError } from "./api";

export function RegistrationPage({ locale }: { locale: Locale }) {
  const copy = registrationMessages[locale];
  const next = new URLSearchParams(window.location.search).get("next");
  const signInHref =
    next === "/accept-invitation"
      ? "/sign-in?next=%2Faccept-invitation"
      : "/sign-in";
  const [step, setStep] = useState<"email" | "verify" | "done">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<RegistrationError | null>(null);
  const [sent, setSent] = useState(false);
  const [until, setUntil] = useState(0);
  const [now, setNow] = useState(0);
  const remaining = Math.max(0, Math.ceil((until - now) / 1000));

  useEffect(() => {
    if (!until) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [until]);

  function cooldown(seconds: number) {
    const time = Date.now();
    setNow(time);
    setUntil(time + seconds * 1000);
  }

  async function submit(operation: "request" | "resend" | "complete") {
    if (busy) return;
    setBusy(true);
    setError(null);
    setSent(false);
    try {
      await register(
        operation,
        locale,
        operation === "complete" ? { email, code, password } : { email },
      );
      if (operation === "complete") {
        setCode("");
        setPassword("");
        setStep("done");
      } else {
        setCode("");
        setPassword("");
        setStep("verify");
        setSent(true);
        cooldown(60);
      }
    } catch (caught) {
      const failure =
        caught instanceof RegistrationError
          ? caught
          : new RegistrationError("transport_error");
      setError(failure);
      if (failure.retryAfter) cooldown(failure.retryAfter);
    } finally {
      setBusy(false);
    }
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    void submit(step === "email" ? "request" : "complete");
  }

  function correctEmail() {
    setCode("");
    setPassword("");
    setError(null);
    setSent(false);
    setUntil(0);
    setStep("email");
  }

  function errorText() {
    if (!error) return "";
    if (error.code === "rate_limited") return copy.wait;
    if (error.code === "invalid_verification") return copy.invalid;
    if (error.code === "validation_error")
      return error.field === "password" ? copy.passwordError : copy.emailError;
    if (error.code === "service_unavailable") return copy.unavailable;
    return copy.failure;
  }

  if (step === "done") {
    return (
      <section className="registration">
        <h1>{copy.verified}</h1>
        <p role="status">{copy.done}</p>
        <p>
          <a href={signInHref}>{sessionMessages[locale].signIn}</a>
        </p>
        <a href="/">{copy.home}</a>
      </section>
    );
  }

  return (
    <section className="registration">
      <h1>{copy.heading}</h1>
      <form onSubmit={onSubmit} noValidate>
        {step === "email" ? (
          <label>
            {copy.email}
            <input
              type="text"
              inputMode="email"
              autoComplete="email"
              dir="ltr"
              required
              maxLength={254}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
            />
          </label>
        ) : (
          <>
            <p>
              <bdi>{email}</bdi>
            </p>
            <label>
              {copy.code}
              <input
                type="text"
                dir="ltr"
                autoComplete="one-time-code"
                required
                maxLength={64}
                value={code}
                onChange={(event) => setCode(event.target.value)}
              />
            </label>
            <label>
              {copy.password}
              <input
                type="password"
                autoComplete="new-password"
                required
                maxLength={256}
                aria-describedby="password-guidance"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </label>
            <p id="password-guidance">{copy.guidance}</p>
          </>
        )}
        {error && (
          <p role="alert">
            {errorText()}
            {remaining > 0 && ` (${remaining}s)`}
          </p>
        )}
        {sent && <p role="status">{copy.sent}</p>}
        <button
          type="submit"
          disabled={busy || (step === "email" && remaining > 0)}
        >
          {busy ? copy.busy : step === "email" ? copy.request : copy.complete}
        </button>
        {step === "verify" && (
          <div className="registration-actions">
            <button
              type="button"
              disabled={busy || remaining > 0}
              onClick={() => void submit("resend")}
            >
              {copy.resend}
              {remaining > 0 && ` (${remaining}s)`}
            </button>
            <button type="button" disabled={busy} onClick={correctEmail}>
              {copy.correct}
            </button>
          </div>
        )}
      </form>
    </section>
  );
}
