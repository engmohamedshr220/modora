import { useEffect, useState, type FormEvent } from "react";
import { publicOrderMessages, type Locale } from "../i18n/messages";
import { formatMinorAmount } from "../workspaces/billingApi";
import type { OrderLineItem } from "../workspaces/ordersApi";
import {
  fetchPublicMenu,
  fetchPublicOrderStatus,
  fetchRecoverablePublicOrders,
  PublicOrderError,
  recoverPublicOrder,
  submitPublicOrder,
  type PublicMenuItem,
  type PublicMenuResponse,
  type PublicOrderCreatedResponse,
  type PublicOrderStatusResponse,
  type PublicOrderSubmitPayload,
  type RecoverablePublicOrderSummary,
} from "./publicOrderApi";

type CartLine = {
  item: PublicMenuItem;
  quantity: number;
};

function localizedItemName(item: PublicMenuItem, locale: Locale): string {
  return locale === "ar"
    ? item.name_ar || item.name_en
    : item.name_en || item.name_ar;
}

function localizedText(en: string, ar: string, locale: Locale): string {
  return locale === "ar" ? ar || en : en || ar;
}

function snapshotName(line: OrderLineItem, locale: Locale): string {
  return locale === "ar"
    ? line.name_ar_snapshot || line.name_en_snapshot
    : line.name_en_snapshot || line.name_ar_snapshot;
}

export function PublicMenuOrder({
  locale,
  slug,
}: {
  locale: Locale;
  slug: string;
}) {
  const copy = publicOrderMessages[locale];
  const [menu, setMenu] = useState<PublicMenuResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

  const [cart, setCart] = useState<CartLine[]>([]);
  const [guestName, setGuestName] = useState("");
  const [guestPhone, setGuestPhone] = useState("");
  const [guestEmail, setGuestEmail] = useState("");
  const [notes, setNotes] = useState("");

  // Per-attempt Idempotency-Key preserved across retries & reset on edit
  const [pendingSubmit, setPendingSubmit] = useState<{
    payload: PublicOrderSubmitPayload;
    key: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Kept STRICTLY in memory (never localStorage or sessionStorage)
  const [confirmation, setConfirmation] =
    useState<PublicOrderCreatedResponse | null>(null);
  const [statusToken, setStatusToken] = useState<string | null>(null);
  const [wasReplayed, setWasReplayed] = useState(false);
  const [copiedMsg, setCopiedMsg] = useState<string | null>(null);
  const [liveStatus, setLiveStatus] =
    useState<PublicOrderStatusResponse | null>(null);
  const [checkingStatus, setCheckingStatus] = useState(false);

  // Optional manual status lookup & verified-account recovery
  const [lookupOpen, setLookupOpen] = useState(false);
  const [lookupOrderId, setLookupOrderId] = useState("");
  const [lookupToken, setLookupToken] = useState("");
  const [lookupResult, setLookupResult] =
    useState<PublicOrderStatusResponse | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const [recoverableOrders, setRecoverableOrders] = useState<
    RecoverablePublicOrderSummary[] | null
  >(null);
  const [recoveringOrderId, setRecoveringOrderId] = useState<string | null>(
    null,
  );
  const [wasRecovered, setWasRecovered] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void fetchPublicMenu(locale, slug, controller.signal)
      .then((result) => {
        if (controller.signal.aborted) return;
        setMenu(result);
        setLoading(false);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setMenu(null);
        setLoading(false);
      });
    void fetchRecoverablePublicOrders(locale, slug, controller.signal)
      .then((orders) => {
        if (controller.signal.aborted) return;
        setRecoverableOrders(orders);
      })
      .catch(() => {
        if (controller.signal.aborted) return;
        setRecoverableOrders(null);
      });
    return () => controller.abort();
  }, [locale, slug, tick]);

  if (loading) return null;

  // When orders entitlement is disabled, menu is unpublished, or unavailable, hide silently
  // so non-menu public profiles do not emit unrelated alert banners.
  if (!menu) return null;

  const cartTotalMinor = cart.reduce(
    (sum, line) => sum + line.item.price_minor * line.quantity,
    0,
  );

  function addToCart(item: PublicMenuItem) {
    if (!item.is_available) return;
    setPendingSubmit(null);
    setErrorMsg(null);
    setCart((prev) => {
      const existing = prev.find((line) => line.item.id === item.id);
      if (existing) {
        return prev.map((line) =>
          line.item.id === item.id
            ? { ...line, quantity: Math.min(999, line.quantity + 1) }
            : line,
        );
      }
      return [...prev, { item, quantity: 1 }];
    });
  }

  function updateQty(itemId: string, delta: number) {
    setPendingSubmit(null);
    setErrorMsg(null);
    setCart((prev) =>
      prev
        .map((line) =>
          line.item.id === itemId
            ? { ...line, quantity: Math.min(999, line.quantity + delta) }
            : line,
        )
        .filter((line) => line.quantity > 0),
    );
  }

  function removeFromCart(itemId: string) {
    setPendingSubmit(null);
    setErrorMsg(null);
    setCart((prev) => prev.filter((line) => line.item.id !== itemId));
  }

  async function executeSubmit(payload: PublicOrderSubmitPayload, key: string) {
    if (busy) return;
    setBusy(true);
    setErrorMsg(null);
    setPendingSubmit({ payload, key });
    try {
      const result = await submitPublicOrder(locale, slug, payload, key);
      setPendingSubmit(null);
      setConfirmation(result.order);
      setWasReplayed(result.replayed);
      setWasRecovered(false);
      setStatusToken(result.order.public_status_token ?? null);
      setLiveStatus(null);
      setCart([]);
      setGuestName("");
      setGuestPhone("");
      setGuestEmail("");
      setNotes("");
      if (payload.account_recovery) {
        setRecoverableOrders((prev) => {
          const summary: RecoverablePublicOrderSummary = {
            id: result.order.id,
            order_number: result.order.order_number,
            status: result.order.status,
          };
          const existing = prev ?? [];
          return [
            summary,
            ...existing.filter((entry) => entry.id !== summary.id),
          ].slice(0, 25);
        });
      }
    } catch (error) {
      if (error instanceof PublicOrderError) {
        if (error.code === "menu_item_unavailable") {
          setPendingSubmit(null);
          setErrorMsg(copy.errors.unavailableItem);
          setTick((v) => v + 1);
          return;
        }
        if (error.code === "rate_limited") {
          setErrorMsg(copy.errors.limited);
          return;
        }
        if (error.code === "idempotency_key_reused") {
          setPendingSubmit(null);
          setErrorMsg(copy.errors.keyReused);
          return;
        }
        if (error.code === "transport_error") {
          setErrorMsg(copy.errors.failed);
          return;
        }
        setPendingSubmit(null);
        setErrorMsg(copy.errors.failed);
      } else {
        setErrorMsg(copy.errors.failed);
      }
    } finally {
      setBusy(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (pendingSubmit) {
      void executeSubmit(pendingSubmit.payload, pendingSubmit.key);
      return;
    }
    const name = guestName.trim();
    const phone = guestPhone.trim();
    const email = guestEmail.trim();
    if (cart.length === 0 || !name || (!phone && !email)) {
      setErrorMsg(copy.invalidForm);
      return;
    }
    const payload: PublicOrderSubmitPayload = {
      items: cart.map((line) => ({
        menu_item_id: line.item.id,
        quantity: line.quantity,
      })),
      guest_name: name,
      guest_phone: phone,
      guest_email: email,
      notes: notes.trim(),
      ...(recoverableOrders !== null ? { account_recovery: true } : {}),
    };
    void executeSubmit(payload, crypto.randomUUID());
  }

  async function handleRecoverOrder(orderId: string) {
    if (recoveringOrderId) return;
    setRecoveringOrderId(orderId);
    setLookupError(null);
    setErrorMsg(null);
    try {
      const recovered = await recoverPublicOrder(locale, slug, orderId);
      setConfirmation(recovered);
      setStatusToken(recovered.public_status_token ?? null);
      setWasReplayed(false);
      setWasRecovered(true);
      setLiveStatus(null);
      setCopiedMsg(null);
    } catch (error) {
      if (error instanceof PublicOrderError && error.code === "rate_limited") {
        setLookupError(copy.errors.limited);
      } else {
        setLookupError(copy.errors.notFound);
      }
    } finally {
      setRecoveringOrderId(null);
    }
  }

  async function refreshConfirmedStatus() {
    if (!confirmation || !statusToken || checkingStatus) return;
    setCheckingStatus(true);
    setErrorMsg(null);
    try {
      const status = await fetchPublicOrderStatus(
        locale,
        slug,
        confirmation.id,
        statusToken,
      );
      setLiveStatus(status);
    } catch (error) {
      if (error instanceof PublicOrderError && error.code === "rate_limited") {
        setErrorMsg(copy.errors.limited);
      } else {
        setErrorMsg(copy.errors.notFound);
      }
    } finally {
      setCheckingStatus(false);
    }
  }

  async function handleCopyToken(token: string) {
    try {
      await navigator.clipboard.writeText(token);
      setCopiedMsg(copy.copiedToken);
    } catch {
      setCopiedMsg(copy.copyFailed);
    }
  }

  async function handleLookup(event: FormEvent) {
    event.preventDefault();
    const orderId = lookupOrderId.trim();
    const token = lookupToken.trim();
    if (!orderId || !token) {
      setLookupError(copy.invalidLookup);
      return;
    }
    setCheckingStatus(true);
    setLookupError(null);
    setLookupResult(null);
    try {
      const result = await fetchPublicOrderStatus(locale, slug, orderId, token);
      setLookupResult(result);
    } catch (error) {
      if (error instanceof PublicOrderError && error.code === "rate_limited") {
        setLookupError(copy.errors.limited);
      } else {
        setLookupError(copy.errors.notFound);
      }
    } finally {
      setCheckingStatus(false);
    }
  }

  const activeItems = confirmation
    ? (liveStatus?.line_items ?? confirmation.line_items)
    : [];
  const activeStatus = liveStatus?.status ?? confirmation?.status;

  return (
    <section
      className="public-menu-order"
      aria-labelledby="public-menu-heading"
    >
      <h2 id="public-menu-heading">{copy.heading}</h2>

      {confirmation && activeStatus ? (
        <div className="public-order-confirmation" role="status">
          <h3>{copy.confirmationHeading}</h3>
          <dl className="orders-meta-grid">
            <div>
              <dt>{copy.orderNumberLabel}</dt>
              <dd>
                <bdi dir="ltr">{confirmation.order_number}</bdi>
              </dd>
            </div>
            <div>
              <dt>{copy.orderIdLabel}</dt>
              <dd>
                <code dir="ltr">{confirmation.id}</code>
              </dd>
            </div>
            <div>
              <dt>{copy.statusLabel}</dt>
              <dd>
                <span className="orders-badge" data-status={activeStatus}>
                  {copy.statuses[activeStatus]}
                </span>
              </dd>
            </div>
            <div>
              <dt>{copy.total}</dt>
              <dd className="billing-tabular">
                <bdi>
                  {formatMinorAmount(
                    liveStatus?.total_minor ?? confirmation.total_minor,
                    liveStatus?.currency ?? confirmation.currency,
                    locale,
                  )}
                </bdi>
              </dd>
            </div>
          </dl>

          {wasReplayed && !statusToken && (
            <p className="profile-hint">{copy.replayedNotice}</p>
          )}
          {wasRecovered && (
            <p className="profile-hint">{copy.recoveredNotice}</p>
          )}

          {statusToken && (
            <div className="public-token-box">
              <strong>{copy.tokenHeading}</strong>
              <p className="profile-hint">{copy.tokenWarning}</p>
              <code dir="ltr">{statusToken}</code>
              <div className="orders-actions">
                <button
                  type="button"
                  onClick={() => void handleCopyToken(statusToken)}
                >
                  {copy.copyToken}
                </button>
                <button
                  type="button"
                  className="orders-primary-btn"
                  disabled={checkingStatus}
                  onClick={() => void refreshConfirmedStatus()}
                >
                  {checkingStatus ? copy.checkingStatus : copy.refreshStatus}
                </button>
              </div>
              {copiedMsg && <p className="profile-hint">{copiedMsg}</p>}
            </div>
          )}

          <ul className="orders-draft-list">
            {activeItems.map((line) => (
              <li key={line.id} className="orders-draft-row">
                <span>
                  <bdi>{snapshotName(line, locale)}</bdi> × {line.quantity}
                </span>
                <bdi className="billing-tabular">
                  {formatMinorAmount(
                    line.line_total_minor,
                    line.currency,
                    locale,
                  )}
                </bdi>
              </li>
            ))}
          </ul>

          {errorMsg && (
            <p className="orders-error" role="alert">
              {errorMsg}
            </p>
          )}

          <button
            type="button"
            onClick={() => {
              setConfirmation(null);
              setStatusToken(null);
              setLiveStatus(null);
              setCopiedMsg(null);
              setWasReplayed(false);
            }}
          >
            {copy.newOrder}
          </button>
        </div>
      ) : (
        <>
          {errorMsg && (
            <p className="orders-error" role="alert">
              {errorMsg}
            </p>
          )}

          {menu.items.length === 0 ? (
            <p className="menu-empty">{copy.empty}</p>
          ) : (
            <ul className="menu-list">
              {menu.items.map((item) => {
                const category = localizedText(
                  item.category_en,
                  item.category_ar,
                  locale,
                );
                const desc = localizedText(
                  item.description_en,
                  item.description_ar,
                  locale,
                );
                return (
                  <li key={item.id} className="menu-card">
                    <div className="menu-card-header">
                      <div>
                        <strong>
                          <bdi>{localizedItemName(item, locale)}</bdi>
                        </strong>
                        {category && (
                          <p className="profile-hint">
                            <bdi>{category}</bdi>
                          </p>
                        )}
                      </div>
                      {!item.is_available && (
                        <span className="menu-badge" data-available="false">
                          {copy.soldOut}
                        </span>
                      )}
                    </div>
                    {desc && (
                      <p className="menu-description">
                        <bdi>{desc}</bdi>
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
                      <button
                        type="button"
                        disabled={!item.is_available || busy}
                        onClick={() => addToCart(item)}
                      >
                        {item.is_available ? copy.addToCart : copy.soldOut}
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}

          <form className="orders-panel" onSubmit={handleSubmit} noValidate>
            <h3>{copy.cartHeading}</h3>
            {cart.length === 0 ? (
              <p className="orders-empty">{copy.cartEmpty}</p>
            ) : (
              <>
                <ul className="orders-draft-list">
                  {cart.map((line) => (
                    <li key={line.item.id} className="orders-draft-row">
                      <span>
                        <bdi>{localizedItemName(line.item, locale)}</bdi>
                      </span>
                      <div className="public-qty-controls">
                        <button
                          type="button"
                          aria-label={copy.decreaseQty}
                          disabled={busy}
                          onClick={() => updateQty(line.item.id, -1)}
                        >
                          −
                        </button>
                        <span className="billing-tabular">{line.quantity}</span>
                        <button
                          type="button"
                          aria-label={copy.increaseQty}
                          disabled={busy}
                          onClick={() => updateQty(line.item.id, 1)}
                        >
                          +
                        </button>
                      </div>
                      <bdi className="billing-tabular">
                        {formatMinorAmount(
                          line.item.price_minor * line.quantity,
                          line.item.currency,
                          locale,
                        )}
                      </bdi>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => removeFromCart(line.item.id)}
                      >
                        {copy.remove}
                      </button>
                    </li>
                  ))}
                </ul>
                <div className="billing-total-row">
                  <strong>{copy.total}</strong>
                  <strong>
                    <bdi>
                      {formatMinorAmount(cartTotalMinor, menu.currency, locale)}
                    </bdi>
                  </strong>
                </div>
              </>
            )}

            <div className="orders-form-grid">
              <label>
                {copy.guestName}
                <input
                  maxLength={120}
                  value={guestName}
                  disabled={busy}
                  onChange={(event) => {
                    setPendingSubmit(null);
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
                    setPendingSubmit(null);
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
                    setPendingSubmit(null);
                    setGuestEmail(event.target.value);
                  }}
                />
              </label>
            </div>
            <p className="profile-hint">{copy.contactHint}</p>
            <p className="profile-hint">
              {recoverableOrders !== null
                ? copy.accountRecoveryEnabled
                : copy.accountRecoverySignInHint}
            </p>
            <label>
              {copy.notes}
              <textarea
                maxLength={500}
                value={notes}
                disabled={busy}
                onChange={(event) => {
                  setPendingSubmit(null);
                  setNotes(event.target.value);
                }}
              />
            </label>
            <div className="orders-actions">
              <button
                type="submit"
                className="orders-primary-btn"
                disabled={busy}
              >
                {busy
                  ? copy.submitting
                  : pendingSubmit
                    ? copy.retrySubmit
                    : copy.submitOrder}
              </button>
              {pendingSubmit && !busy && (
                <button
                  type="button"
                  onClick={() => {
                    setPendingSubmit(null);
                    setErrorMsg(null);
                  }}
                >
                  {copy.discardAttempt}
                </button>
              )}
            </div>
          </form>
        </>
      )}

      <div className="public-order-lookup">
        <button
          type="button"
          onClick={() => setLookupOpen((open) => !open)}
          aria-expanded={lookupOpen}
        >
          {copy.statusLookupToggle}
        </button>
        {lookupOpen && (
          <form className="orders-panel" onSubmit={handleLookup} noValidate>
            {recoverableOrders !== null && (
              <div className="public-recoverable-orders">
                <h3>{copy.recoverableOrdersHeading}</h3>
                {recoverableOrders.length === 0 ? (
                  <p className="profile-hint">{copy.recoverableOrdersEmpty}</p>
                ) : (
                  <ul className="orders-draft-list">
                    {recoverableOrders.map((entry) => (
                      <li key={entry.id} className="orders-draft-row">
                        <span>
                          <bdi dir="ltr">{entry.order_number}</bdi>
                        </span>
                        <span
                          className="orders-badge"
                          data-status={entry.status}
                        >
                          {copy.statuses[entry.status]}
                        </span>
                        <button
                          type="button"
                          disabled={recoveringOrderId !== null}
                          onClick={() => void handleRecoverOrder(entry.id)}
                        >
                          {recoveringOrderId === entry.id
                            ? copy.recoveringToken
                            : copy.recoverTokenBtn}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}
            <h3>{copy.statusLookupHeading}</h3>
            <div className="orders-form-grid">
              <label>
                {copy.statusLookupOrderId}
                <input
                  dir="ltr"
                  value={lookupOrderId}
                  disabled={checkingStatus}
                  onChange={(event) => setLookupOrderId(event.target.value)}
                />
              </label>
              <label>
                {copy.statusLookupToken}
                <input
                  dir="ltr"
                  value={lookupToken}
                  disabled={checkingStatus}
                  onChange={(event) => setLookupToken(event.target.value)}
                />
              </label>
            </div>
            <div className="orders-actions">
              <button type="submit" disabled={checkingStatus}>
                {checkingStatus ? copy.checkingStatus : copy.checkStatusBtn}
              </button>
            </div>
            {lookupError && (
              <p className="orders-error" role="alert">
                {lookupError}
              </p>
            )}
            {lookupResult && (
              <dl className="orders-meta-grid" role="status">
                <div>
                  <dt>{copy.orderNumberLabel}</dt>
                  <dd>
                    <bdi dir="ltr">{lookupResult.order_number}</bdi>
                  </dd>
                </div>
                <div>
                  <dt>{copy.statusLabel}</dt>
                  <dd>
                    <span
                      className="orders-badge"
                      data-status={lookupResult.status}
                    >
                      {copy.statuses[lookupResult.status]}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>{copy.total}</dt>
                  <dd className="billing-tabular">
                    <bdi>
                      {formatMinorAmount(
                        lookupResult.total_minor,
                        lookupResult.currency,
                        locale,
                      )}
                    </bdi>
                  </dd>
                </div>
              </dl>
            )}
          </form>
        )}
      </div>
    </section>
  );
}
