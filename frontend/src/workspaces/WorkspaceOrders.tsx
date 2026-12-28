import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { ordersMessages, type Locale } from "../i18n/messages";
import { formatMinorAmount } from "./billingApi";
import { listLocations, type LocationRecord } from "./catalogApi";
import { listCustomers, type CustomerRecord } from "./customerApi";
import { listMenuItems, type MenuItem } from "./menuApi";
import {
  createOrder,
  getOrder,
  listOrders,
  ORDER_STATUSES,
  OrdersApiError,
  transitionOrder,
  type OrderCreatePayload,
  type OrderLineItem,
  type OrderRecord,
  type OrderStatus,
  type OrderTransitionAction,
} from "./ordersApi";

type DraftOrderItem = {
  menu_item_id: string;
  quantity: number;
};

function formatDateTime(value: string | null, locale: Locale): string {
  if (!value) return "—";
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return new Intl.DateTimeFormat(
    locale === "ar" ? "ar-EG-u-nu-latn" : "en-US",
    { dateStyle: "medium", timeStyle: "short" },
  ).format(parsed);
}

function menuItemName(item: MenuItem, locale: Locale): string {
  return locale === "ar"
    ? item.name_ar || item.name_en
    : item.name_en || item.name_ar;
}

function snapshotItemName(line: OrderLineItem, locale: Locale): string {
  return locale === "ar"
    ? line.name_ar_snapshot || line.name_en_snapshot
    : line.name_en_snapshot || line.name_ar_snapshot;
}

function mapOrdersError(
  error: unknown,
  copy: (typeof ordersMessages)["en"] | (typeof ordersMessages)["ar"],
): string {
  if (error instanceof OrdersApiError) {
    if (error.code === "menu_item_unavailable")
      return copy.errors.unavailableItem;
    if (
      error.code === "precondition_failed" ||
      error.code === "precondition_required" ||
      error.code === "stale_version"
    )
      return copy.errors.stale;
    if (error.code === "invalid_state_transition")
      return copy.errors.invalidState;
    if (error.code === "idempotency_key_reused") return copy.errors.keyReused;
    if (error.code === "idempotency_in_progress") return copy.errors.inProgress;
    if (error.code === "rate_limited") return copy.errors.limited;
    if (error.code === "service_unavailable") return copy.errors.unavailable;
    if (error.code === "permission_denied") return copy.errors.denied;
  }
  return copy.errors.failed;
}

function nextForwardAction(
  status: OrderStatus,
): Exclude<OrderTransitionAction, "cancel"> | null {
  if (status === "submitted") return "confirm";
  if (status === "confirmed") return "prepare";
  if (status === "preparing") return "ready";
  if (status === "ready") return "complete";
  return null;
}

function canCancelOrder(status: OrderStatus): boolean {
  return status !== "completed" && status !== "cancelled";
}

export function WorkspaceOrders({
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
  const copy = ordersMessages[locale];
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<Array<string | null>>([]);
  const [currentCursor, setCurrentCursor] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<"" | OrderStatus>("");
  const [revision, setRevision] = useState(0);
  const [menuRevision, setMenuRevision] = useState(0);

  const [availableMenu, setAvailableMenu] = useState<MenuItem[]>([]);
  const [customers, setCustomers] = useState<CustomerRecord[]>([]);
  const [locations, setLocations] = useState<LocationRecord[]>([]);

  const [selected, setSelected] = useState<OrderRecord | null>(null);
  const [selectedEtag, setSelectedEtag] = useState<string | null>(null);

  // Create order form state
  const [pickerItemId, setPickerItemId] = useState("");
  const [pickerQty, setPickerQty] = useState("1");
  const [draftItems, setDraftItems] = useState<DraftOrderItem[]>([]);
  const [customerId, setCustomerId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [notes, setNotes] = useState("");

  // Per-attempt Idempotency-Key preserved across retries & reset on edit
  const [pendingCreate, setPendingCreate] = useState<{
    payload: OrderCreatePayload;
    key: string;
  } | null>(null);
  const transitionKeyRef = useRef<{ fingerprint: string; key: string } | null>(
    null,
  );

  // Cancel dialog
  const [cancelTarget, setCancelTarget] = useState<{
    order: OrderRecord;
    etag: string;
  } | null>(null);
  const [cancelReason, setCancelReason] = useState("");
  const cancelDialogRef = useRef<HTMLDialogElement>(null);

  const [loading, setLoading] = useState(true);
  const [entitlementDisabled, setEntitlementDisabled] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [deadline, setDeadline] = useState(0);

  const generation = useRef(0);
  const alive = useRef(true);

  const concealAll = useCallback(() => {
    generation.current += 1;
    setOrders([]);
    setAvailableMenu([]);
    setCustomers([]);
    setLocations([]);
    setNextCursor(null);
    setCursorHistory([]);
    setCurrentCursor(null);
    setSelected(null);
    setSelectedEtag(null);
    setPendingCreate(null);
    setCancelTarget(null);
    transitionKeyRef.current = null;
  }, []);

  const notifyAuthorityLost = useCallback(() => {
    concealAll();
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, [concealAll]);

  useEffect(() => {
    alive.current = true;
    const handleLost = () => concealAll();
    const handleMenuUpdated = () => setMenuRevision((v) => v + 1);
    window.addEventListener("workspace-authority-lost", handleLost);
    window.addEventListener("orders-menu-updated", handleMenuUpdated);
    return () => {
      alive.current = false;
      window.removeEventListener("workspace-authority-lost", handleLost);
      window.removeEventListener("orders-menu-updated", handleMenuUpdated);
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
    const dialog = cancelDialogRef.current;
    if (!dialog) return;
    if (cancelTarget && !dialog.open) dialog.showModal();
    if (!cancelTarget && dialog.open) dialog.close();
  }, [cancelTarget]);

  const handleFatal = useCallback(
    (error: unknown, isRead = false): boolean => {
      if (error instanceof OrdersApiError) {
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
    void listOrders(locale, workspace, {
      status: filterStatus || undefined,
      limit: 25,
      cursor: currentCursor,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted || requestGen !== generation.current)
          return;
        setOrders(page.items);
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
          setErrorMsg(mapOrdersError(error, copy));
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    filterStatus,
    currentCursor,
    revision,
    handleFatal,
    copy,
  ]);

  useEffect(() => {
    if (!canWrite) return;
    const controller = new AbortController();
    void listMenuItems(locale, workspace, {
      status: "published",
      isAvailable: true,
      limit: 100,
      signal: controller.signal,
    })
      .then((page) => {
        if (controller.signal.aborted) return;
        setAvailableMenu(page.items);
        setPickerItemId((current) =>
          current && page.items.some((item) => item.id === current)
            ? current
            : (page.items[0]?.id ?? ""),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) setAvailableMenu([]);
      });
    return () => controller.abort();
  }, [locale, workspace, canWrite, menuRevision]);

  useEffect(() => {
    if (!canWrite) return;
    const controller = new AbortController();
    void listCustomers(locale, workspace, { isActive: true }, controller.signal)
      .then((page) => {
        if (!controller.signal.aborted) setCustomers(page.results);
      })
      .catch(() => {
        if (!controller.signal.aborted) setCustomers([]);
      });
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

  const clearPendingCreate = useCallback(() => {
    setPendingCreate(null);
  }, []);

  const menuById = new Map(availableMenu.map((item) => [item.id, item]));
  const previewCurrency =
    availableMenu[0]?.currency || defaultCurrency || "EGP";
  const previewTotalMinor = draftItems.reduce((sum, entry) => {
    const item = menuById.get(entry.menu_item_id);
    if (!item) return sum;
    return sum + item.price_minor * entry.quantity;
  }, 0);

  function addDraftItem() {
    if (!pickerItemId) return;
    const qty = /^\d+$/.test(pickerQty.trim()) ? Number(pickerQty.trim()) : 0;
    if (qty < 1 || qty > 999) {
      setErrorMsg(copy.invalidOrderForm);
      return;
    }
    clearPendingCreate();
    setErrorMsg(null);
    setDraftItems((prev) => {
      const existing = prev.find((row) => row.menu_item_id === pickerItemId);
      if (existing) {
        return prev.map((row) =>
          row.menu_item_id === pickerItemId
            ? { ...row, quantity: Math.min(999, row.quantity + qty) }
            : row,
        );
      }
      return [...prev, { menu_item_id: pickerItemId, quantity: qty }];
    });
    setPickerQty("1");
  }

  function removeDraftItem(menuItemId: string) {
    clearPendingCreate();
    setDraftItems((prev) =>
      prev.filter((row) => row.menu_item_id !== menuItemId),
    );
  }

  async function openDetail(order: OrderRecord) {
    setErrorMsg(null);
    setNotice(null);
    setSelected(order);
    setSelectedEtag(`"${order.version}"`);
    try {
      const fresh = await getOrder(locale, workspace, order.id);
      if (!alive.current) return;
      setSelected(fresh.order);
      setSelectedEtag(fresh.etag);
    } catch (error) {
      if (!alive.current) return;
      if (!handleFatal(error, true)) {
        setErrorMsg(mapOrdersError(error, copy));
      }
    }
  }

  async function executeCreate(payload: OrderCreatePayload, key: string) {
    if (busy || deadline) return;
    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    setPendingCreate({ payload, key });
    try {
      const result = await createOrder(locale, workspace, payload, key);
      if (!alive.current) return;
      setPendingCreate(null);
      setDraftItems([]);
      setCustomerId("");
      setLocationId("");
      setGuestName("");
      setGuestPhone("");
      setGuestEmail("");
      setNotes("");
      setSelected(result.order);
      setSelectedEtag(result.etag);
      setNotice(
        result.replayed
          ? copy.replayedNotice
          : `${copy.createdNotice} ${result.order.order_number}`,
      );
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (error instanceof OrdersApiError) {
        if (error.code === "menu_item_unavailable") {
          setPendingCreate(null);
          setMenuRevision((v) => v + 1);
          setErrorMsg(copy.errors.unavailableItem);
          return;
        }
        if (
          error.code === "rate_limited" ||
          error.code === "service_unavailable" ||
          error.code === "idempotency_in_progress" ||
          error.code === "transport_error"
        ) {
          if (error.retryAfter > 0) {
            setDeadline(Date.now() + error.retryAfter * 1000);
          }
          setErrorMsg(mapOrdersError(error, copy));
          return;
        }
        setPendingCreate(null);
      } else {
        setPendingCreate(null);
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapOrdersError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function handleCreateSubmit(event: FormEvent) {
    event.preventDefault();
    if (pendingCreate) {
      void executeCreate(pendingCreate.payload, pendingCreate.key);
      return;
    }
    if (
      draftItems.length === 0 ||
      draftItems.some((item) => item.quantity < 1 || item.quantity > 999)
    ) {
      setErrorMsg(copy.invalidOrderForm);
      return;
    }
    const payload: OrderCreatePayload = {
      items: draftItems.map((item) => ({
        menu_item_id: item.menu_item_id,
        quantity: item.quantity,
      })),
      customer_id: customerId || null,
      location_id: locationId || null,
      guest_name: guestName.trim(),
      guest_phone: guestPhone.trim(),
      guest_email: guestEmail.trim(),
      notes: notes.trim(),
    };
    void executeCreate(payload, crypto.randomUUID());
  }

  async function executeTransition(
    order: OrderRecord,
    etag: string,
    action: OrderTransitionAction,
    reason = "",
  ) {
    if (busy || deadline) return;
    const fingerprint = JSON.stringify([order.id, action, etag, reason]);
    const key =
      transitionKeyRef.current?.fingerprint === fingerprint
        ? transitionKeyRef.current.key
        : crypto.randomUUID();
    transitionKeyRef.current = { fingerprint, key };

    setBusy(true);
    setErrorMsg(null);
    setNotice(null);
    if (action === "cancel") setCancelTarget(null);
    try {
      const result = await transitionOrder(
        locale,
        workspace,
        order.id,
        action,
        etag,
        {
          reason,
          idempotencyKey: key,
        },
      );
      if (!alive.current) return;
      transitionKeyRef.current = null;
      setCancelReason("");
      if (selected?.id === order.id) {
        setSelected(result.order);
        setSelectedEtag(result.etag);
      }
      setNotice(result.replayed ? copy.replayedNotice : copy.updatedNotice);
      refreshList();
    } catch (error) {
      if (!alive.current) return;
      if (
        error instanceof OrdersApiError &&
        (error.code === "rate_limited" ||
          error.code === "service_unavailable" ||
          error.code === "idempotency_in_progress")
      ) {
        if (error.retryAfter > 0) {
          handleFatal(error);
        }
        setErrorMsg(mapOrdersError(error, copy));
        return;
      }
      transitionKeyRef.current = null;
      if (
        error instanceof OrdersApiError &&
        (error.code === "precondition_failed" ||
          error.code === "precondition_required" ||
          error.code === "stale_version" ||
          error.code === "invalid_state_transition")
      ) {
        refreshList();
        if (selected?.id === order.id) {
          void openDetail(order);
        }
      }
      if (!handleFatal(error)) {
        setErrorMsg(mapOrdersError(error, copy));
      }
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  return (
    <section
      className="workspace-orders"
      aria-labelledby="workspace-orders-heading"
    >
      <div className="orders-header">
        <div>
          <h2 id="workspace-orders-heading">{copy.heading}</h2>
          <p className="profile-hint">{copy.subheading}</p>
        </div>
        <button type="button" onClick={refreshList} disabled={busy}>
          {copy.reload}
        </button>
      </div>

      {entitlementDisabled ? (
        <div className="orders-panel" role="status">
          <p>{copy.entitlementDisabled}</p>
        </div>
      ) : (
        <>
          {notice && (
            <p className="orders-notice" role="status">
              {notice}
            </p>
          )}
          {errorMsg && (
            <p className="orders-error" role="alert">
              {errorMsg}
            </p>
          )}

          {pendingCreate && !busy && (
            <div className="orders-actions">
              <button
                type="button"
                className="orders-primary-btn"
                disabled={!!deadline}
                onClick={() =>
                  void executeCreate(pendingCreate.payload, pendingCreate.key)
                }
              >
                {copy.retry}
              </button>
              <button
                type="button"
                onClick={() => {
                  setPendingCreate(null);
                  setErrorMsg(null);
                }}
              >
                {copy.discard}
              </button>
            </div>
          )}

          {selected && (
            <article className="orders-panel" aria-label={copy.viewDetail}>
              <div className="orders-card-header">
                <div>
                  <h3>
                    <bdi dir="ltr">{selected.order_number}</bdi>
                  </h3>
                  <span className="orders-badge" data-status={selected.status}>
                    {copy.statuses[selected.status]}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setSelected(null);
                    setSelectedEtag(null);
                  }}
                >
                  {copy.closeDetail}
                </button>
              </div>

              <dl className="orders-meta-grid">
                <div>
                  <dt>{copy.source}</dt>
                  <dd>{copy.sources[selected.source]}</dd>
                </div>
                <div>
                  <dt>{copy.itemsCount}</dt>
                  <dd>{selected.item_count}</dd>
                </div>
                <div>
                  <dt>{copy.submittedAt}</dt>
                  <dd>{formatDateTime(selected.submitted_at, locale)}</dd>
                </div>
                {selected.confirmed_at && (
                  <div>
                    <dt>{copy.confirmedAt}</dt>
                    <dd>{formatDateTime(selected.confirmed_at, locale)}</dd>
                  </div>
                )}
                {selected.preparing_at && (
                  <div>
                    <dt>{copy.preparingAt}</dt>
                    <dd>{formatDateTime(selected.preparing_at, locale)}</dd>
                  </div>
                )}
                {selected.ready_at && (
                  <div>
                    <dt>{copy.readyAt}</dt>
                    <dd>{formatDateTime(selected.ready_at, locale)}</dd>
                  </div>
                )}
                {selected.completed_at && (
                  <div>
                    <dt>{copy.completedAt}</dt>
                    <dd>{formatDateTime(selected.completed_at, locale)}</dd>
                  </div>
                )}
                {selected.cancelled_at && (
                  <div>
                    <dt>{copy.cancelledAt}</dt>
                    <dd>{formatDateTime(selected.cancelled_at, locale)}</dd>
                  </div>
                )}
                {selected.guest_name && (
                  <div>
                    <dt>{copy.guestName}</dt>
                    <dd>
                      <bdi>{selected.guest_name}</bdi>
                    </dd>
                  </div>
                )}
                {selected.guest_phone && (
                  <div>
                    <dt>{copy.guestPhone}</dt>
                    <dd>
                      <bdi dir="ltr">{selected.guest_phone}</bdi>
                    </dd>
                  </div>
                )}
                {selected.guest_email && (
                  <div>
                    <dt>{copy.guestEmail}</dt>
                    <dd>
                      <bdi dir="ltr">{selected.guest_email}</bdi>
                    </dd>
                  </div>
                )}
                {selected.notes && (
                  <div>
                    <dt>{copy.notes}</dt>
                    <dd>
                      <bdi>{selected.notes}</bdi>
                    </dd>
                  </div>
                )}
                {selected.cancellation_reason && (
                  <div>
                    <dt>{copy.cancellationReason}</dt>
                    <dd>
                      <bdi>{selected.cancellation_reason}</bdi>
                    </dd>
                  </div>
                )}
              </dl>

              <h4>{copy.snapshotHeading}</h4>
              <div className="billing-table-wrap">
                <table className="billing-detail-items">
                  <thead>
                    <tr>
                      <th scope="col">{copy.snapshotItem}</th>
                      <th scope="col">{copy.snapshotQty}</th>
                      <th scope="col">{copy.snapshotUnitPrice}</th>
                      <th scope="col">{copy.snapshotLineTotal}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {selected.line_items.map((line) => (
                      <tr key={line.id}>
                        <td>
                          <bdi>{snapshotItemName(line, locale)}</bdi>
                        </td>
                        <td>{line.quantity}</td>
                        <td>
                          <bdi>
                            {formatMinorAmount(
                              line.unit_price_minor_snapshot,
                              line.currency,
                              locale,
                            )}
                          </bdi>
                        </td>
                        <td>
                          <bdi>
                            {formatMinorAmount(
                              line.line_total_minor,
                              line.currency,
                              locale,
                            )}
                          </bdi>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="billing-totals">
                <div className="billing-total-row">
                  <span>{copy.subtotal}</span>
                  <bdi>
                    {formatMinorAmount(
                      selected.subtotal_minor,
                      selected.currency,
                      locale,
                    )}
                  </bdi>
                </div>
                <div className="billing-total-row">
                  <strong>{copy.total}</strong>
                  <strong>
                    <bdi>
                      {formatMinorAmount(
                        selected.total_minor,
                        selected.currency,
                        locale,
                      )}
                    </bdi>
                  </strong>
                </div>
              </div>

              {canWrite && (
                <div className="orders-actions">
                  {(() => {
                    const nextAction = nextForwardAction(selected.status);
                    if (!nextAction) return null;
                    return (
                      <button
                        type="button"
                        className="orders-primary-btn"
                        disabled={busy || !!deadline}
                        onClick={() =>
                          void executeTransition(
                            selected,
                            selectedEtag ?? `"${selected.version}"`,
                            nextAction,
                          )
                        }
                      >
                        {copy.actions[nextAction]}
                      </button>
                    );
                  })()}
                  {canCancelOrder(selected.status) && (
                    <button
                      type="button"
                      className="orders-danger-btn"
                      disabled={busy || !!deadline}
                      onClick={() => {
                        setCancelReason("");
                        setCancelTarget({
                          order: selected,
                          etag: selectedEtag ?? `"${selected.version}"`,
                        });
                      }}
                    >
                      {copy.actions.cancel}
                    </button>
                  )}
                </div>
              )}
            </article>
          )}

          {canWrite && (
            <form
              className="orders-panel"
              onSubmit={handleCreateSubmit}
              noValidate
            >
              <h3>{copy.createHeading}</h3>
              {availableMenu.length === 0 ? (
                <p className="orders-empty">{copy.noAvailableItems}</p>
              ) : (
                <>
                  <div className="orders-picker-row">
                    <label>
                      {copy.menuItemLabel}
                      <select
                        value={pickerItemId}
                        disabled={busy}
                        onChange={(event) =>
                          setPickerItemId(event.target.value)
                        }
                      >
                        {availableMenu.map((item) => (
                          <option key={item.id} value={item.id}>
                            {menuItemName(item, locale)} —{" "}
                            {formatMinorAmount(
                              item.price_minor,
                              item.currency,
                              locale,
                            )}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      {copy.quantityLabel}
                      <input
                        dir="ltr"
                        type="number"
                        min={1}
                        max={999}
                        value={pickerQty}
                        disabled={busy}
                        onChange={(event) => setPickerQty(event.target.value)}
                      />
                    </label>
                    <button
                      type="button"
                      disabled={busy || !pickerItemId}
                      onClick={addDraftItem}
                    >
                      {copy.addItemBtn}
                    </button>
                  </div>

                  {draftItems.length > 0 && (
                    <div>
                      <h4>{copy.selectedItemsHeading}</h4>
                      <ul className="orders-draft-list">
                        {draftItems.map((entry) => {
                          const item = menuById.get(entry.menu_item_id);
                          const label = item
                            ? menuItemName(item, locale)
                            : entry.menu_item_id;
                          const lineTotal = item
                            ? item.price_minor * entry.quantity
                            : 0;
                          return (
                            <li
                              key={entry.menu_item_id}
                              className="orders-draft-row"
                            >
                              <span>
                                <bdi>{label}</bdi> × {entry.quantity}
                              </span>
                              <bdi className="billing-tabular">
                                {formatMinorAmount(
                                  lineTotal,
                                  item?.currency ?? previewCurrency,
                                  locale,
                                )}
                              </bdi>
                              <button
                                type="button"
                                disabled={busy}
                                onClick={() =>
                                  removeDraftItem(entry.menu_item_id)
                                }
                              >
                                {copy.removeItemBtn}
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                      <div className="billing-total-row">
                        <span>{copy.estimatedTotal}</span>
                        <strong>
                          <bdi>
                            {formatMinorAmount(
                              previewTotalMinor,
                              previewCurrency,
                              locale,
                            )}
                          </bdi>
                        </strong>
                      </div>
                    </div>
                  )}

                  <div className="orders-form-grid">
                    {customers.length > 0 && (
                      <label>
                        {copy.customerLabel}
                        <select
                          value={customerId}
                          disabled={busy}
                          onChange={(event) => {
                            clearPendingCreate();
                            setCustomerId(event.target.value);
                          }}
                        >
                          <option value="">{copy.noCustomer}</option>
                          {customers.map((customer) => (
                            <option key={customer.id} value={customer.id}>
                              {customer.full_name}
                            </option>
                          ))}
                        </select>
                      </label>
                    )}
                    {locations.length > 0 && (
                      <label>
                        {copy.locationLabel}
                        <select
                          value={locationId}
                          disabled={busy}
                          onChange={(event) => {
                            clearPendingCreate();
                            setLocationId(event.target.value);
                          }}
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
                    )}
                    <label>
                      {copy.guestName}
                      <input
                        maxLength={120}
                        value={guestName}
                        disabled={busy}
                        onChange={(event) => {
                          clearPendingCreate();
                          setGuestName(event.target.value);
                        }}
                      />
                    </label>
                    <label>
                      {copy.guestPhone}
                      <input
                        dir="ltr"
                        maxLength={32}
                        value={guestPhone}
                        disabled={busy}
                        onChange={(event) => {
                          clearPendingCreate();
                          setGuestPhone(event.target.value);
                        }}
                      />
                    </label>
                    <label>
                      {copy.guestEmail}
                      <input
                        dir="ltr"
                        type="email"
                        maxLength={254}
                        value={guestEmail}
                        disabled={busy}
                        onChange={(event) => {
                          clearPendingCreate();
                          setGuestEmail(event.target.value);
                        }}
                      />
                    </label>
                  </div>
                  <label>
                    {copy.notes}
                    <textarea
                      maxLength={500}
                      value={notes}
                      disabled={busy}
                      onChange={(event) => {
                        clearPendingCreate();
                        setNotes(event.target.value);
                      }}
                    />
                  </label>
                  <div className="orders-actions">
                    <button
                      type="submit"
                      className="orders-primary-btn"
                      disabled={busy || !!deadline}
                    >
                      {busy ? copy.submitting : copy.submitOrderBtn}
                    </button>
                  </div>
                </>
              )}
            </form>
          )}

          <div className="orders-panel">
            <div className="orders-filters">
              <label>
                {copy.filterStatus}
                <select
                  value={filterStatus}
                  disabled={busy}
                  onChange={(event) => {
                    setFilterStatus(event.target.value as "" | OrderStatus);
                    setCursorHistory([]);
                    setCurrentCursor(null);
                  }}
                >
                  <option value="">{copy.allStatuses}</option>
                  {ORDER_STATUSES.map((st) => (
                    <option key={st} value={st}>
                      {copy.statuses[st]}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {loading ? (
              <p role="status">{copy.loading}</p>
            ) : orders.length === 0 ? (
              <p className="orders-empty">{copy.empty}</p>
            ) : (
              <ul className="orders-list">
                {orders.map((order) => {
                  const forward = nextForwardAction(order.status);
                  return (
                    <li key={order.id} className="orders-card">
                      <div className="orders-card-header">
                        <div>
                          <strong>
                            <bdi dir="ltr">{order.order_number}</bdi>
                          </strong>
                          <p className="profile-hint">
                            {copy.sources[order.source]} ·{" "}
                            {formatDateTime(order.submitted_at, locale)}
                            {order.guest_name ? (
                              <>
                                {" "}
                                · <bdi>{order.guest_name}</bdi>
                              </>
                            ) : null}
                          </p>
                        </div>
                        <span
                          className="orders-badge"
                          data-status={order.status}
                        >
                          {copy.statuses[order.status]}
                        </span>
                      </div>
                      <div className="orders-card-meta">
                        <strong className="billing-tabular">
                          <bdi>
                            {formatMinorAmount(
                              order.total_minor,
                              order.currency,
                              locale,
                            )}
                          </bdi>
                        </strong>
                        <span className="profile-hint">
                          {order.item_count} {copy.itemsCount}
                        </span>
                      </div>
                      <div className="orders-actions">
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => void openDetail(order)}
                        >
                          {copy.viewDetail}
                        </button>
                        {canWrite && forward && (
                          <button
                            type="button"
                            className="orders-primary-btn"
                            disabled={busy || !!deadline}
                            onClick={() =>
                              void executeTransition(
                                order,
                                `"${order.version}"`,
                                forward,
                              )
                            }
                          >
                            {copy.actions[forward]}
                          </button>
                        )}
                        {canWrite && canCancelOrder(order.status) && (
                          <button
                            type="button"
                            className="orders-danger-btn"
                            disabled={busy || !!deadline}
                            onClick={() => {
                              setCancelReason("");
                              setCancelTarget({
                                order,
                                etag: `"${order.version}"`,
                              });
                            }}
                          >
                            {copy.actions.cancel}
                          </button>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}

            <div className="orders-pagination">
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
            ref={cancelDialogRef}
            onClose={() => setCancelTarget(null)}
            aria-labelledby="cancel-order-dialog-title"
          >
            <h3 id="cancel-order-dialog-title">{copy.cancelDialogTitle}</h3>
            <p>{copy.cancelDialogBody}</p>
            {cancelTarget && (
              <p>
                <strong>
                  <bdi dir="ltr">{cancelTarget.order.order_number}</bdi>
                </strong>
              </p>
            )}
            <label>
              {copy.cancellationReason}
              <input
                maxLength={200}
                placeholder={copy.cancelReasonPlaceholder}
                value={cancelReason}
                disabled={busy}
                onChange={(event) => setCancelReason(event.target.value)}
              />
            </label>
            <div className="orders-dialog-actions">
              <button
                type="button"
                onClick={() => setCancelTarget(null)}
                disabled={busy}
              >
                {copy.cancel}
              </button>
              <button
                type="button"
                className="orders-danger-btn"
                disabled={busy || !cancelTarget}
                onClick={() => {
                  if (cancelTarget) {
                    void executeTransition(
                      cancelTarget.order,
                      cancelTarget.etag,
                      "cancel",
                      cancelReason,
                    );
                  }
                }}
              >
                {copy.confirmCancel}
              </button>
            </div>
          </dialog>
        </>
      )}
    </section>
  );
}
