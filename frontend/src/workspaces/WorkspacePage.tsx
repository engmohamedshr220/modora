import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { flushSync } from "react-dom";
import {
  billingMessages,
  legalCasesMessages,
  menuMessages,
  ordersMessages,
  organizationMessages,
  paymentsMessages,
  settingsMessages,
  staffMessages,
  workspaceMessages,
  type Locale,
} from "../i18n/messages";
import {
  currentSession,
  SessionError,
  type CurrentSession,
} from "../session/api";
import {
  createWorkspace,
  currentWorkspace,
  ownedWorkspace,
  WorkspaceError,
  type CreateCommand,
  type SettingsSnapshot,
  type Workspace,
} from "./api";

import { WorkspaceSettings } from "./WorkspaceSettings";
import { WorkspaceProfile } from "./WorkspaceProfile";
import { WorkspaceLocations } from "./WorkspaceLocations";
import { WorkspaceResources } from "./WorkspaceResources";
import { WorkspaceServices } from "./WorkspaceServices";
import { WorkspaceAppointmentPolicy } from "./WorkspaceAppointmentPolicy";
import { WorkspaceAppointmentAvailability } from "./WorkspaceAppointmentAvailability";
import { WorkspaceAppointmentRequests } from "./WorkspaceAppointmentRequests";
import { WorkspaceAppointmentCalendar } from "./WorkspaceAppointmentCalendar";
import { WorkspaceOccurrences } from "./WorkspaceOccurrences";
import { WorkspaceCapacityHolds } from "./WorkspaceCapacityHolds";
import { WorkspaceSchedule } from "./WorkspaceSchedule";
import { WorkspaceScheduleCoordination } from "./WorkspaceScheduleCoordination";
import { WorkspaceFreeBusySharing } from "./WorkspaceFreeBusySharing";
import { WorkspaceOrgCoordination } from "./WorkspaceOrgCoordination";
import { WorkspaceProviders } from "./WorkspaceProviders";
import { WorkspaceCustomers } from "./WorkspaceCustomers";
import { WorkspaceBilling, type StartCheckoutDetail } from "./WorkspaceBilling";
import { WorkspaceMenu } from "./WorkspaceMenu";
import { WorkspaceOrders } from "./WorkspaceOrders";
import { WorkspaceCases } from "./WorkspaceCases";
import { WorkspaceCaseTasks } from "./WorkspaceCaseTasks";
import { WorkspacePayments } from "./WorkspacePayments";
import { WorkspaceDeals } from "./WorkspaceDeals";
import { WorkspaceFollowUps } from "./WorkspaceFollowUps";
import { WorkspaceLeads } from "./WorkspaceLeads";
import { WorkspaceOnboarding } from "./WorkspaceOnboarding";
import { WorkspaceCredentials } from "./WorkspaceCredentials";
import { WorkspaceWebhooks } from "./WorkspaceWebhooks";
import { WorkspaceWebhookDeliveries } from "./WorkspaceWebhookDeliveries";
import { WorkspaceDailySummary } from "./WorkspaceDailySummary";
import { WorkspacePlanAccess } from "./WorkspacePlanAccess";
import { WorkspaceSupportAccess } from "./WorkspaceSupportAccess";
import { WorkspaceOrganization } from "./WorkspaceOrganization";
import { WorkspaceTeam } from "./WorkspaceTeam";
import { WorkspaceShell } from "./WorkspaceShell";
import {
  readInitialAppKey,
  syncAppKeyToUrl,
  type WorkspaceAppKey,
} from "./workspaceApps";
import {
  listAccessibleWorkspaces,
  type AccessibleWorkspaceItem,
} from "./staffApi";
import {
  fetchWorkspacePlanAccess,
  type WorkspacePlanAccessSnapshot,
} from "./planAccessApi";
import { useWorkspaceSettings } from "./useWorkspaceSettings";

export function WorkspacePage({ locale }: { locale: Locale }) {
  const copy = workspaceMessages[locale];
  const staffCopy = staffMessages[locale];
  const orgCopy = organizationMessages[locale];
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [snapshot, setSnapshot] = useState<SettingsSnapshot | null>(null);
  const [staffContext, setStaffContext] =
    useState<AccessibleWorkspaceItem | null>(null);
  const [accessibleWorkspaces, setAccessibleWorkspaces] = useState<
    AccessibleWorkspaceItem[]
  >([]);
  const [checkoutDraft, setCheckoutDraft] =
    useState<StartCheckoutDetail | null>(null);
  const [planAccessState, setPlanAccessState] = useState<{
    workspaceId: string;
    data: WorkspacePlanAccessSnapshot | null;
  } | null>(null);
  const activeWorkspaceId = workspace?.id ?? staffContext?.workspace.id ?? null;
  const planAccess =
    activeWorkspaceId && planAccessState?.workspaceId === activeWorkspaceId
      ? planAccessState.data
      : null;
  const [scopeDenied, setScopeDenied] = useState(false);
  const [activeApp, setActiveApp] = useState<WorkspaceAppKey>(() =>
    readInitialAppKey(),
  );
  const selectApp = useCallback((next: WorkspaceAppKey) => {
    setActiveApp(next);
    syncAppKeyToUrl(next);
  }, []);
  const showModule = useCallback(
    (key: WorkspaceAppKey) => activeApp === "all" || activeApp === key,
    [activeApp],
  );
  const [session, setSession] = useState<CurrentSession | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState(false);
  const [name, setName] = useState("");
  const [invalid, setInvalid] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState<CreateCommand | null>(null);
  const [deadline, setDeadline] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const localeRef = useRef(locale);
  const authority = useRef<string | null>(null);
  const pending = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const dispatching = useRef(false);
  const focusSaved = useRef(false);
  const commandRef = useRef<CreateCommand | null>(null);

  const commitSnapshot = useCallback((next: SettingsSnapshot) => {
    setSnapshot(next);
    setWorkspace(next.workspace);
  }, []);
  const editor = useWorkspaceSettings(commitSnapshot);
  const {
    conceal: concealEditor,
    reset: resetEditor,
    accept: acceptEditor,
  } = editor;

  useEffect(() => {
    localeRef.current = locale;
  }, [locale]);

  useEffect(() => {
    if (!activeWorkspaceId) {
      return;
    }
    let cancelled = false;
    const workspaceId = activeWorkspaceId;
    fetchWorkspacePlanAccess(workspaceId)
      .then(({ data }) => {
        if (!cancelled) setPlanAccessState({ workspaceId, data });
      })
      .catch(() => {
        if (!cancelled) setPlanAccessState({ workspaceId, data: null });
      });
    return () => {
      cancelled = true;
    };
  }, [activeWorkspaceId]);

  const conceal = useCallback(() => {
    generation.current += 1;
    concealEditor();
    pending.current?.abort();
    dispatching.current = false;
    setBusy(false);
    setReady(false);
    setSession(null);
    setWorkspace(null);
    setSnapshot(null);
    setStaffContext(null);
    setAccessibleWorkspaces([]);
    setCheckoutDraft(null);
    setScopeDenied(false);
    setFailed(false);
  }, [concealEditor]);

  const revalidate = useCallback(() => {
    conceal();
    if (document.visibilityState === "hidden") return;
    const controller = new AbortController();
    pending.current = controller;
    async function load() {
      try {
        const current = await currentSession(
          localeRef.current,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        if (!current) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          window.location.replace("/sign-in");
          return;
        }
        if (authority.current && authority.current !== current.account.email) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          setName("");
          setInvalid(false);
          setDeadline(0);
        }
        authority.current = current.account.email;
        const owned = await ownedWorkspace(
          localeRef.current,
          controller.signal,
        );
        if (controller.signal.aborted) return;
        let accessibleList: AccessibleWorkspaceItem[] = [];
        try {
          const accessiblePage = await listAccessibleWorkspaces(
            localeRef.current,
            { signal: controller.signal },
          );
          accessibleList = accessiblePage.results;
        } catch {
          if (controller.signal.aborted) return;
          accessibleList = [];
        }
        if (controller.signal.aborted) return;
        const requestedId = new URLSearchParams(window.location.search).get(
          "workspace",
        );
        const requestedStaff = requestedId
          ? accessibleList.find(
              (item) =>
                item.workspace.id === requestedId &&
                item.membership.role !== "owner",
            )
          : undefined;
        const fallbackStaff =
          !owned && !requestedId
            ? accessibleList.find((item) => item.membership.role !== "owner")
            : undefined;
        const selectedStaff = requestedStaff ?? fallbackStaff ?? null;
        if (requestedId && requestedId !== owned?.id && !selectedStaff) {
          resetEditor();
          setSession(current);
          setAccessibleWorkspaces(accessibleList);
          setScopeDenied(true);
          setReady(true);
          return;
        }
        if (selectedStaff) {
          resetEditor();
          setSession(current);
          setAccessibleWorkspaces(accessibleList);
          setStaffContext(selectedStaff);
          setWorkspace(null);
          setSnapshot(null);
          commandRef.current = null;
          setAttempt(null);
          setFailed(false);
          setReady(true);
          return;
        }
        let verified: SettingsSnapshot | null = null;
        if (owned) {
          try {
            verified = await currentWorkspace(
              localeRef.current,
              owned.id,
              controller.signal,
            );
          } catch (error) {
            if (controller.signal.aborted) return;
            if (
              error instanceof WorkspaceError &&
              (error.code === "not_found" || error.code === "permission_denied")
            ) {
              resetEditor();
              setSession(current);
              setScopeDenied(true);
              setReady(true);
              return;
            }
            throw error;
          }
        }
        if (controller.signal.aborted) return;
        setSession(current);
        setAccessibleWorkspaces(accessibleList);
        setStaffContext(null);
        setWorkspace(verified?.workspace ?? null);
        setSnapshot(verified);
        if (verified) acceptEditor(verified);
        else resetEditor();
        if (owned) {
          commandRef.current = null;
          setAttempt(null);
          setFailed(false);
        } else if (commandRef.current) {
          setFailed(true);
        }
        setReady(true);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof WorkspaceError && error.code === "not_found") {
          resetEditor();
          setScopeDenied(true);
          setReady(true);
          return;
        }
        if (
          (error instanceof WorkspaceError || error instanceof SessionError) &&
          error.code === "authentication_required"
        ) {
          resetEditor();
          commandRef.current = null;
          setAttempt(null);
          window.location.replace("/sign-in");
        } else setFailed(true);
      }
    }
    void load();
  }, [conceal, resetEditor, acceptEditor]);

  useEffect(() => {
    let active = true;
    queueMicrotask(() => {
      if (active) revalidate();
    });
    const hide = () => flushSync(conceal);
    const show = (event: PageTransitionEvent) => {
      if (event.persisted) revalidate();
    };
    const visibility = () => {
      if (document.visibilityState === "hidden") conceal();
      else revalidate();
    };
    window.addEventListener("workspace-authority-lost", revalidate);
    window.addEventListener("pagehide", hide);
    window.addEventListener("pageshow", show);
    window.addEventListener("focus", revalidate);
    document.addEventListener("visibilitychange", visibility);
    return () => {
      active = false;
      generation.current += 1;
      pending.current?.abort();
      window.removeEventListener("workspace-authority-lost", revalidate);
      window.removeEventListener("pagehide", hide);
      window.removeEventListener("pageshow", show);
      window.removeEventListener("focus", revalidate);
      document.removeEventListener("visibilitychange", visibility);
    };
  }, [conceal, revalidate]);

  useEffect(() => {
    if (!session) return;
    const expires = Math.min(
      Date.parse(session.idle_expires_at),
      Date.parse(session.absolute_expires_at),
    );
    const timer = window.setTimeout(
      revalidate,
      Math.max(0, expires - Date.parse(session.server_time)),
    );
    return () => window.clearTimeout(timer);
  }, [session, revalidate]);

  useEffect(() => {
    if (workspace && focusSaved.current) {
      heading.current?.focus();
      focusSaved.current = false;
    }
  }, [workspace]);

  useEffect(() => {
    if (!deadline) return;
    const timer = window.setTimeout(
      () => setDeadline(0),
      Math.max(0, deadline - Date.now()),
    );
    return () => window.clearTimeout(timer);
  }, [deadline]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (dispatching.current || deadline) return;
    const normalized = name.normalize("NFC").trim();
    if (
      !attempt &&
      (!normalized ||
        [...normalized].length > 120 ||
        /[\p{Cc}\p{Cs}\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/u.test(
          normalized,
        ))
    ) {
      setInvalid(true);
      input.current?.focus();
      return;
    }
    const command = attempt ?? {
      name: normalized,
      default_locale: locale,
      key: crypto.randomUUID(),
    };
    const started = ++generation.current;
    commandRef.current = command;
    setAttempt(command);
    dispatching.current = true;
    setBusy(true);
    setFailed(false);
    try {
      await createWorkspace(locale, command);
      if (started !== generation.current) return;
      focusSaved.current = true;
      revalidate();
      commandRef.current = null;
      setAttempt(null);
      setDeadline(0);
    } catch (error) {
      if (started !== generation.current) return;
      if (
        error instanceof WorkspaceError &&
        error.code === "authentication_required"
      ) {
        commandRef.current = null;
        setAttempt(null);
        conceal();
        window.location.replace("/sign-in");
      } else if (
        error instanceof WorkspaceError &&
        (error.code === "workspace_already_owned" ||
          error.code === "idempotency_key_reused")
      ) {
        commandRef.current = null;
        setAttempt(null);
        revalidate();
      } else if (
        error instanceof WorkspaceError &&
        error.code === "validation_error"
      ) {
        commandRef.current = null;
        setAttempt(null);
        setInvalid(true);
        window.setTimeout(() => input.current?.focus(), 0);
      } else {
        setFailed(true);
        if (error instanceof WorkspaceError && error.retryAfter > 0)
          setDeadline(Date.now() + error.retryAfter * 1000);
      }
    } finally {
      if (started === generation.current) {
        dispatching.current = false;
        setBusy(false);
      }
    }
  }

  const hasWorkspaceShell = Boolean(
    ready && ((staffContext && session) || (workspace && snapshot)),
  );

  return (
    <section
      className={
        hasWorkspaceShell ? "registration workspace-container" : "registration"
      }
    >
      <div className="workspace-page-top">
        <h1>{copy.heading}</h1>
        <p>
          <a href="/account">{copy.back}</a>
        </p>
      </div>
      {!ready && !failed && <p role="status">{copy.loading}</p>}
      {ready && scopeDenied && (
        <p role="alert">
          {new URLSearchParams(window.location.search).get("workspace")
            ? staffCopy.authorityLost
            : settingsMessages[locale].unavailable}
        </p>
      )}
      {ready && staffContext && session && (
        <WorkspaceShell
          locale={locale}
          workspaceName={staffContext.workspace.name}
          roleLabel={staffCopy.roles[staffContext.membership.role]}
          activeApp={activeApp}
          onSelectApp={selectApp}
        >
          <div className="location-card">
            <div className="location-card-header">
              <h2>
                <bdi>{staffContext.workspace.name}</bdi>
              </h2>
              <span className="location-badge">
                {staffCopy.roles[staffContext.membership.role]}
              </span>
              {(staffContext.membership.branch_id ||
                staffContext.membership.department_id) && (
                <span className="location-badge">
                  {staffContext.membership.department_id
                    ? orgCopy.scopeDepartment
                    : orgCopy.scopeBranch}
                </span>
              )}
            </div>
            <p className="profile-hint">{staffCopy.staffNotice}</p>
            <p>
              {copy.identifier} <bdi>{staffContext.workspace.id}</bdi>
            </p>
            {accessibleWorkspaces.length > 1 && (
              <div className="registration-actions">
                {accessibleWorkspaces.map((item) => (
                  <a
                    key={item.workspace.id}
                    href={`/account/workspace?workspace=${encodeURIComponent(item.workspace.id)}`}
                  >
                    <bdi>{item.workspace.name}</bdi> (
                    {staffCopy.roles[item.membership.role]})
                  </a>
                ))}
              </div>
            )}
          </div>
          {showModule("appointments") && (
            <>
              <WorkspaceAppointmentAvailability
                key={
                  "staff-availability:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
              <WorkspaceAppointmentRequests
                key={
                  "staff-requests:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
              <WorkspaceAppointmentCalendar
                key={
                  "staff-calendar:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
              <WorkspaceCustomers
                key={
                  "staff-customers:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
            </>
          )}
          {showModule("capacity") && (
            <>
              <WorkspaceOccurrences
                key={
                  "staff-occurrences:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                canWrite={false}
              />
              <WorkspaceCapacityHolds
                key={
                  "staff-capacity-holds:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
            </>
          )}
          {showModule("teams") && (
            <>
              <WorkspaceScheduleCoordination
                key={
                  "staff-coordination:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
              <WorkspaceOrgCoordination
                key={
                  "staff-org-coordination:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
              />
              <WorkspaceFreeBusySharing
                key={
                  "staff-free-busy:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                canManage={false}
              />
            </>
          )}
          {showModule("crm") && (
            <>
              <WorkspaceLeads
                key={
                  "staff-leads:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                canWrite={staffContext.membership.role !== "provider"}
                branchId={staffContext.membership.branch_id}
                departmentId={staffContext.membership.department_id}
                workspaceWide={
                  staffContext.membership.branch_id === null &&
                  staffContext.membership.department_id === null
                }
              />
              <WorkspaceDeals
                key={
                  "staff-deals:" +
                  staffContext.workspace.id +
                  ":" +
                  staffContext.membership.role +
                  ":" +
                  staffContext.membership.branch_id +
                  ":" +
                  staffContext.membership.department_id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                timeZone={staffContext.workspace.time_zone}
                canWrite={staffContext.membership.role !== "provider"}
                actorMembershipId={staffContext.membership.id}
              />
              <WorkspaceFollowUps
                key={
                  "staff-follow-ups:" +
                  staffContext.workspace.id +
                  ":" +
                  staffContext.membership.role +
                  ":" +
                  staffContext.membership.branch_id +
                  ":" +
                  staffContext.membership.department_id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                timeZone={staffContext.workspace.time_zone}
                canManage={staffContext.membership.role !== "provider"}
                actorMembershipId={staffContext.membership.id}
              />
            </>
          )}
          {showModule("resources") && (
            <WorkspaceResources
              key={
                "staff-resources:" +
                staffContext.workspace.id +
                ":" +
                session.account.email
              }
              locale={locale}
              workspace={staffContext.workspace.id}
              canWrite={false}
            />
          )}
          {showModule("payments") &&
            planAccess?.modules.some(
              (module) =>
                String(module.module_code) === "billing" && module.is_enabled,
            ) && (
              <WorkspaceBilling
                key={
                  "staff-billing:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                defaultCurrency={staffContext.workspace.currency}
                canWrite={staffContext.membership.role !== "provider"}
                onStartCheckout={setCheckoutDraft}
              />
            )}
          {showModule("payments") &&
            planAccess?.modules.some(
              (module) =>
                String(module.module_code) === "payments" && module.is_enabled,
            ) && (
              <WorkspacePayments
                key={
                  "staff-payments:" +
                  staffContext.workspace.id +
                  ":" +
                  session.account.email
                }
                locale={locale}
                workspace={staffContext.workspace.id}
                defaultCurrency={staffContext.workspace.currency}
                canWrite={staffContext.membership.role !== "provider"}
                canConfigureGateways={false}
                canRefund={false}
                checkoutDraft={checkoutDraft}
              />
            )}
          {showModule("orders") &&
            planAccess?.modules.some(
              (module) =>
                String(module.module_code) === "orders" && module.is_enabled,
            ) && (
              <>
                <WorkspaceMenu
                  key={
                    "staff-menu:" +
                    staffContext.workspace.id +
                    ":" +
                    session.account.email
                  }
                  locale={locale}
                  workspace={staffContext.workspace.id}
                  defaultCurrency={staffContext.workspace.currency}
                  canWrite={false}
                />
                <WorkspaceOrders
                  key={
                    "staff-orders:" +
                    staffContext.workspace.id +
                    ":" +
                    session.account.email
                  }
                  locale={locale}
                  workspace={staffContext.workspace.id}
                  defaultCurrency={staffContext.workspace.currency}
                  canWrite
                />
              </>
            )}
          {showModule("legal") &&
            planAccess?.modules.some(
              (module) =>
                String(module.module_code) === "legal" && module.is_enabled,
            ) && (
              <>
                <WorkspaceCases
                  key={
                    "staff-cases:" +
                    staffContext.workspace.id +
                    ":" +
                    session.account.email
                  }
                  locale={locale}
                  workspace={staffContext.workspace.id}
                  canWrite
                  isOwner={false}
                />
                <WorkspaceCaseTasks
                  key={
                    "staff-legal-tasks:" +
                    staffContext.workspace.id +
                    ":" +
                    session.account.email
                  }
                  locale={locale}
                  workspace={staffContext.workspace.id}
                  canWrite
                />
              </>
            )}
        </WorkspaceShell>
      )}
      {ready && workspace && snapshot && (
        <WorkspaceShell
          locale={locale}
          workspaceName={workspace.name}
          roleLabel={staffCopy.roles.owner}
          activeApp={activeApp}
          onSelectApp={selectApp}
        >
          {(activeApp === "all" || activeApp === "overview") && (
            <div className="workspace-summary-card">
              <h2 tabIndex={-1} ref={heading}>
                {copy.saved}
              </h2>
              <p>
                <bdi>{workspace.name}</bdi>
              </p>
              <p>
                {copy.identifier} <bdi>{workspace.id}</bdi>
              </p>
            </div>
          )}
          {showModule("settings") && (
            <WorkspaceSettings locale={locale} editor={editor} />
          )}
          {session && (
            <>
              {showModule("appointments") && (
                <>
                  <WorkspaceProfile
                    key={
                      "profile:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceServices
                    key={
                      "services:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                    defaultCurrency={workspace.currency}
                  />
                  <WorkspaceProviders
                    key={
                      "providers:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceSchedule
                    key={
                      "schedule:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceAppointmentPolicy
                    key={
                      "booking-policy:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceAppointmentAvailability
                    key={
                      "availability:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceAppointmentRequests
                    key={
                      "appointment-requests:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceAppointmentCalendar
                    key={
                      "appointment-calendar:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceCustomers
                    key={
                      "customers:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                </>
              )}
              {showModule("teams") && (
                <>
                  <WorkspaceLocations
                    key={
                      "locations:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                    defaultTimeZone={workspace.time_zone}
                  />
                  <WorkspaceOrganization
                    key={
                      "organization:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceTeam
                    key={"team:" + workspace.id + ":" + session.account.email}
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceScheduleCoordination
                    key={
                      "coordination:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceOrgCoordination
                    key={
                      "org-coordination:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceFreeBusySharing
                    key={
                      "free-busy:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                    canManage
                  />
                </>
              )}
              {showModule("resources") && (
                <WorkspaceResources
                  key={
                    "resources:" + workspace.id + ":" + session.account.email
                  }
                  locale={locale}
                  workspace={workspace.id}
                  canWrite
                />
              )}
              {showModule("capacity") && (
                <>
                  <WorkspaceOccurrences
                    key={
                      "occurrences:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                    canWrite
                  />
                  <WorkspaceCapacityHolds
                    key={
                      "capacity-holds:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                </>
              )}
              {showModule("payments") &&
                (() => {
                  const billingModule = planAccess?.modules.find(
                    (module) => String(module.module_code) === "billing",
                  );
                  if (billingModule?.is_enabled) {
                    return (
                      <WorkspaceBilling
                        key={
                          "billing:" +
                          workspace.id +
                          ":" +
                          session.account.email
                        }
                        locale={locale}
                        workspace={workspace.id}
                        defaultCurrency={workspace.currency}
                        canWrite
                        onStartCheckout={setCheckoutDraft}
                      />
                    );
                  }
                  if (billingModule && !billingModule.is_enabled) {
                    return (
                      <section
                        className="workspace-billing"
                        aria-labelledby="workspace-billing-heading"
                      >
                        <h2 id="workspace-billing-heading">
                          {billingMessages[locale].heading}
                        </h2>
                        <div className="billing-panel" role="status">
                          <p>{billingMessages[locale].entitlementDisabled}</p>
                        </div>
                      </section>
                    );
                  }
                  return null;
                })()}
              {showModule("payments") &&
                (() => {
                  const paymentsModule = planAccess?.modules.find(
                    (module) => String(module.module_code) === "payments",
                  );
                  if (paymentsModule?.is_enabled) {
                    return (
                      <WorkspacePayments
                        key={
                          "payments:" +
                          workspace.id +
                          ":" +
                          session.account.email
                        }
                        locale={locale}
                        workspace={workspace.id}
                        defaultCurrency={workspace.currency}
                        canWrite
                        canConfigureGateways
                        canRefund
                        checkoutDraft={checkoutDraft}
                      />
                    );
                  }
                  if (paymentsModule && !paymentsModule.is_enabled) {
                    return (
                      <section
                        className="workspace-payments"
                        aria-labelledby="workspace-payments-heading"
                      >
                        <h2 id="workspace-payments-heading">
                          {paymentsMessages[locale].heading}
                        </h2>
                        <div className="payments-panel" role="status">
                          <p>{paymentsMessages[locale].entitlementDisabled}</p>
                        </div>
                      </section>
                    );
                  }
                  return null;
                })()}
              {showModule("orders") &&
                (() => {
                  const ordersModule = planAccess?.modules.find(
                    (module) => String(module.module_code) === "orders",
                  );
                  if (ordersModule?.is_enabled) {
                    return (
                      <>
                        <WorkspaceMenu
                          key={
                            "menu:" + workspace.id + ":" + session.account.email
                          }
                          locale={locale}
                          workspace={workspace.id}
                          defaultCurrency={workspace.currency}
                          canWrite
                        />
                        <WorkspaceOrders
                          key={
                            "orders:" +
                            workspace.id +
                            ":" +
                            session.account.email
                          }
                          locale={locale}
                          workspace={workspace.id}
                          defaultCurrency={workspace.currency}
                          canWrite
                        />
                      </>
                    );
                  }
                  if (ordersModule && !ordersModule.is_enabled) {
                    return (
                      <>
                        <section
                          className="workspace-menu"
                          aria-labelledby="workspace-menu-heading"
                        >
                          <h2 id="workspace-menu-heading">
                            {menuMessages[locale].heading}
                          </h2>
                          <div className="menu-panel" role="status">
                            <p>{menuMessages[locale].entitlementDisabled}</p>
                          </div>
                        </section>
                        <section
                          className="workspace-orders"
                          aria-labelledby="workspace-orders-heading"
                        >
                          <h2 id="workspace-orders-heading">
                            {ordersMessages[locale].heading}
                          </h2>
                          <div className="orders-panel" role="status">
                            <p>{ordersMessages[locale].entitlementDisabled}</p>
                          </div>
                        </section>
                      </>
                    );
                  }
                  return null;
                })()}
              {showModule("legal") &&
                (() => {
                  const legalModule = planAccess?.modules.find(
                    (module) => String(module.module_code) === "legal",
                  );
                  if (legalModule?.is_enabled) {
                    return (
                      <>
                        <WorkspaceCases
                          key={
                            "cases:" +
                            workspace.id +
                            ":" +
                            session.account.email
                          }
                          locale={locale}
                          workspace={workspace.id}
                          canWrite
                          isOwner
                        />
                        <WorkspaceCaseTasks
                          key={
                            "legal-tasks:" +
                            workspace.id +
                            ":" +
                            session.account.email
                          }
                          locale={locale}
                          workspace={workspace.id}
                          canWrite
                        />
                      </>
                    );
                  }
                  if (legalModule && !legalModule.is_enabled) {
                    return (
                      <section
                        className="workspace-cases"
                        aria-labelledby="workspace-cases-heading"
                      >
                        <h2 id="workspace-cases-heading">
                          {legalCasesMessages[locale].heading}
                        </h2>
                        <div className="legal-panel" role="status">
                          <p>
                            {legalCasesMessages[locale].entitlementDisabled}
                          </p>
                        </div>
                      </section>
                    );
                  }
                  return null;
                })()}
              {showModule("crm") && (
                <>
                  <WorkspaceLeads
                    key={"leads:" + workspace.id + ":" + session.account.email}
                    locale={locale}
                    workspace={workspace.id}
                    canWrite
                    workspaceWide
                  />
                  {planAccess?.modules.some(
                    (module) =>
                      module.module_code === "crm" && module.is_enabled,
                  ) && (
                    <>
                      <WorkspaceDeals
                        key={
                          "deals:" + workspace.id + ":" + session.account.email
                        }
                        locale={locale}
                        workspace={workspace.id}
                        timeZone={workspace.time_zone}
                        canWrite
                        canConfigure
                      />
                      <WorkspaceFollowUps
                        key={
                          "follow-ups:" +
                          workspace.id +
                          ":" +
                          session.account.email
                        }
                        locale={locale}
                        workspace={workspace.id}
                        timeZone={workspace.time_zone}
                        canManage
                      />
                    </>
                  )}
                </>
              )}
              {showModule("overview") && (
                <>
                  <WorkspaceDailySummary
                    key={
                      "daily-summary:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceOnboarding
                    key={
                      "onboarding:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                </>
              )}
              {showModule("settings") && (
                <>
                  <WorkspaceCredentials
                    key={"cred:" + workspace.id + ":" + session.account.email}
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceWebhooks
                    key={
                      "webhooks:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  <WorkspaceWebhookDeliveries
                    key={
                      "deliveries:" + workspace.id + ":" + session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                  {planAccess && (
                    <WorkspacePlanAccess
                      key={
                        "plan-access:" +
                        workspace.id +
                        ":" +
                        session.account.email
                      }
                      locale={locale}
                      snapshot={planAccess}
                    />
                  )}
                  <WorkspaceSupportAccess
                    key={
                      "support-access:" +
                      workspace.id +
                      ":" +
                      session.account.email
                    }
                    locale={locale}
                    workspace={workspace.id}
                  />
                </>
              )}
            </>
          )}
        </WorkspaceShell>
      )}
      {ready && !workspace && !staffContext && !scopeDenied && (
        <form onSubmit={(event) => void submit(event)} noValidate>
          <label>
            {copy.name}
            <input
              ref={input}
              value={name}
              disabled={busy}
              readOnly={!!attempt}
              aria-invalid={invalid}
              aria-describedby={invalid ? "workspace-error" : undefined}
              onChange={(event) => {
                setName(event.target.value);
                setInvalid(false);
              }}
            />
          </label>
          {invalid && (
            <p id="workspace-error" role="alert">
              {copy.invalid}
            </p>
          )}
          {failed && (
            <p role="alert">{deadline ? copy.waiting : copy.unavailable}</p>
          )}
          <button type="submit" disabled={busy || !!deadline}>
            {attempt ? copy.retry : copy.create}
          </button>
        </form>
      )}
      {failed && !ready && (
        <>
          <p role="alert">{copy.unavailable}</p>
          <button type="button" onClick={revalidate}>
            {copy.retry}
          </button>
        </>
      )}
    </section>
  );
}
