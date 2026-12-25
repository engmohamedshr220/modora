import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  serviceMessages,
  settingsMessages,
  type Locale,
} from "../i18n/messages";
import {
  CatalogError,
  createService,
  getService,
  listServices,
  updateService,
  type BookingModel,
  type LocalizedText,
  type ServicePage,
  type ServiceRecord,
} from "./catalogApi";
import { settingChoices } from "./useWorkspaceSettings";

type FieldName =
  | "name.en"
  | "name.ar"
  | "description.en"
  | "description.ar"
  | "booking_model"
  | "duration_minutes"
  | "price_amount"
  | "currency";

const PRICE_PATTERN = /^\d+(?:\.\d{1,2})?$/;
const CURRENCY_PATTERN = /^[A-Z]{3}$/;

function buildLocalizedPayload(en: string, ar: string): LocalizedText {
  const result: LocalizedText = {};
  const trimmedEn = en.trim();
  const trimmedAr = ar.trim();
  if (trimmedEn) result.en = trimmedEn;
  if (trimmedAr) result.ar = trimmedAr;
  return result;
}

function localizedLabel(value: LocalizedText, locale: Locale): string {
  const primary = value[locale]?.trim();
  if (primary) return primary;
  const fallback = (locale === "ar" ? value.en : value.ar)?.trim();
  return fallback || "";
}

export function WorkspaceServices({
  locale,
  workspace,
  defaultCurrency = "EGP",
}: {
  locale: Locale;
  workspace: string;
  defaultCurrency?: string;
}) {
  const copy = serviceMessages[locale];
  const currencyLabels = settingsMessages[locale].options;

  const [page, setPage] = useState<ServicePage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editingEtag, setEditingEtag] = useState<string | null>(null);
  const [nameEn, setNameEn] = useState("");
  const [nameAr, setNameAr] = useState("");
  const [descriptionEn, setDescriptionEn] = useState("");
  const [descriptionAr, setDescriptionAr] = useState("");
  const [bookingModel, setBookingModel] = useState<BookingModel>("appointment");
  const [durationMinutes, setDurationMinutes] = useState("30");
  const [priceAmount, setPriceAmount] = useState("");
  const [currency, setCurrency] = useState(defaultCurrency);
  const [isActive, setIsActive] = useState(true);
  const [isPublic, setIsPublic] = useState(true);

  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);
  const [notice, setNotice] = useState<"created" | "saved" | null>(null);
  const [staleConflict, setStaleConflict] = useState(false);
  const [restrictionError, setRestrictionError] = useState<
    "entitlement_required" | "plan_limit_reached" | null
  >(null);
  const [submitError, setSubmitError] = useState<
    "validation" | "limited" | "unavailable" | null
  >(null);
  const [fieldErrors, setFieldErrors] = useState<
    Partial<Record<FieldName, string>>
  >({});

  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const nameEnInput = useRef<HTMLInputElement>(null);
  const nameArInput = useRef<HTMLInputElement>(null);

  const resetForm = useCallback(() => {
    setEditingId(null);
    setEditingEtag(null);
    setNameEn("");
    setNameAr("");
    setDescriptionEn("");
    setDescriptionAr("");
    setBookingModel("appointment");
    setDurationMinutes("30");
    setPriceAmount("");
    setCurrency(defaultCurrency);
    setIsActive(true);
    setIsPublic(true);
    setFieldErrors({});
    setStaleConflict(false);
    setRestrictionError(null);
    setSubmitError(null);
  }, [defaultCurrency]);

  const applyRecordToForm = useCallback(
    (record: ServiceRecord, etag: string) => {
      setEditingId(record.id);
      setEditingEtag(etag);
      setNameEn(record.name.en ?? "");
      setNameAr(record.name.ar ?? "");
      setDescriptionEn(record.description.en ?? "");
      setDescriptionAr(record.description.ar ?? "");
      setBookingModel(record.booking_model);
      setDurationMinutes(String(record.duration_minutes));
      setPriceAmount(record.price_amount ?? "");
      setCurrency(record.currency);
      setIsActive(record.is_active);
      setIsPublic(record.is_public);
      setFieldErrors({});
      setStaleConflict(false);
      setRestrictionError(null);
      setSubmitError(null);
      setNotice(null);
    },
    [],
  );

  useEffect(() => {
    const controller = new AbortController();
    void listServices(locale, workspace, { cursor }, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setPage(result);
        setLoadError(false);
        setLoading(false);
      })
      .catch((error) => {
        if (controller.signal.aborted) return;
        if (
          error instanceof CatalogError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setLoadError(true);
        setLoading(false);
      });
    return () => controller.abort();
  }, [locale, workspace, cursor, revision]);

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
    setNotice(null);
    setSubmitError(null);
  }

  function triggerReloadList() {
    setLoading(true);
    setLoadError(false);
    setRevision((value) => value + 1);
  }

  async function startEdit(id: string) {
    if (busy) return;
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setSubmitError(null);
    setRestrictionError(null);
    setNotice(null);
    try {
      const snapshot = await getService(
        locale,
        workspace,
        id,
        controller.signal,
      );
      if (started !== generation.current || controller.signal.aborted) return;
      applyRecordToForm(snapshot.service, snapshot.etag);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (
        error instanceof CatalogError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
        return;
      }
      setSubmitError("unavailable");
    } finally {
      if (started === generation.current) setBusy(false);
    }
  }

  function validateClient(): Partial<Record<FieldName, string>> {
    const errors: Partial<Record<FieldName, string>> = {};
    if (!nameEn.trim() && !nameAr.trim()) {
      errors["name.en"] = copy.invalidName;
      errors["name.ar"] = copy.invalidName;
    }
    const parsedDuration = Number(durationMinutes);
    if (
      !durationMinutes.trim() ||
      !Number.isInteger(parsedDuration) ||
      parsedDuration < 5 ||
      parsedDuration > 1440
    ) {
      errors.duration_minutes = copy.invalidDuration;
    }
    const trimmedPrice = priceAmount.trim();
    if (trimmedPrice && !PRICE_PATTERN.test(trimmedPrice)) {
      errors.price_amount = copy.invalidPrice;
    }
    if (!CURRENCY_PATTERN.test(currency.trim())) {
      errors.currency = copy.invalidCurrency;
    }
    return errors;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;

    setNotice(null);
    setStaleConflict(false);
    setRestrictionError(null);
    setSubmitError(null);

    const clientErrors = validateClient();
    if (Object.keys(clientErrors).length > 0) {
      setFieldErrors(clientErrors);
      setSubmitError("validation");
      if (clientErrors["name.en"] || clientErrors["name.ar"]) {
        if (locale === "ar") nameArInput.current?.focus();
        else nameEnInput.current?.focus();
      }
      return;
    }

    const namePayload = buildLocalizedPayload(nameEn, nameAr);
    const descriptionPayload = buildLocalizedPayload(
      descriptionEn,
      descriptionAr,
    );
    const trimmedPrice = priceAmount.trim();
    const parsedDuration = Number(durationMinutes);

    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    const started = ++generation.current;
    setBusy(true);
    setFieldErrors({});

    try {
      if (editingId && editingEtag) {
        await updateService(
          locale,
          workspace,
          editingId,
          {
            name: namePayload,
            description: descriptionPayload,
            booking_model: bookingModel,
            duration_minutes: parsedDuration,
            price_amount: trimmedPrice || null,
            currency: currency.trim(),
            is_active: isActive,
            is_public: isPublic,
          },
          editingEtag,
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
        setNotice("saved");
      } else {
        await createService(
          locale,
          workspace,
          {
            name: namePayload,
            ...(Object.keys(descriptionPayload).length > 0
              ? { description: descriptionPayload }
              : {}),
            booking_model: bookingModel,
            duration_minutes: parsedDuration,
            price_amount: trimmedPrice || null,
            currency: currency.trim(),
            is_active: isActive,
            is_public: isPublic,
            key: crypto.randomUUID(),
          },
          controller.signal,
        );
        if (started !== generation.current || controller.signal.aborted) return;
        resetForm();
        setNotice("created");
      }
      setRevision((value) => value + 1);
    } catch (error) {
      if (started !== generation.current || controller.signal.aborted) return;
      if (error instanceof CatalogError) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error.code === "entitlement_required" ||
          error.code === "plan_limit_reached"
        ) {
          setRestrictionError(error.code);
          return;
        }
        if (
          error.code === "precondition_failed" ||
          error.code === "precondition_required"
        ) {
          setStaleConflict(true);
          return;
        }
        if (error.code === "validation_error") {
          const mapped: Partial<Record<FieldName, string>> = {};
          for (const item of error.errors) {
            if (item.field === "name") {
              mapped["name.en"] = item.message || copy.invalidName;
              mapped["name.ar"] = item.message || copy.invalidName;
            } else if (item.field === "description") {
              mapped["description.en"] = item.message || copy.invalidField;
              mapped["description.ar"] = item.message || copy.invalidField;
            } else if (
              item.field === "name.en" ||
              item.field === "name.ar" ||
              item.field === "description.en" ||
              item.field === "description.ar" ||
              item.field === "booking_model" ||
              item.field === "duration_minutes" ||
              item.field === "price_amount" ||
              item.field === "currency"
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
      if (started === generation.current) setBusy(false);
    }
  }

  const currencyOptions = settingChoices.currency.includes(currency)
    ? settingChoices.currency
    : [currency, ...settingChoices.currency];

  return (
    <section className="workspace-services" aria-labelledby="services-heading">
      <h2 id="services-heading" tabIndex={-1}>
        {copy.heading}
      </h2>

      {loading && <p role="status">{copy.loading}</p>}

      {!loading && loadError && (
        <div className="profile-banner" role="alert">
          <p>{copy.loadFailed}</p>
          <div className="registration-actions">
            <button type="button" onClick={triggerReloadList}>
              {copy.reload}
            </button>
          </div>
        </div>
      )}

      {!loading && !loadError && page && (
        <>
          {page.results.length === 0 ? (
            <p>{copy.empty}</p>
          ) : (
            <ul className="location-list">
              {page.results.map((item) => (
                <li key={item.id} className="location-card">
                  <div className="location-card-header">
                    <strong>
                      <bdi>{localizedLabel(item.name, locale)}</bdi>
                    </strong>
                    <div className="location-badges">
                      <span className="location-badge">
                        {item.booking_model === "appointment"
                          ? copy.appointment
                          : copy.capacity}
                      </span>
                      <span className="location-badge">
                        {item.is_active ? copy.active : copy.inactive}
                      </span>
                      <span className="location-badge">
                        {item.is_public ? copy.publicBadge : copy.privateBadge}
                      </span>
                    </div>
                  </div>
                  <p className="profile-hint">
                    <bdi>
                      {item.duration_minutes} {copy.minutesUnit}
                    </bdi>
                    {" · "}
                    <bdi>
                      {item.price_amount !== null
                        ? `${item.price_amount} ${item.currency}`
                        : copy.freeOrTbd}
                    </bdi>
                  </p>
                  <div className="registration-actions">
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void startEdit(item.id)}
                    >
                      {copy.edit}
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          {(page.previous || page.next) && (
            <div className="registration-actions">
              {page.previous && (
                <button type="button" onClick={() => setCursor(page.previous)}>
                  {copy.previous}
                </button>
              )}
              {page.next && (
                <button type="button" onClick={() => setCursor(page.next)}>
                  {copy.next}
                </button>
              )}
            </div>
          )}

          <h3>{editingId ? copy.editHeading : copy.createHeading}</h3>

          {restrictionError && (
            <div className="profile-banner" role="alert">
              <p>
                {restrictionError === "entitlement_required"
                  ? copy.entitlementRequired
                  : copy.planLimitReached}
              </p>
            </div>
          )}

          {staleConflict && editingId && (
            <div className="profile-banner" role="alert">
              <p>{copy.staleConflict}</p>
              <div className="registration-actions">
                <button
                  type="button"
                  onClick={() => {
                    void startEdit(editingId);
                    setRevision((value) => value + 1);
                  }}
                >
                  {copy.reloadItem}
                </button>
              </div>
            </div>
          )}

          {submitError === "validation" && (
            <p role="alert">{copy.validationSummary}</p>
          )}
          {submitError === "limited" && <p role="alert">{copy.limited}</p>}
          {submitError === "unavailable" && (
            <p role="alert">{copy.unavailable}</p>
          )}
          {notice && <p role="status">{copy[notice]}</p>}

          <form onSubmit={(event) => void handleSubmit(event)} noValidate>
            <div>
              <label htmlFor="service-name-en">{copy.nameEn}</label>
              <input
                id="service-name-en"
                ref={nameEnInput}
                dir="ltr"
                lang="en"
                value={nameEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["name.en"])}
                aria-describedby={
                  fieldErrors["name.en"] ? "service-name-en-error" : undefined
                }
                onChange={(event) => {
                  setNameEn(event.target.value);
                  clearFieldError("name.en");
                  clearFieldError("name.ar");
                }}
              />
              {fieldErrors["name.en"] && (
                <p id="service-name-en-error" className="profile-field-error">
                  {fieldErrors["name.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-name-ar">{copy.nameAr}</label>
              <input
                id="service-name-ar"
                ref={nameArInput}
                dir="rtl"
                lang="ar"
                value={nameAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["name.ar"])}
                aria-describedby={
                  fieldErrors["name.ar"] ? "service-name-ar-error" : undefined
                }
                onChange={(event) => {
                  setNameAr(event.target.value);
                  clearFieldError("name.ar");
                  clearFieldError("name.en");
                }}
              />
              {fieldErrors["name.ar"] && (
                <p id="service-name-ar-error" className="profile-field-error">
                  {fieldErrors["name.ar"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-description-en">
                {copy.descriptionEn}
              </label>
              <textarea
                id="service-description-en"
                dir="ltr"
                lang="en"
                value={descriptionEn}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["description.en"])}
                aria-describedby={
                  fieldErrors["description.en"]
                    ? "service-description-en-error"
                    : undefined
                }
                onChange={(event) => {
                  setDescriptionEn(event.target.value);
                  clearFieldError("description.en");
                }}
              />
              {fieldErrors["description.en"] && (
                <p
                  id="service-description-en-error"
                  className="profile-field-error"
                >
                  {fieldErrors["description.en"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-description-ar">
                {copy.descriptionAr}
              </label>
              <textarea
                id="service-description-ar"
                dir="rtl"
                lang="ar"
                value={descriptionAr}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors["description.ar"])}
                aria-describedby={
                  fieldErrors["description.ar"]
                    ? "service-description-ar-error"
                    : undefined
                }
                onChange={(event) => {
                  setDescriptionAr(event.target.value);
                  clearFieldError("description.ar");
                }}
              />
              {fieldErrors["description.ar"] && (
                <p
                  id="service-description-ar-error"
                  className="profile-field-error"
                >
                  {fieldErrors["description.ar"]}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-booking-model">{copy.bookingModel}</label>
              <select
                id="service-booking-model"
                value={bookingModel}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.booking_model)}
                aria-describedby={
                  fieldErrors.booking_model
                    ? "service-booking-model-error"
                    : undefined
                }
                onChange={(event) => {
                  setBookingModel(event.target.value as BookingModel);
                  clearFieldError("booking_model");
                }}
              >
                <option value="appointment">{copy.appointment}</option>
                <option value="capacity">{copy.capacity}</option>
              </select>
              {fieldErrors.booking_model && (
                <p
                  id="service-booking-model-error"
                  className="profile-field-error"
                >
                  {fieldErrors.booking_model}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-duration">{copy.durationMinutes}</label>
              <input
                id="service-duration"
                type="number"
                min={5}
                max={1440}
                dir="ltr"
                value={durationMinutes}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.duration_minutes)}
                aria-describedby={
                  fieldErrors.duration_minutes
                    ? "service-duration-error"
                    : undefined
                }
                onChange={(event) => {
                  setDurationMinutes(event.target.value);
                  clearFieldError("duration_minutes");
                }}
              />
              {fieldErrors.duration_minutes && (
                <p id="service-duration-error" className="profile-field-error">
                  {fieldErrors.duration_minutes}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-price">{copy.priceAmount}</label>
              <input
                id="service-price"
                type="text"
                inputMode="decimal"
                dir="ltr"
                value={priceAmount}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.price_amount)}
                aria-describedby={
                  fieldErrors.price_amount ? "service-price-error" : undefined
                }
                onChange={(event) => {
                  setPriceAmount(event.target.value);
                  clearFieldError("price_amount");
                }}
              />
              {fieldErrors.price_amount && (
                <p id="service-price-error" className="profile-field-error">
                  {fieldErrors.price_amount}
                </p>
              )}
            </div>

            <div>
              <label htmlFor="service-currency">{copy.currency}</label>
              <select
                id="service-currency"
                value={currency}
                disabled={busy}
                aria-invalid={Boolean(fieldErrors.currency)}
                aria-describedby={
                  fieldErrors.currency ? "service-currency-error" : undefined
                }
                onChange={(event) => {
                  setCurrency(event.target.value);
                  clearFieldError("currency");
                }}
              >
                {currencyOptions.map((code) => (
                  <option key={code} value={code}>
                    {currencyLabels[code] ?? code}
                  </option>
                ))}
              </select>
              {fieldErrors.currency && (
                <p id="service-currency-error" className="profile-field-error">
                  {fieldErrors.currency}
                </p>
              )}
            </div>

            <label className="location-checkbox">
              <input
                type="checkbox"
                checked={isActive}
                disabled={busy}
                onChange={(event) => setIsActive(event.target.checked)}
              />
              <span>{copy.isActive}</span>
            </label>

            <label className="location-checkbox">
              <input
                type="checkbox"
                checked={isPublic}
                disabled={busy}
                onChange={(event) => setIsPublic(event.target.checked)}
              />
              <span>{copy.isPublic}</span>
            </label>

            <div className="registration-actions">
              <button type="submit" disabled={busy || !!deadline}>
                {busy ? copy.saving : editingId ? copy.save : copy.create}
              </button>
              {editingId && (
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    resetForm();
                    setNotice(null);
                  }}
                >
                  {copy.cancelEdit}
                </button>
              )}
            </div>
          </form>
        </>
      )}
    </section>
  );
}
