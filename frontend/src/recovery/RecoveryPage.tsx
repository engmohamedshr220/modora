import { useEffect, useRef, useState, type FormEvent } from "react";
import { recoveryMessages, type Locale } from "../i18n/messages";
import { completeRecovery, RecoveryError, requestRecovery } from "./api";

export function RecoveryPage({ locale }: { locale: Locale }) {
  const copy = recoveryMessages[locale];
  const [step, setStep] = useState<"email" | "reset" | "done">("email");
  const [email, setEmail] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState<
    | "limited"
    | "invalid"
    | "mismatch"
    | "passwordError"
    | "emailError"
    | "failure"
    | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [availableAt, setAvailableAt] = useState(0);
  const [now, setNow] = useState(Date.now);
  const active = useRef<AbortController | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const first = useRef(true);

  useEffect(() => () => active.current?.abort(), []);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    heading.current?.focus();
  }, [step]);
  useEffect(() => {
    if (!availableAt) return;
    const timer = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(timer);
  }, [availableAt]);

  function clearSecrets() {
    setCode("");
    setPassword("");
    setConfirmation("");
  }

  function edit() {
    active.current?.abort();
    active.current = null;
    setBusy(false);
    setError(null);
    setAvailableAt(0);
    clearSecrets();
    setStep("email");
  }

  async function submit(event?: FormEvent, resend = false) {
    event?.preventDefault();
    if (active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setError(null);
    try {
      if (step === "email" || resend) {
        await requestRecovery(locale, email, resend, controller.signal);
        if (controller.signal.aborted) return;
        setNow(Date.now());
        setAvailableAt(Date.now() + 60000);
        if (!resend) setStep("reset");
      } else {
        await completeRecovery(
          locale,
          email,
          code,
          password,
          confirmation,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        clearSecrets();
        setStep("done");
      }
    } catch (caught) {
      if (controller.signal.aborted) return;
      if (caught instanceof RecoveryError) {
        if (caught.code === "rate_limited") {
          setError("limited");
          if (caught.retryAfter) {
            setNow(Date.now());
            setAvailableAt(Date.now() + caught.retryAfter * 1000);
          }
        } else {
          const messages = {
            invalid_recovery_code: "invalid",
            password_confirmation_mismatch: "mismatch",
            invalid_recovery_password: "passwordError",
            validation_error: "emailError",
          } as const;
          setError(
            caught.code in messages
              ? messages[caught.code as keyof typeof messages]
              : "failure",
          );
        }
      } else setError("failure");
    } finally {
      if (active.current === controller) {
        active.current = null;
        setBusy(false);
      }
    }
  }

  const seconds = Math.max(0, Math.ceil((availableAt - now) / 1000));
  return (
    <section className="registration">
      <h1 ref={heading} tabIndex={-1}>
        {step === "done" ? copy.success : copy.heading}
      </h1>
      {step === "done" ? (
        <>
          <p role="status">{copy.done}</p>
          <a href="/sign-in">{copy.signIn}</a>
        </>
      ) : (
        <>
          {step === "reset" && <p role="status">{copy.sent}</p>}
          <form onSubmit={(event) => void submit(event)}>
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
                <label>
                  {copy.code}
                  <input
                    dir="ltr"
                    autoComplete="one-time-code"
                    required
                    maxLength={64}
                    value={code}
                    onChange={(event) => setCode(event.target.value)}
                  />
                </label>
                <p>{copy.guidance}</p>
                <label>
                  {copy.password}
                  <input
                    type="password"
                    autoComplete="new-password"
                    required
                    maxLength={256}
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                  />
                </label>
                <label>
                  {copy.confirmation}
                  <input
                    type="password"
                    autoComplete="new-password"
                    required
                    maxLength={256}
                    value={confirmation}
                    onChange={(event) => setConfirmation(event.target.value)}
                  />
                </label>
              </>
            )}
            {error && <p role="alert">{copy[error]}</p>}
            <button type="submit" disabled={busy}>
              {busy
                ? copy.busy
                : step === "email"
                  ? copy.request
                  : copy.complete}
            </button>
          </form>
          {step === "reset" && (
            <div>
              <button
                type="button"
                disabled={busy || seconds > 0}
                onClick={() => void submit(undefined, true)}
              >
                {copy.resend}
              </button>
              {seconds > 0 && (
                <p>
                  {copy.wait} {seconds}
                </p>
              )}
              <button type="button" onClick={edit}>
                {copy.edit}
              </button>
            </div>
          )}
          <p>
            <a href="/sign-in">{copy.signIn}</a>
          </p>
        </>
      )}
    </section>
  );
}
