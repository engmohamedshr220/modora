import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { menuMessages, type Locale } from "../i18n/messages";
import {
  formatMinorAmount,
  minorToPlainMajor,
  parseMajorToMinor,
} from "./billingApi";
import { listLocations, type LocationRecord } from "./catalogApi";
import {
  createMenuItem,
  getMenuItem,
  listMenuItems,
  MENU_ITEM_STATUSES,
  MenuApiError,
  transitionMenuItem,
  updateMenuItem,
  type MenuItem,
  type MenuItemStatus,
} from "./menuApi";

function formatDateTime(value: string | null, locale: Locale): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    { dateStyle: "medium", timeStyle: "short" },
  ).format(parsed);
}

function localizedName(item: MenuItem, locale: Locale): string {
  return locale === "ar"
    ? item.name_ar || item.name_en
    : item.name_en || item.name_ar;
}

function localizedText(en: string, ar: string, locale: Locale): string {
  return locale === "ar" ? ar || en : en || ar;
}

function mapMenuError(
  error: unknown,
  copy: (typeof menuMessages)["en"] | (typeof menuMessages)["ar"],
): string {
  if (error instanceof MenuApiError) {
    if (
      error.code === "precondition_failed" ||
      error.code === "precondition_required" ||
      error.code === "stale_version"
    )
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "validation_error") return copy.errors.validation;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
    if (error.code === "permission_denied") return copy.errors.denied;
  }
  return copy.errors.failed;
}

export function WorkspaceMenu({
  locale,
  workspace,
  defaultCurrency,
  canWrite = true,
}: {
  locale: Locale;
  workspace: string;
  defaultCurrency: string;
  canWrite?: boolean;
}) {
  const copy = menuMessages[locale];
  const [items, setItems] = useState<MenuItem[]>([]);
  const [locations, setLocations] = useState<LocationRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);

  const [filterStatus, setFilterStatus] = useState<"" | MenuItemStatus>("");
  const [filterAvail, setFilterAvail] = useState<"" | "true" | "false">("");

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);

  // Create / edit form state
  const [editing, setEditing] = useState<{
    item: MenuItem;
    etag: string;
  } | null>(null);
  const [nameEn, setNameEn] = useState("");
  const [nameAr, setNameAr] = useState("");
  const [descriptionEn, setDescriptionEn] = useState("");
  const [descriptionAr, setDescriptionAr] = useState("");
  const [categoryEn, setCategoryEn] = useState("");
  const [categoryAr, setCategoryAr] = useState("");
  const [displayOrder, setDisplayOrder] = useState("0");
  const [priceInput, setPriceInput] = useState("");
  const [currency, setCurrency] = useState(defaultCurrency || "EGP");
  const [locationId, setLocationId] = useState("");
  const [isAvailable, setIsAvailable] = useState(true);

  const [archiveTarget, setArchiveTarget] = useState<MenuItem | null>(null);
  const archiveDialogRef = useRef<HTMLDialogElement>(null);

  const generation = useRef(0);
  const alive = useRef(true);

  const resetForm = useCallback(() => {
    setEditing(null);
    setNameEn("");
    setNameAr("");
    setDescriptionEn("");
    setDescriptionAr("");
    setCategoryEn("");
    setCategoryAr("");
    setDisplayOrder("0");
    setPriceInput("");
    setCurrency(defaultCurrency || "EGP");
    setLocationId("");
    setIsAvailable(true);
  }, [defaultCurrency]);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setItems([]);
    setLocations([]);
    setNextCursor(null);
    setCursorHistory([]);
    setCurrentCursor(null);
    setEditing(null);
    setArchiveTarget(null);
  }, []);

  const notifyAuthorityLost = useCallback(() => {
    concealAll();
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, [concealAll]);

  useEffect(() => {
    alive.current = true;
    const handleLost = () => concealAll();
    window.addEventListener("workspace-authority-lost", handleLost);
    return () => {
      alive.current = false;
      window.removeEventListener("workspace-authority-lost", handleLost);
    };
  }, [concealAll]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  useEffect(() => {
    const dialog = archiveDialogRef.current;
    if (!dialog) return;
    if (archiveTarget && !dialog.open) dialog.showModal();
    if (!archiveTarget && dialog.open) dialog.close();
  }, [archiveTarget]);

  const handleFatal = useCallback(
    (error: unknown, isRead = false): boolean => {
      if (error instanceof MenuApiError) {
        if (error.code === "entitlement_required") {
          concealAll();
          setEntitlementDisabled(true);
          return true;
        }
        if (
          error.status === 401 ||
          error.code === "authentication_required" ||
          error.status === 403 ||
          error.code === "permission_denied" ||
          (isRead && (error.status === 404 || error.code === "not_found"))
        ) {
          notifyAuthorityLost();
          return true;
        }
        if (error.retryAfter > 0) {
          setDeadline(Date.now() + error.retryAfter * 1000);
        }
      }
      return false;
    },
    [concealAll, notifyAuthorityLost],
  );

  useEffect(() => {
    const controller = new AbortController();
    const requestGen = ++generation.current;
    void listMenuItems(locale, workspace, {
      status: filterStatus || undefined,
      isAvailable: filterAvail === "" ? undefined : filterAvail === "true",
      limit: 25,
      cursor: currentCursor,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setItems(page.items);
        setNextCursor(page.next_cursor);
        setEntitlementDisabled(false);
        setErrorMsg(null);
        setLoading(false);
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setLoading(false);
        if (!handleFatal(error, true)) {
          setErrorMsg(mapMenuError(error, copy));
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterStatus,
    filterAvail,
    currentCursor,
    revision,
    handleFatal,
    copy,
  ]);

  useEffect(() => {
    if (!canWrite) return;
    const controller = new AbortController();
    void listLocations(locale, workspace, { isActive: true }, controller.signal)
      .then((page) => {
        if (!controller.signal.aborted) setLocations(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setLocations([]);
      });
    return () => controller.abort();
  }, [locale, workspace, canWrite]);

  const refreshList = useCallback(() => {
    setCursorHistory([]);
    setCurrentCursor(null);
    setRevision((v) => v + 1);
  }, []);

  const notifyMenuChanged = useCallback(() => {
    window.dispatchEvent(new Event("orders-menu-updated"));
  }, []);

  async function startEdit(item: MenuItem) {
    setErrorMsg(null);
    setNotice(null);
    try {
      const fresh = await getMenuItem(locale, workspace, item.id);
      if (!alive.current) return;
      const target = fresh.item;
      if (target.status === "archived") {
        setErrorMsg(copy.errors.invalidState);
        refreshList();
        return;
      }
      setEditing({ item: target, etag: fresh.etag });
      setNameEn(target.name_en);
      setNameAr(target.name_ar);
      setDescriptionEn(target.description_en);
      setDescriptionAr(target.description_ar);
      setCategoryEn(target.category_en);
      setCategoryAr(target.category_ar);
      setDisplayOrder(String(target.display_order));
      setPriceInput(minorToPlainMajor(target.price_minor, target.currency));
      setCurrency(target.currency);
      setLocationId(target.location_id ?? "");
      setIsAvailable(target.is_available);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setErrorMsg(mapMenuError(error, copy));
      }
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy || deadline) return;
    const trimmedEn = nameEn.trim();
    const trimmedAr = nameAr.trim();
    const orderRaw = displayOrder.trim();
    const parsedOrder = /^\d+$/.test(orderRaw) ? Number(orderRaw) : -1;
    const priceMinor = parseMajorToMinor(priceInput, currency);

    if (
      !trimmedEn ||
      !trimmedAr ||
      parsedOrder < 0 ||
      !Number.isSafeInteger(parsedOrder) ||
      priceMinor === null ||
      priceMinor < 0
    ) {
      setErrorMsg(copy.invalidForm);
      return;
    }

    const payload = {
      name_en: trimmedEn,
      name_ar: trimmedAr,
      description_en: descriptionEn.trim(),
      description_ar: descriptionAr.trim(),
      category_en: categoryEn.trim(),
      category_ar: categoryAr.trim(),
      display_order: parsedOrder,
      price_minor: priceMinor,
      currency: (currency || defaultCurrency || "EGP").trim().toUpperCase(),
      is_available: isAvailable,
      location_id: locationId || null,
    };

    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      if (editing) {
        await updateMenuItem(
          locale,
          workspace,
          editing.item.id,
          payload,
          editing.etag,
        );
        if (!alive.current) return;
        setNotice(copy.updatedNotice);
      } else {
        await createMenuItem(locale, workspace, payload);
        if (!alive.current) return;
        setNotice(copy.createdNotice);
      }
      resetForm();
      refreshList();
      notifyMenuChanged();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof MenuApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version")
      ) {
        setEditing(null);
        refreshList();
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapMenuError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleToggleAvailability(item: MenuItem) {
    if (busy || deadline || item.status === "archived") return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    try {
      await updateMenuItem(
        locale,
        workspace,
        item.id,
        { is_available: !item.is_available },
        `"${item.version}"`,
      );
      if (!alive.current) return;
      setNotice(copy.updatedNotice);
      refreshList();
      notifyMenuChanged();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof MenuApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version")
      ) {
        refreshList();
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapMenuError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  async function handleLifecycle(
    item: MenuItem,
    action: "publish" | "unpublish" | "archive",
  ) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    if (action === "archive") setArchiveTarget(null);
    try {
      await transitionMenuItem(
        locale,
        workspace,
        item.id,
        action,
        `"${item.version}"`,
      );
      if (!alive.current) return;
      if (editing?.item.id === item.id) resetForm();
      setNotice(
        action === "publish"
          ? copy.publishedNotice
          : action === "unpublish"
            ? copy.unpublishedNotice
            : copy.archivedNotice,
      );
      refreshList();
      notifyMenuChanged();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof MenuApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version" ||
          error.code === "invalid_state_transition")
      ) {
        refreshList();
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapMenuError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <section
      className="workspace-menu"
      aria-labelledby="workspace-menu-heading"
    >
      <div className="menu-header">
        <div>
          <h2 id="workspace-menu-heading">{copy.heading}</h2>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? (
        <div className="menu-panel" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      ) : (
        <>
          {!canWrite && (
            <p className="profile-hint" role="status">
              {copy.readOnlyNotice}
            </p>
          )}
          {notice && (
            <p className="menu-notice" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="menu-error" role="alert">
              {errorMsg}
            </p>
          )}

          {canWrite && (
            <form className="menu-panel" onSubmit={handleSubmit} noValidate>
              <h3>{editing ? copy.editHeading : copy.createHeading}</h3>
              <div className="menu-form-grid">
                <label>
                  {copy.nameEn}
                  <input
                    dir="ltr"
                    maxLength={160}
                    value={nameEn}
                    disabled={busy}
                    onChange={(event) => setNameEn(event.target.value)}
                  />
                </label>
                <label>
                  {copy.nameAr}
                  <input
                    dir="rtl"
                    maxLength={160}
                    value={nameAr}
                    disabled={busy}
                    onChange={(event) => setNameAr(event.target.value)}
                  />
                </label>
                <label>
                  {copy.categoryEn}
                  <input
                    dir="ltr"
                    maxLength={80}
                    value={categoryEn}
                    disabled={busy}
                    onChange={(event) => setCategoryEn(event.target.value)}
                  />
                </label>
                <label>
                  {copy.categoryAr}
                  <input
                    dir="rtl"
                    maxLength={80}
                    value={categoryAr}
                    disabled={busy}
                    onChange={(event) => setCategoryAr(event.target.value)}
                  />
                </label>
                <label>
                  {copy.priceLabel}
                  <input
                    dir="ltr"
                    inputMode="decimal"
                    value={priceInput}
                    disabled={busy}
                    onChange={(event) => setPriceInput(event.target.value)}
                  />
                </label>
                <label>
                  {copy.currencyLabel}
                  <input
                    dir="ltr"
                    maxLength={3}
                    value={currency}
                    disabled={busy}
                    onChange={(event) =>
                      setCurrency(event.target.value.toUpperCase())
                    }
                  />
                </label>
                <label>
                  {copy.displayOrder}
                  <input
                    dir="ltr"
                    inputMode="numeric"
                    value={displayOrder}
                    disabled={busy}
                    onChange={(event) => setDisplayOrder(event.target.value)}
                  />
                </label>
                <label>
                  {copy.locationLabel}
                  <select
                    value={locationId}
                    disabled={busy}
                    onChange={(event) => setLocationId(event.target.value)}
                  >
                    <option value="">{copy.allLocations}</option>
                    {locations.map((loc) => (
                      <option key={loc.id} value={loc.id}>
                        {locale === "ar"
                          ? loc.name.ar || loc.name.en || loc.id
                          : loc.name.en || loc.name.ar || loc.id}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
              <div className="menu-form-grid">
                <label>
                  {copy.descriptionEn}
                  <textarea
                    dir="ltr"
                    maxLength={1000}
                    value={descriptionEn}
                    disabled={busy}
                    onChange={(event) => setDescriptionEn(event.target.value)}
                  />
                </label>
                <label>
                  {copy.descriptionAr}
                  <textarea
                    dir="rtl"
                    maxLength={1000}
                    value={descriptionAr}
                    disabled={busy}
                    onChange={(event) => setDescriptionAr(event.target.value)}
                  />
                </label>
              </div>
              <label className="menu-checkbox">
                <input
                  type="checkbox"
                  checked={isAvailable}
                  disabled={busy}
                  onChange={(event) => setIsAvailable(event.target.checked)}
                />
                {copy.isAvailableLabel}
              </label>
              <div className="menu-actions">
                <button
                  type="submit"
                  className="menu-primary-btn"
                  disabled={busy || !!deadline}
                >
                  {busy ? copy.saving : editing ? copy.saveBtn : copy.createBtn}
                </button>
                {editing && (
                  <button type="button" disabled={busy} onClick={resetForm}>
                    {copy.cancelEdit}
                  </button>
                )}
              </div>
            </form>
          )}

          <div className="menu-panel">
            <div className="menu-filters">
              <label>
                {copy.filterStatus}
                <select
                  value={filterStatus}
                  disabled={busy}
                  onChange={(event) => {
                    setFilterStatus(event.target.value as "" | MenuItemStatus);
                    setCursorHistory([]);
                    setCurrentCursor(null);
                  }}
                >
                  <option value="">{copy.allStatuses}</option>
                  {MENU_ITEM_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {copy.statuses[st]}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {copy.filterAvailability}
                <select
                  value={filterAvail}
                  disabled={busy}
                  onChange={(event) => {
                    setFilterAvail(event.target.value as "" | "true" | "false");
                    setCursorHistory([]);
                    setCurrentCursor(null);
                  }}
                >
                  <option value="">{copy.allAvailability}</option>
                  <option value="true">{copy.availableOnly}</option>
                  <option value="false">{copy.unavailableOnly}</option>
                </select>
              </label>
            </div>

            {loading ? (
              <p role="status">{copy.loading}</p>
            ) : items.length === 0 ? (
              <p className="menu-empty">{copy.empty}</p>
            ) : (
              <ul className="menu-list">
                {items.map((item) => {
                  const category = localizedText(
                    item.category_en,
                    item.category_ar,
                    locale,
                  );
                  const description = localizedText(
                    item.description_en,
                    item.description_ar,
                    locale,
                  );
                  return (
                    <li key={item.id} className="menu-card">
                      <div className="menu-card-header">
                        <div>
                          <strong>
                            <bdi>{localizedName(item, locale)}</bdi>
                          </strong>
                          {category && (
                            <p className="profile-hint">
                              <bdi>{category}</bdi>
                            </p>
                          )}
                        </div>
                        <div className="menu-actions">
                          <span
                            className="menu-badge"
                            data-status={item.status}
                          >
                            {copy.statuses[item.status]}
                          </span>
                          <span
                            className="menu-badge"
                            data-available={String(item.is_available)}
                          >
                            {item.is_available
                              ? copy.availability.available
                              : copy.availability.unavailable}
                          </span>
                        </div>
                      </div>
                      {description && (
                        <p className="menu-description">
                          <bdi>{description}</bdi>
                        </p>
                      )}
                      <div className="menu-card-meta">
                        <strong className="billing-tabular">
                          <bdi>
                            {formatMinorAmount(
                              item.price_minor,
                              item.currency,
                              locale,
                            )}
                          </bdi>
                        </strong>
                        {item.published_at && (
                          <span className="profile-hint">
                            {copy.publishedAt}:{" "}
                            {formatDateTime(item.published_at, locale)}
                          </span>
                        )}
                        {item.archived_at && (
                          <span className="profile-hint">
                            {copy.archivedAt}:{" "}
                            {formatDateTime(item.archived_at, locale)}
                          </span>
                        )}
                      </div>
                      {canWrite && item.status !== "archived" && (
                        <div className="menu-actions">
                          <button
                            type="button"
                            disabled={busy}
                            onClick={() => void startEdit(item)}
                          >
                            {copy.editBtn}
                          </button>
                          <button
                            type="button"
                            disabled={busy || !!deadline}
                            onClick={() => void handleToggleAvailability(item)}
                          >
                            {item.is_available
                              ? copy.markUnavailable
                              : copy.markAvailable}
                          </button>
                          {item.status === "draft" && (
                            <button
                              type="button"
                              className="menu-primary-btn"
                              disabled={busy || !!deadline}
                              onClick={() =>
                                void handleLifecycle(item, "publish")
                              }
                            >
                              {copy.publishBtn}
                            </button>
                          )}
                          {item.status === "published" && (
                            <button
                              type="button"
                              disabled={busy || !!deadline}
                              onClick={() =>
                                void handleLifecycle(item, "unpublish")
                              }
                            >
                              {copy.unpublishBtn}
                            </button>
                          )}
                          <button
                            type="button"
                            className="menu-danger-btn"
                            disabled={busy || !!deadline}
                            onClick={() => setArchiveTarget(item)}
                          >
                            {copy.archiveBtn}
                          </button>
                        </div>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="menu-pagination">
              <button
                type="button"
                disabled={busy || cursorHistory.length === 0}
                onClick={() => {
                  const prev = cursorHistory[cursorHistory.length - 1] ?? null;
                  setCursorHistory((h) => h.slice(0, -1));
                  setCurrentCursor(prev);
                }}
              >
                {copy.previous}
              </button>
              <button
                type="button"
                disabled={busy || !nextCursor}
                onClick={() => {
                  if (!nextCursor) return;
                  setCursorHistory((h) => [...h, currentCursor]);
                  setCurrentCursor(nextCursor);
                }}
              >
                {copy.next}
              </button>
            </div>
          </div>

          <dialog
            ref={archiveDialogRef}
            onClose={() => setArchiveTarget(null)}
            aria-labelledby="archive-menu-item-title"
          >
            <h3 id="archive-menu-item-title">{copy.archiveDialogTitle}</h3>
            <p>{copy.archiveDialogBody}</p>
            {archiveTarget && (
              <p>
                <strong>
                  <bdi>{localizedName(archiveTarget, locale)}</bdi>
                </strong>
              </p>
            )}
            <div className="menu-dialog-actions">
              <button
                type="button"
                onClick={() => setArchiveTarget(null)}
                disabled={busy}
              >
                {copy.cancel}
              </button>
              <button
                type="button"
                className="menu-danger-btn"
                disabled={busy || !archiveTarget}
                onClick={() => {
                  if (archiveTarget)
                    void handleLifecycle(archiveTarget, "archive");
                }}
              >
                {copy.confirmArchive}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
