import { useCallback, useEffect, useRef, useState } from "react";
import { onboardingMessages, type Locale } from "../i18n/messages";
import {
  confirmOnboarding,
  ELIGIBLE_MODULES,
  fetchOnboarding,
  ONBOARDING_STEPS,
  OnboardingError,
  saveOnboarding,
  type ModuleCode,
  type OnboardingSnapshot,
  type OnboardingStep,
} from "./onboardingApi";

export function WorkspaceOnboarding({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = onboardingMessages[locale];

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [snapshot, setSnapshot] = useState<OnboardingSnapshot | null>(null);
  const [currentStep, setCurrentStep] = useState<OnboardingStep>("profile");
  const [selectedModules, setSelectedModules] = useState<ModuleCode[]>([
    "professional_profile",
    "service_catalog",
  ]);
  const [note, setNote] = useState("");

  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<"draftSaved" | "confirmedNotice" | null>(
    null,
  );
  const [staleConflict, setStaleConflict] = useState(false);
  const [alreadyConfirmed, setAlreadyConfirmed] = useState(false);
  const [errorCode, setErrorCode] = useState<
    "noModules" | "limited" | "unavailable" | null
  >(null);
  const [reloadTick, setReloadTick] = useState(0);

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);

  const applySnapshot = useCallback((next: OnboardingSnapshot) => {
    setSnapshot(next);
    setCurrentStep(next.onboarding.current_step);
    setSelectedModules(next.onboarding.selected_modules);
    const rawNote = next.onboarding.draft_payload.note;
    setNote(typeof rawNote === "string" ? rawNote : "");
    setStaleConflict(false);
    setAlreadyConfirmed(false);
    setErrorCode(null);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchOnboarding(locale, workspace, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        applySnapshot(result);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof OnboardingError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, reloadTick, applySnapshot]);

  useEffect(() => {
    const abortAll = () => {
      generation.current += 1;
      pending.current?.abort();
    };
    window.addEventListener("pagehide", abortAll);
    window.addEventListener("workspace-authority-lost", abortAll);
    return () => {
      abortAll();
      window.removeEventListener("pagehide", abortAll);
      window.removeEventListener("workspace-authority-lost", abortAll);
    };
  }, []);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  function triggerReload() {
    setLoading(true);
    setLoadError(false);
    setReloadTick((tick) => tick + 1);
  }

  function toggleModule(code: ModuleCode) {
    setSelectedModules((prev) =>
      prev.includes(code)
        ? prev.filter((item) => item !== code)
        : [...prev, code],
    );
    setNotice(null);
    setErrorCode(null);
  }

  async function handleSaveDraft() {
    if (busy || confirming || deadline || isConfirmed) return;
    setNotice(null);
    setStaleConflict(false);
    setAlreadyConfirmed(false);
    setErrorCode(null);

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);

    try {
      const updated = await saveOnboarding(
        locale,
        workspace,
        {
          current_step: currentStep,
          selected_modules: selectedModules,
          draft_payload: note.trim() ? { note: note.trim() } : {},
          key: crypto.randomUUID(),
        },
        snapshot?.etag ?? null,
        snapshot?.onboarding.version ?? 0,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applySnapshot(updated);
      setNotice("draftSaved");
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof OnboardingError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "invalid_state_transition") {
          setAlreadyConfirmed(true);
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setStaleConflict(true);
          return;
        }
        if (error.code === "rate_limited") {
          setErrorCode("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setErrorCode("unavailable");
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  async function handleConfirm() {
    if (busy || confirming || deadline || isConfirmed) return;
    setNotice(null);
    setStaleConflict(false);
    setAlreadyConfirmed(false);
    setErrorCode(null);

    if (selectedModules.length === 0) {
      setErrorCode("noModules");
      return;
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setConfirming(true);

    try {
      const confirmed = await confirmOnboarding(
        locale,
        workspace,
        selectedModules,
        crypto.randomUUID(),
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applySnapshot(confirmed);
      setNotice("confirmedNotice");
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof OnboardingError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "invalid_state_transition") {
          setAlreadyConfirmed(true);
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setStaleConflict(true);
          return;
        }
        if (error.code === "rate_limited") {
          setErrorCode("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setErrorCode("unavailable");
    } finally {
      if (started === generation.current) setConfirming(false);
    }
  }

  const status = snapshot?.onboarding.status ?? "in_progress";
  const isConfirmed = status === "confirmed";

  return (
    <section
      className="workspace-onboarding"
      aria-labelledby="onboarding-heading"
    >
      <div className="profile-header">
        <h2 id="onboarding-heading" tabIndex={-1}>
          {copy.heading}
        </h2>
        <span
          className="profile-status-badge"
          data-status={isConfirmed ? "published" : "draft"}
          aria-label={`${copy.statusLabel}: ${copy[status]}`}
        >
          {copy[status]}
        </span>
      </div>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && loadError && (
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={triggerReload}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !loadError && snapshot && (
        <>
          {staleConflict && (
            <div className="profile-banner" role="alert">
              <p>{copy.staleConflict}</p>
              <div className="registration-actions">
                <button type="button" onClick={triggerReload}>
                  {copy.reload}
                </button>
              </div>
            </div>
          )}

          {alreadyConfirmed && (
            <div className="profile-banner" role="alert">
              <p>{copy.alreadyConfirmed}</p>
              <div className="registration-actions">
                <button type="button" onClick={triggerReload}>
                  {copy.reload}
                </button>
              </div>
            </div>
          )}

          {errorCode === "noModules" && (
            <p role="alert">{copy.noModulesSelected}</p>
          )}
          {errorCode === "limited" && <p role="alert">{copy.limited}</p>}
          {errorCode === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {notice && <p role="status">{copy[notice]}</p>}

          <nav aria-label={copy.stepsLabel} className="onboarding-steps">
            {ONBOARDING_STEPS.map((step) => (
              <button
                key={step}
                type="button"
                aria-current={currentStep === step ? "step" : undefined}
                disabled={isConfirmed || busy || confirming}
                onClick={() => {
                  setCurrentStep(step);
                  setNotice(null);
                }}
              >
                {copy.steps[step]}
              </button>
            ))}
          </nav>

          <fieldset>
            <legend>{copy.modulesLegend}</legend>
            {ELIGIBLE_MODULES.map((code) => (
              <div key={code}>
                <label className="location-checkbox">
                  <input
                    type="checkbox"
                    checked={selectedModules.includes(code)}
                    disabled={isConfirmed || busy || confirming}
                    onChange={() => toggleModule(code)}
                  />
                  <span>
                    {code === "professional_profile"
                      ? copy.moduleProfile
                      : copy.moduleCatalog}
                  </span>
                </label>
                <p className="profile-hint">
                  {code === "professional_profile"
                    ? copy.moduleProfileDesc
                    : copy.moduleCatalogDesc}
                </p>
              </div>
            ))}
          </fieldset>

          <div>
            <label htmlFor="onboarding-note">{copy.noteLabel}</label>
            <textarea
              id="onboarding-note"
              value={note}
              disabled={isConfirmed || busy || confirming}
              onChange={(event) => {
                setNote(event.target.value);
                setNotice(null);
              }}
            />
          </div>

          <div className="registration-actions">
            <button
              type="button"
              disabled={isConfirmed || busy || confirming || !!deadline}
              onClick={() => void handleSaveDraft()}
            >
              {busy ? copy.saving : copy.saveDraft}
            </button>
            <button
              type="button"
              disabled={isConfirmed || busy || confirming || !!deadline}
              onClick={() => void handleConfirm()}
            >
              {confirming ? copy.confirming : copy.confirm}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
