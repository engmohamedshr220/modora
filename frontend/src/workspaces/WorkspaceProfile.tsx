import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { profileMessages, type Locale } from "../i18n/messages";
import {
  fetchProfile,
  fetchProfilePreview,
  ProfileError,
  publishProfile,
  saveProfile,
  unpublishProfile,
  type LocalizedText,
  type ProfileOffering,
  type ProfilePatch,
  type ProfileSnapshot,
} from "./catalogApi";

type FieldName =
  | "slug"
  | "display_name.en"
  | "display_name.ar"
  | "headline.en"
  | "headline.ar"
  | "bio.en"
  | "bio.ar";

const SLUG_PATTERN = /^(?=.{3,64}$)[a-z0-9]+(?:-[a-z0-9]+)*$/;

function buildLocalizedPayload(en: string, ar: string): LocalizedText {
  const result: LocalizedText = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

export function WorkspaceProfile({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = profileMessages[locale];
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [snapshot, setSnapshot] = useState<ProfileSnapshot | null>(null);
  const [slug, setSlug] = useState("");
  const [displayNameEn, setDisplayNameEn] = useState("");
  const [displayNameAr, setDisplayNameAr] = useState("");
  const [headlineEn, setHeadlineEn] = useState("");
  const [headlineAr, setHeadlineAr] = useState("");
  const [bioEn, setBioEn] = useState("");
  const [bioAr, setBioAr] = useState("");

  const [busy, setBusy] = useState(false);
  const [publishBusy, setPublishBusy] = useState(false);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [preview, setPreview] = useState<ProfileOffering | null>(null);
  const [confirmUnpublish, setConfirmUnpublish] = useState(false);
  const [lifecycleNotice, setLifecycleNotice] = useState<
    "publishedNotice" | "unpublishedNotice" | null
  >(null);
  const [lifecycleError, setLifecycleError] = useState<
    | "entitlement_required"
    | "publish_missing_items"
    | "invalid_state_transition"
    | "limited"
    | "unavailable"
    | null
  >(null);
  const [deadline, setDeadline] = useState(0);
  const [savedNotice, setSavedNotice] = useState(false);
  const [staleConflict, setStaleConflict] = useState(false);
  const [slugConflict, setSlugConflict] = useState(false);
  const [submitError, setSubmitError] = useState<
    "validation" | "limited" | "unavailable" | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});
  const [reloadTick, setReloadTick] = useState(0);

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const slugInput = useRef<HTMLInputElement>(null);
  const displayNameEnInput = useRef<HTMLInputElement>(null);
  const displayNameArInput = useRef<HTMLInputElement>(null);

  const applySnapshot = useCallback((next: ProfileSnapshot | null) => {
    setSnapshot(next);
    if (next) {
      setSlug(next.profile.slug);
      setDisplayNameEn(next.profile.display_name.en ?? "");
      setDisplayNameAr(next.profile.display_name.ar ?? "");
      setHeadlineEn(next.profile.headline.en ?? "");
      setHeadlineAr(next.profile.headline.ar ?? "");
      setBioEn(next.profile.bio.en ?? "");
      setBioAr(next.profile.bio.ar ?? "");
    } else {
      setSlug("");
      setDisplayNameEn("");
      setDisplayNameAr("");
      setHeadlineEn("");
      setHeadlineAr("");
      setBioEn("");
      setBioAr("");
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void fetchProfile(locale, workspace, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        applySnapshot(result);
        setStaleConflict(false);
        setSlugConflict(false);
        setFieldErrors({});
        setSubmitError(null);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof ProfileError &&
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

  function clearFieldError(field: FieldName) {
    setFieldErrors((prev) => {
      if (!(field in prev)) return prev;
      const next = { ...prev };
      delete next[field];
      return next;
    });
    if (field === "slug") setSlugConflict(false);
    setSavedNotice(false);
    setSubmitError(null);
  }

  function validateClient(): Partial<Record<FieldName, string>> {
    const errors: Partial<Record<FieldName, string>> = {};
    const trimmedSlug = slug.trim();
    if (!trimmedSlug || !SLUG_PATTERN.test(trimmedSlug)) {
      errors.slug = copy.invalidSlug;
    }
    if (!displayNameEn.trim() && !displayNameAr.trim()) {
      errors["display_name.en"] = copy.invalidDisplayName;
      errors["display_name.ar"] = copy.invalidDisplayName;
    }
    return errors;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setSavedNotice(false);
    setStaleConflict(false);
    setSlugConflict(false);
    setSubmitError(null);

    const clientErrors = validateClient();
    if (Object.keys(clientErrors).length > 0) {
      setFieldErrors(clientErrors);
      setSubmitError("validation");
      if (clientErrors.slug) slugInput.current?.focus();
      else if (locale === "ar") displayNameArInput.current?.focus();
      else displayNameEnInput.current?.focus();
      return;
    }

    const patch: ProfilePatch = {
      slug: slug.trim(),
      display_name: buildLocalizedPayload(displayNameEn, displayNameAr),
    };
    const headlinePayload = buildLocalizedPayload(headlineEn, headlineAr);
    if (snapshot !== null || Object.keys(headlinePayload).length > 0) {
      patch.headline = headlinePayload;
    }
    const bioPayload = buildLocalizedPayload(bioEn, bioAr);
    if (snapshot !== null || Object.keys(bioPayload).length > 0) {
      patch.bio = bioPayload;
    }

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      const updated = await saveProfile(
        locale,
        workspace,
        patch,
        snapshot?.etag ?? null,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applySnapshot(updated);
      setSavedNotice(true);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof ProfileError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setStaleConflict(true);
          return;
        }
        if (error.code === "conflict") {
          setSlugConflict(true);
          setFieldErrors({ slug: copy.slugConflict });
          slugInput.current?.focus();
          return;
        }
        if (error.code === "validation_error") {
          const mapped: Partial<Record<FieldName, string>> = {};
          for (const item of error.errors) {
            if (item.field === "slug") {
              mapped.slug = item.message || copy.invalidSlug;
            } else if (item.field === "display_name") {
              mapped["display_name.en"] =
                item.message || copy.invalidDisplayName;
              mapped["display_name.ar"] =
                item.message || copy.invalidDisplayName;
            } else if (item.field === "headline") {
              mapped["headline.en"] = item.message || copy.invalidField;
              mapped["headline.ar"] = item.message || copy.invalidField;
            } else if (item.field === "bio") {
              mapped["bio.en"] = item.message || copy.invalidField;
              mapped["bio.ar"] = item.message || copy.invalidField;
            } else if (
              item.field === "display_name.en" ||
              item.field === "display_name.ar" ||
              item.field === "headline.en" ||
              item.field === "headline.ar" ||
              item.field === "bio.en" ||
              item.field === "bio.ar"
            ) {
              mapped[item.field] = item.message || copy.invalidField;
            }
          }
          setFieldErrors(mapped);
          setSubmitError("validation");
          return;
        }
        if (error.code === "rate_limited") {
          setSubmitError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setSubmitError("unavailable");
    } finally {
      if (started === generation.current) {
        setBusy(false);
      }
    }
  }

  const status = snapshot?.profile.status ?? "draft";

  function triggerReload() {
    setLoading(true);
    setLoadError(false);
    setLifecycleError(null);
    setConfirmUnpublish(false);
    setReloadTick((tick) => tick + 1);
  }

  function localizedText(value: LocalizedText): string {
    return (
      value[locale]?.trim() ||
      (locale === "ar" ? value.en : value.ar)?.trim() ||
      ""
    );
  }

  async function handlePreview() {
    if (previewBusy || !snapshot) return;
    setLifecycleError(null);
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setPreviewBusy(true);
    try {
      const offering = await fetchProfilePreview(
        locale,
        workspace,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      setPreview(offering);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof ProfileError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      setLifecycleError("unavailable");
    } finally {
      if (started === generation.current) setPreviewBusy(false);
    }
  }

  async function handlePublish() {
    if (publishBusy || deadline || !snapshot) return;
    setSavedNotice(false);
    setLifecycleNotice(null);
    setLifecycleError(null);
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setPublishBusy(true);
    try {
      const updated = await publishProfile(
        locale,
        workspace,
        crypto.randomUUID(),
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applySnapshot(updated);
      setLifecycleNotice("publishedNotice");
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof ProfileError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "entitlement_required") {
          setLifecycleError("entitlement_required");
          return;
        }
        if (error.code === "validation_error") {
          setLifecycleError("publish_missing_items");
          return;
        }
        if (error.code === "invalid_state_transition") {
          setLifecycleError("invalid_state_transition");
          return;
        }
        if (error.code === "rate_limited") {
          setLifecycleError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setLifecycleError("unavailable");
    } finally {
      if (started === generation.current) setPublishBusy(false);
    }
  }

  async function handleUnpublish() {
    if (publishBusy || deadline || !snapshot) return;
    setSavedNotice(false);
    setLifecycleNotice(null);
    setLifecycleError(null);
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setPublishBusy(true);
    try {
      const updated = await unpublishProfile(
        locale,
        workspace,
        crypto.randomUUID(),
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applySnapshot(updated);
      setConfirmUnpublish(false);
      setLifecycleNotice("unpublishedNotice");
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof ProfileError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (error.code === "invalid_state_transition") {
          setConfirmUnpublish(false);
          setLifecycleError("invalid_state_transition");
          return;
        }
        if (error.code === "rate_limited") {
          setLifecycleError("limited");
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          return;
        }
      }
      setLifecycleError("unavailable");
    } finally {
      if (started === generation.current) setPublishBusy(false);
    }
  }

  return (
    <section className="workspace-profile" aria-labelledby="profile-heading">
      <div className="profile-header">
        <h2 id="profile-heading" tabIndex={-1}>
          {copy.heading}
        </h2>
        <span
          className="profile-status-badge"
          data-status={status}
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

      {!loading && !loadError && (
        <>
          {staleConflict && (
            <div className="profile-banner" role="alert">
              <p>{copy.staleConflict}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  onClick={() => setReloadTick((tick) => tick + 1)}
                >
                  {copy.reload}
                </button>
              </div>
            </div>
          )}

          {slugConflict && <p role="alert">{copy.slugConflict}</p>}

          {submitError === "validation" && (
            <p role="alert">{copy.validationSummary}</p>
          )}
          {submitError === "limited" && <p role="alert">{copy.limited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {savedNotice && <p role="status">{copy.saved}</p>}
          {lifecycleNotice && <p role="status">{copy[lifecycleNotice]}</p>}
          {lifecycleError === "entitlement_required" && (
            <div className="profile-banner" role="alert">
              <p>{copy.entitlementRequired}</p>
            </div>
          )}
          {lifecycleError === "publish_missing_items" && (
            <div className="profile-banner" role="alert">
              <p>{copy.publishMissingItems}</p>
            </div>
          )}
          {lifecycleError === "invalid_state_transition" && (
            <div className="profile-banner" role="alert">
              <p>{copy.invalidStateTransition}</p>
              <div className="registration-actions">
                <button type="button" onClick={triggerReload}>
                  {copy.reload}
                </button>
              </div>
            </div>
          )}
          {lifecycleError === "limited" && <p role="alert">{copy.limited}</p>}
          {lifecycleError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}

          {snapshot && status === "published" && (
            <p>
              {copy.publicLinkLabel}:{" "}
              <a href={`/p/${encodeURIComponent(snapshot.profile.slug)}`}>
                <bdi dir="ltr">{`/p/${snapshot.profile.slug}`}</bdi>
              </a>
            </p>
          )}

          {snapshot && (
            <div className="registration-actions">
              <button
                type="button"
                disabled={previewBusy || publishBusy}
                onClick={() => void handlePreview()}
              >
                {copy.preview}
              </button>
              {status === "draft" ? (
                <button
                  type="button"
                  disabled={publishBusy || !!deadline}
                  onClick={() => void handlePublish()}
                >
                  {publishBusy ? copy.publishing : copy.publish}
                </button>
              ) : (
                <button
                  type="button"
                  disabled={publishBusy || !!deadline}
                  onClick={() => setConfirmUnpublish(true)}
                >
                  {copy.unpublish}
                </button>
              )}
            </div>
          )}

          {confirmUnpublish && (
            <div className="profile-banner" role="alert">
              <p>{copy.unpublishNotice}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  disabled={publishBusy}
                  onClick={() => void handleUnpublish()}
                >
                  {publishBusy ? copy.unpublishing : copy.confirmUnpublish}
                </button>
                <button
                  type="button"
                  disabled={publishBusy}
                  onClick={() => setConfirmUnpublish(false)}
                >
                  {copy.cancelUnpublish}
                </button>
              </div>
            </div>
          )}

          {preview && (
            <div className="profile-preview" aria-label={copy.previewHeading}>
              <div className="profile-header">
                <h3>{copy.previewHeading}</h3>
                <button type="button" onClick={() => setPreview(null)}>
                  {copy.closePreview}
                </button>
              </div>
              <p>
                <strong>
                  <bdi>{localizedText(preview.profile.display_name)}</bdi>
                </strong>
              </p>
              {localizedText(preview.profile.headline) && (
                <p>
                  <bdi>{localizedText(preview.profile.headline)}</bdi>
                </p>
              )}
              {preview.locations.length > 0 && (
                <ul>
                  {preview.locations.map((loc) => (
                    <li key={loc.id}>
                      <bdi>{localizedText(loc.name)}</bdi> ({loc.time_zone})
                    </li>
                  ))}
                </ul>
              )}
              {preview.services.length > 0 && (
                <ul>
                  {preview.services.map((svc) => (
                    <li key={svc.id}>
                      <bdi>{localizedText(svc.name)}</bdi> —{" "}
                      {svc.duration_minutes}m
                      {svc.price_amount !== null
                        ? ` · ${svc.price_amount} ${svc.currency}`
                        : ""}
                    </li>
                  ))}
                </ul>
              )}
              {preview.providers.length > 0 && (
                <ul>
                  {preview.providers.map((prov) => (
                    <li key={prov.id}>
                      <bdi>{localizedText(prov.display_name)}</bdi>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <form onSubmit={(event) => void handleSubmit(event)} noValidate>
            <div>
              <label htmlFor="profile-slug">{copy.slug}</label>
              <p id="profile-slug-hint" className="profile-hint">
                {copy.slugHint}
              </p>
              <input
                id="profile-slug"
                ref={slugInput}
                dir="ltr"
                value={slug}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.slug)}
                aria-describedby={
                  fieldErrors.slug
                    ? "profile-slug-error profile-slug-hint"
                    : "profile-slug-hint"
                }
                onChange={(event) => {
                  setSlug(event.target.value);
                  clearFieldError("slug");
                }}
              />
              {fieldErrors.slug && (
                <p id="profile-slug-error" className="profile-field-error">
                  {fieldErrors.slug}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-display-name-en">
                {copy.displayNameEn}
              </label>
              <input
                id="profile-display-name-en"
                ref={displayNameEnInput}
                dir="ltr"
                lang="en"
                value={displayNameEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["display_name.en"])}
                aria-describedby={
                  fieldErrors["display_name.en"]
                    ? "profile-display-name-en-error"
                    : undefined
                }
                onChange={(event) => {
                  setDisplayNameEn(event.target.value);
                  clearFieldError("display_name.en");
                  clearFieldError("display_name.ar");
                }}
              />
              {fieldErrors["display_name.en"] && (
                <p
                  id="profile-display-name-en-error"
                  className="profile-field-error"
                >
                  {fieldErrors["display_name.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-display-name-ar">
                {copy.displayNameAr}
              </label>
              <input
                id="profile-display-name-ar"
                ref={displayNameArInput}
                dir="rtl"
                lang="ar"
                value={displayNameAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["display_name.ar"])}
                aria-describedby={
                  fieldErrors["display_name.ar"]
                    ? "profile-display-name-ar-error"
                    : undefined
                }
                onChange={(event) => {
                  setDisplayNameAr(event.target.value);
                  clearFieldError("display_name.ar");
                  clearFieldError("display_name.en");
                }}
              />
              {fieldErrors["display_name.ar"] && (
                <p
                  id="profile-display-name-ar-error"
                  className="profile-field-error"
                >
                  {fieldErrors["display_name.ar"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-headline-en">{copy.headlineEn}</label>
              <input
                id="profile-headline-en"
                dir="ltr"
                lang="en"
                value={headlineEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["headline.en"])}
                aria-describedby={
                  fieldErrors["headline.en"]
                    ? "profile-headline-en-error"
                    : undefined
                }
                onChange={(event) => {
                  setHeadlineEn(event.target.value);
                  clearFieldError("headline.en");
                }}
              />
              {fieldErrors["headline.en"] && (
                <p
                  id="profile-headline-en-error"
                  className="profile-field-error"
                >
                  {fieldErrors["headline.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-headline-ar">{copy.headlineAr}</label>
              <input
                id="profile-headline-ar"
                dir="rtl"
                lang="ar"
                value={headlineAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["headline.ar"])}
                aria-describedby={
                  fieldErrors["headline.ar"]
                    ? "profile-headline-ar-error"
                    : undefined
                }
                onChange={(event) => {
                  setHeadlineAr(event.target.value);
                  clearFieldError("headline.ar");
                }}
              />
              {fieldErrors["headline.ar"] && (
                <p
                  id="profile-headline-ar-error"
                  className="profile-field-error"
                >
                  {fieldErrors["headline.ar"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-bio-en">{copy.bioEn}</label>
              <textarea
                id="profile-bio-en"
                dir="ltr"
                lang="en"
                value={bioEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["bio.en"])}
                aria-describedby={
                  fieldErrors["bio.en"] ? "profile-bio-en-error" : undefined
                }
                onChange={(event) => {
                  setBioEn(event.target.value);
                  clearFieldError("bio.en");
                }}
              />
              {fieldErrors["bio.en"] && (
                <p id="profile-bio-en-error" className="profile-field-error">
                  {fieldErrors["bio.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="profile-bio-ar">{copy.bioAr}</label>
              <textarea
                id="profile-bio-ar"
                dir="rtl"
                lang="ar"
                value={bioAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["bio.ar"])}
                aria-describedby={
                  fieldErrors["bio.ar"] ? "profile-bio-ar-error" : undefined
                }
                onChange={(event) => {
                  setBioAr(event.target.value);
                  clearFieldError("bio.ar");
                }}
              />
              {fieldErrors["bio.ar"] && (
                <p id="profile-bio-ar-error" className="profile-field-error">
                  {fieldErrors["bio.ar"]}
                </p>
              )}
            </div>

            <div className="registration-actions">
              <button type="submit" disabled={busy || !!deadline}>
                {busy ? copy.saving : copy.save}
              </button>
            </div>
          </form>
        </>
      )}
    </section>
  );
}
