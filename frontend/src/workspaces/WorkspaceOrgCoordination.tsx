import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { orgCoordinationMessages, type Locale } from "../i18n/messages";
import { listLocations, listProviders, listServices } from "./catalogApi";
import { listCustomers } from "./customerApi";
import { listAppointments } from "./appointmentDecisionsApi";
import { listFreeBusyGrants } from "./freeBusyApi";
import {
  cancelWaitlistEntry,
  createWaitlistEntry,
  getRoomCoordination,
  listWaitlistEntries,
  OrgCoordinationError,
  promoteWaitlistEntry,
  transferAppointment,
  type RoomCoordination,
  type WaitlistEntry,
} from "./orgCoordinationApi";

function instant(value: string): string {
  return new Date(value).toISOString();
}
function resourceIds(value: string): string[] {
  return value
    .split(",")
    .map((v) => v.trim())
    .filter(Boolean);
}
function cursorFromLink(link: string | null): string | null {
  if (!link) return null;
  try {
    const url = new URL(link, window.location.origin);
    return url.pathname === "/v1/appointment_waitlist"
      ? url.searchParams.get("cursor")
      : null;
  } catch {
    return null;
  }
}

export function WorkspaceOrgCoordination({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const [mounted, setMounted] = useState(false);
  return (
    <details
      onToggle={(event) => {
        if (event.currentTarget.open) setMounted(true);
      }}
    >
      <summary>{orgCoordinationMessages[locale].title}</summary>
      {mounted && (
        <OrgCoordinationPanel locale={locale} workspace={workspace} />
      )}
    </details>
  );
}

function OrgCoordinationPanel({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const t = orgCoordinationMessages[locale];
  const today = new Date().toISOString().slice(0, 10);
  const [location, setLocation] = useState("");
  const [startDate, setStartDate] = useState(today);
  const [endDate, setEndDate] = useState(today);
  const [resource, setResource] = useState("");
  const [grant, setGrant] = useState("");
  const [roomData, setRoomData] = useState<RoomCoordination | null>(null);
  const [appointment, setAppointment] = useState("");
  const [provider, setProvider] = useState("");
  const [transferLocation, setTransferLocation] = useState("");
  const [transferStart, setTransferStart] = useState("");
  const [transferResources, setTransferResources] = useState("");
  const [customer, setCustomer] = useState("");
  const [service, setService] = useState("");
  const [waitLocation, setWaitLocation] = useState("");
  const [preferredStart, setPreferredStart] = useState("");
  const [preferredEnd, setPreferredEnd] = useState("");
  const [priority, setPriority] = useState<"normal" | "urgent">("normal");
  const [status, setStatus] = useState("");
  const [priorityFilter, setPriorityFilter] = useState("");
  const [page, setPage] = useState<{
    results: WaitlistEntry[];
    next: string | null;
    previous: string | null;
  }>({ results: [], next: null, previous: null });
  const [cursor, setCursor] = useState<string | null>(null);
  const [reloadVersion, setReloadVersion] = useState(0);
  const requestGeneration = useRef(0);
  const accessGeneration = useRef(0);
  const [notice, setNotice] = useState("");
  const [choices, setChoices] = useState<{
    locations: { id: string; name: string }[];
    providers: { id: string; name: string }[];
    services: { id: string; name: string }[];
    customers: { id: string; name: string }[];
    appointments: { id: string; name: string }[];
    grants: { id: string; name: string }[];
  }>({
    locations: [],
    providers: [],
    services: [],
    customers: [],
    appointments: [],
    grants: [],
  });
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<{
    action: "promote" | "cancel";
    entry: WaitlistEntry;
  } | null>(null);
  const [promoteProvider, setPromoteProvider] = useState("");
  const [promoteStart, setPromoteStart] = useState("");
  const [promoteResources, setPromoteResources] = useState("");
  const dialogRef = useRef<HTMLDialogElement>(null);
  const keys = useRef({
    transfer: crypto.randomUUID(),
    create: crypto.randomUUID(),
    action: crypto.randomUUID(),
  });

  useEffect(() => {
    const controller = new AbortController();
    const generation = accessGeneration.current;
    const label = (value: { en?: string; ar?: string }) =>
      value[locale] || value.en || value.ar || "";
    void Promise.allSettled([
      listLocations(locale, workspace, { isActive: true }, controller.signal),
      listProviders(locale, workspace, { isActive: true }, controller.signal),
      listServices(
        locale,
        workspace,
        { isActive: true, bookingModel: "appointment" },
        controller.signal,
      ),
      listCustomers(locale, workspace, { isActive: true }, controller.signal),
      listAppointments(locale, workspace, { limit: 100 }, controller.signal),
      listFreeBusyGrants(
        locale,
        workspace,
        {
          limit: 100,
          direction: "incoming",
          status: "active",
          subjectType: "resource",
        },
        controller.signal,
      ),
    ]).then(
      ([locations, providers, services, customers, appointments, grants]) => {
        if (
          controller.signal.aborted ||
          generation !== accessGeneration.current
        )
          return;
        setChoices({
          locations:
            locations.status === "fulfilled"
              ? locations.value.results.map((row) => ({
                  id: row.id,
                  name: label(row.name),
                }))
              : [],
          providers:
            providers.status === "fulfilled"
              ? providers.value.results.map((row) => ({
                  id: row.id,
                  name: label(row.display_name),
                }))
              : [],
          services:
            services.status === "fulfilled"
              ? services.value.results.map((row) => ({
                  id: row.id,
                  name: label(row.name),
                }))
              : [],
          customers:
            customers.status === "fulfilled"
              ? customers.value.results.map((row) => ({
                  id: row.id,
                  name: row.full_name,
                }))
              : [],
          appointments:
            appointments.status === "fulfilled"
              ? appointments.value.results
                  .filter(
                    (row) =>
                      row.status === "confirmed" || row.status === "requested",
                  )
                  .map((row) => ({
                    id: row.id,
                    name: `${row.starts_at} · ${row.status}`,
                  }))
              : [],
          grants:
            grants.status === "fulfilled"
              ? grants.value.results
                  .filter(
                    (row) =>
                      row.subject_type === "resource" &&
                      row.status === "active" &&
                      (!row.expires_at ||
                        Date.parse(row.expires_at) > Date.now()),
                  )
                  .map((row) => ({ id: row.id, name: row.id }))
              : [],
        });
      },
    );
    return () => controller.abort();
  }, [locale, workspace]);

  const conceal = useCallback(() => {
    accessGeneration.current += 1;
    requestGeneration.current += 1;
    setPage({ results: [], next: null, previous: null });
    setRoomData(null);
    setChoices({
      locations: [],
      providers: [],
      services: [],
      customers: [],
      appointments: [],
      grants: [],
    });
    dialogRef.current?.close();
    setDialog(null);
  }, []);
  const errorMessage = useCallback(
    (error: unknown, room = false) => {
      if (error instanceof OrgCoordinationError) {
        if (error.code === "authentication_required") {
          conceal();
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return "";
        }
        if (
          ["entitlement_required", "permission_denied", "not_found"].includes(
            error.code,
          )
        ) {
          conceal();
          return error.code === "entitlement_required"
            ? t.entitlement
            : t.error;
        }
        if (error.code === "booking_conflict") return t.conflict;
        if (error.code === "precondition_failed") return t.stale;
        if (room && error.code === "validation_error") return t.limit;
      }
      return t.error;
    },
    [t, conceal],
  );
  const reload = useCallback(() => {
    requestGeneration.current += 1;
    setReloadVersion((value) => value + 1);
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const generation = ++requestGeneration.current;
    const query = new URLSearchParams();
    if (cursor) query.set("cursor", cursor);
    if (status) query.set("status", status);
    if (priorityFilter) query.set("priority", priorityFilter);
    void listWaitlistEntries(locale, workspace, query, controller.signal)
      .then((result) => {
        if (
          !controller.signal.aborted &&
          requestGeneration.current === generation
        )
          setPage(result);
      })
      .catch((error: unknown) => {
        if (
          controller.signal.aborted ||
          requestGeneration.current !== generation
        )
          return;
        if (
          error instanceof OrgCoordinationError &&
          error.code === "authentication_required"
        ) {
          conceal();
          window.dispatchEvent(new Event("workspace-authority-lost"));
        } else if (
          error instanceof OrgCoordinationError &&
          ["entitlement_required", "permission_denied", "not_found"].includes(
            error.code,
          )
        ) {
          conceal();
          setNotice(
            error.code === "entitlement_required" ? t.entitlement : t.error,
          );
        }
      });
    return () => controller.abort();
  }, [
    cursor,
    locale,
    priorityFilter,
    status,
    workspace,
    t.entitlement,
    t.error,
    reloadVersion,
    conceal,
  ]);
  useEffect(() => {
    if (dialog && !dialogRef.current?.open) dialogRef.current?.showModal();
  }, [dialog]);

  async function showRooms(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setBusy(true);
    const generation = accessGeneration.current;
    try {
      const query = new URLSearchParams({
        location_id: location,
        start_date: startDate,
        end_date: endDate,
      });
      if (resource.trim()) query.set("resource_id", resource.trim());
      if (grant.trim()) query.set("grant_id", grant.trim());
      const result = await getRoomCoordination(locale, workspace, query);
      if (generation === accessGeneration.current) setRoomData(result);
    } catch (error) {
      if (generation === accessGeneration.current) {
        setRoomData(null);
        setNotice(errorMessage(error, true));
      }
    } finally {
      setBusy(false);
    }
  }
  async function transfer(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setBusy(true);
    const generation = accessGeneration.current;
    try {
      await transferAppointment(
        locale,
        workspace,
        appointment.trim(),
        {
          provider_id: provider.trim(),
          location_id: transferLocation.trim(),
          starts_at: instant(transferStart),
          resource_ids: resourceIds(transferResources),
        },
        keys.current.transfer,
      );
      if (generation === accessGeneration.current) {
        keys.current.transfer = crypto.randomUUID();
        setNotice(t.success);
      }
    } catch (error) {
      if (generation === accessGeneration.current)
        setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function add(event: FormEvent) {
    event.preventDefault();
    setNotice("");
    setBusy(true);
    const generation = accessGeneration.current;
    try {
      await createWaitlistEntry(
        locale,
        workspace,
        {
          customer_id: customer.trim(),
          service_id: service.trim(),
          location_id: waitLocation.trim(),
          preferred_start: instant(preferredStart),
          preferred_end: instant(preferredEnd),
          priority,
        },
        keys.current.create,
      );
      if (generation === accessGeneration.current) {
        keys.current.create = crypto.randomUUID();
        setNotice(t.success);
        setCursor(null);
        reload();
      }
    } catch (error) {
      if (generation === accessGeneration.current)
        setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  async function confirmAction(event: FormEvent) {
    event.preventDefault();
    if (!dialog) return;
    setNotice("");
    setBusy(true);
    const generation = accessGeneration.current;
    try {
      if (dialog.action === "cancel")
        await cancelWaitlistEntry(
          locale,
          workspace,
          dialog.entry,
          keys.current.action,
        );
      else
        await promoteWaitlistEntry(
          locale,
          workspace,
          dialog.entry,
          {
            provider_id: promoteProvider.trim(),
            starts_at: instant(promoteStart),
            resource_ids: resourceIds(promoteResources),
          },
          keys.current.action,
        );
      if (generation === accessGeneration.current) {
        keys.current.action = crypto.randomUUID();
        dialogRef.current?.close();
        setDialog(null);
        setNotice(t.success);
        reload();
      }
    } catch (error) {
      if (generation === accessGeneration.current)
        setNotice(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }
  const resetKey = (which: "create" | "transfer" | "action") => {
    keys.current[which] = crypto.randomUUID();
  };
  return (
    <section
      className="workspace-card"
      aria-labelledby="org-coordination-title"
    >
      <h2 id="org-coordination-title">{t.title}</h2>
      <p>{t.timeZoneHelp}</p>
      {Object.entries(choices).map(([kind, items]) => (
        <datalist id={`org-${kind}-${workspace}`} key={kind}>
          {items.map((item) => (
            <option key={item.id} value={item.id} label={item.name} />
          ))}
        </datalist>
      ))}
      {notice && !dialog && <p role="status">{notice}</p>}
      <section>
        <h3>{t.rooms}</h3>
        <form onSubmit={showRooms}>
          <label>
            {t.location}
            <input
              required
              list={`org-locations-${workspace}`}
              value={location}
              onChange={(e) => setLocation(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.startDate}
            <input
              required
              type="date"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </label>
          <label>
            {t.endDate}
            <input
              required
              type="date"
              value={endDate}
              onChange={(e) => setEndDate(e.target.value)}
            />
          </label>
          <label>
            {t.resource}
            <input
              value={resource}
              onChange={(e) => setResource(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.grant}
            <input
              value={grant}
              list={`org-grants-${workspace}`}
              onChange={(e) => setGrant(e.target.value)}
              dir="ltr"
            />
          </label>
          <button disabled={busy}>{t.show}</button>
        </form>
        {roomData && (
          <div>
            <p>
              {roomData.location_name[locale] || roomData.location_name.en} ·{" "}
              <bdi>{roomData.time_zone}</bdi>
            </p>
            {roomData.rooms.map((room) => (
              <article key={room.resource_id}>
                <h4>
                  {room.name[locale] || room.name.en} · <bdi>{room.code}</bdi>
                </h4>
                <ul>
                  {room.appointments.map((item) => (
                    <li key={item.id}>
                      <bdi>
                        {item.local_starts_at} — {item.local_ends_at}
                      </bdi>
                    </li>
                  ))}
                </ul>
              </article>
            ))}
            {roomData.opaque_partner_busy_intervals.length > 0 && (
              <>
                <h4>{t.partner}</h4>
                <ul>
                  {roomData.opaque_partner_busy_intervals.map((item) => (
                    <li key={item.occupied_start}>
                      {t.unavailable}:{" "}
                      <bdi>
                        {item.occupied_start} — {item.occupied_end}
                      </bdi>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </div>
        )}
      </section>
      <section>
        <h3>{t.transfer}</h3>
        <form onSubmit={transfer} onChange={() => resetKey("transfer")}>
          <label>
            {t.appointment}
            <input
              required
              value={appointment}
              list={`org-appointments-${workspace}`}
              onChange={(e) => setAppointment(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.provider}
            <input
              required
              list={`org-providers-${workspace}`}
              value={provider}
              onChange={(e) => setProvider(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.location}
            <input
              required
              list={`org-locations-${workspace}`}
              value={transferLocation}
              onChange={(e) => setTransferLocation(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.start}
            <input
              required
              type="datetime-local"
              value={transferStart}
              onChange={(e) => setTransferStart(e.target.value)}
            />
          </label>
          <label>
            {t.resources}
            <input
              value={transferResources}
              onChange={(e) => setTransferResources(e.target.value)}
              dir="ltr"
            />
          </label>
          <button disabled={busy}>{t.submitTransfer}</button>
        </form>
      </section>
      <section>
        <h3>{t.waitlist}</h3>
        <form onSubmit={add} onChange={() => resetKey("create")}>
          <label>
            {t.customer}
            <input
              required
              list={`org-customers-${workspace}`}
              value={customer}
              onChange={(e) => setCustomer(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.service}
            <input
              required
              list={`org-services-${workspace}`}
              value={service}
              onChange={(e) => setService(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.location}
            <input
              required
              list={`org-locations-${workspace}`}
              value={waitLocation}
              onChange={(e) => setWaitLocation(e.target.value)}
              dir="ltr"
            />
          </label>
          <label>
            {t.preferredStart}
            <input
              required
              type="datetime-local"
              value={preferredStart}
              onChange={(e) => setPreferredStart(e.target.value)}
            />
          </label>
          <label>
            {t.preferredEnd}
            <input
              required
              type="datetime-local"
              value={preferredEnd}
              onChange={(e) => setPreferredEnd(e.target.value)}
            />
          </label>
          <label>
            {t.priority}
            <select
              value={priority}
              onChange={(e) =>
                setPriority(e.target.value as "normal" | "urgent")
              }
            >
              <option value="normal">{t.normal}</option>
              <option value="urgent">{t.urgent}</option>
            </select>
          </label>
          <button disabled={busy}>{t.add}</button>
        </form>
        <label>
          {t.status}
          <select
            value={status}
            onChange={(e) => {
              requestGeneration.current += 1;
              setStatus(e.target.value);
              setCursor(null);
            }}
          >
            <option value="">{t.all}</option>
            {(["waiting", "promoted", "cancelled", "expired"] as const).map(
              (s) => (
                <option value={s} key={s}>
                  {t[s]}
                </option>
              ),
            )}
          </select>
        </label>
        <label>
          {t.priority}
          <select
            value={priorityFilter}
            onChange={(e) => {
              requestGeneration.current += 1;
              setPriorityFilter(e.target.value);
              setCursor(null);
            }}
          >
            <option value="">{t.all}</option>
            <option value="normal">{t.normal}</option>
            <option value="urgent">{t.urgent}</option>
          </select>
        </label>
        <button type="button" onClick={() => void reload()}>
          {t.refresh}
        </button>
        {page.results.length === 0 ? (
          <p>{t.empty}</p>
        ) : (
          <ul>
            {page.results.map((entry) => (
              <li key={entry.id}>
                <bdi>{entry.customer_id}</bdi> · {t[entry.priority]} ·{" "}
                {t[entry.status]}{" "}
                <bdi>
                  {entry.preferred_start} — {entry.preferred_end}
                </bdi>
                {entry.status === "waiting" && (
                  <>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        resetKey("action");
                        setNotice("");
                        setPromoteProvider("");
                        setPromoteStart("");
                        setPromoteResources("");
                        setDialog({ action: "promote", entry });
                      }}
                    >
                      {t.promote}
                    </button>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => {
                        resetKey("action");
                        setNotice("");
                        setPromoteProvider("");
                        setPromoteStart("");
                        setPromoteResources("");
                        setDialog({ action: "cancel", entry });
                      }}
                    >
                      {t.cancel}
                    </button>
                  </>
                )}
              </li>
            ))}
          </ul>
        )}
        <button
          type="button"
          disabled={!page.previous}
          onClick={() => {
            requestGeneration.current += 1;
            setCursor(cursorFromLink(page.previous));
          }}
        >
          {t.previous}
        </button>
        <button
          type="button"
          disabled={!page.next}
          onClick={() => {
            requestGeneration.current += 1;
            setCursor(cursorFromLink(page.next));
          }}
        >
          {t.next}
        </button>
      </section>
      <dialog
        ref={dialogRef}
        onClose={() => setDialog(null)}
        onCancel={(event) => {
          if (busy) event.preventDefault();
        }}
      >
        <form onSubmit={confirmAction} onChange={() => resetKey("action")}>
          <h3>{dialog?.action === "promote" ? t.promote : t.cancel}</h3>
          {dialog && (
            <p>
              <bdi>{dialog.entry.customer_id}</bdi> ·{" "}
              <bdi>
                {dialog.entry.preferred_start} — {dialog.entry.preferred_end}
              </bdi>
            </p>
          )}
          {notice && <p role="alert">{notice}</p>}
          {notice === t.stale && (
            <button
              type="button"
              onClick={() => {
                dialogRef.current?.close();
                setDialog(null);
                setNotice("");
                void reload();
              }}
            >
              {t.refresh}
            </button>
          )}
          {dialog?.action === "promote" && (
            <>
              <label>
                {t.provider}
                <input
                  required
                  list={`org-providers-${workspace}`}
                  value={promoteProvider}
                  onChange={(e) => setPromoteProvider(e.target.value)}
                  dir="ltr"
                />
              </label>
              <label>
                {t.start}
                <input
                  required
                  type="datetime-local"
                  value={promoteStart}
                  onChange={(e) => setPromoteStart(e.target.value)}
                />
              </label>
              <label>
                {t.resources}
                <input
                  value={promoteResources}
                  onChange={(e) => setPromoteResources(e.target.value)}
                  dir="ltr"
                />
              </label>
            </>
          )}
          <button disabled={busy}>{t.confirm}</button>
          <button
            type="button"
            disabled={busy}
            onClick={() => dialogRef.current?.close()}
          >
            {t.close}
          </button>
        </form>
      </dialog>
    </section>
  );
}
