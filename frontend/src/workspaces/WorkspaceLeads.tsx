import { LeadDeal } from "./WorkspaceDeals";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type SetStateAction,
  type FormEvent,
} from "react";
import {
  listBranches,
  listDepartments,
  OrganizationApiError,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import {
  createLead,
  getLead,
  LeadError,
  listLeadAssignees,
  listLeads,
  updateLead,
  type LeadAssignee,
  type LeadInput,
  type LeadPage,
  type LeadPatch,
  type LeadRecord,
  type LeadSource,
} from "./leadApi";
import { leadMessages, type Locale } from "../i18n/messages";

type LeadForm = {
  full_name: string;
  email: string;
  phone: string;
  source: LeadSource;
  notes: string;
  assignee_membership_id: string;
};

function abortCurrentController(
  controllerRef: MutableRefObject<AbortController | null>,
) {
  controllerRef.current?.abort();
  controllerRef.current = null;
}

const EMPTY_FORM: LeadForm = {
  full_name: "",
  email: "",
  phone: "",
  source: "manual",
  notes: "",
  assignee_membership_id: "",
};

const SOURCES: LeadSource[] = [
  "manual",
  "referral",
  "website",
  "social",
  "phone",
  "other",
];

function emptyOptional(value: string): string | null {
  const trimmed = value.trim();
  return trimmed ? trimmed : null;
}

function asForm(lead: LeadRecord): LeadForm {
  return {
    full_name: lead.full_name,
    email: lead.email ?? "",
    phone: lead.phone ?? "",
    source: lead.source,
    notes: lead.notes ?? "",
    assignee_membership_id: lead.assignee_membership_id ?? "",
  };
}

function errorText(code: string, copy: (typeof leadMessages)[Locale]): string {
  switch (code) {
    case "entitlement_required":
      return copy.disabled;
    case "permission_denied":
      return copy.denied;
    case "rate_limited":
      return copy.limited;
    case "service_unavailable":
    case "transport_error":
      return copy.unavailable;
    case "precondition_failed":
      return copy.stale;
    case "idempotency_in_progress":
      return copy.inProgress;
    case "idempotency_key_reused":
      return copy.keyReused;
    default:
      return copy.invalid;
  }
}

export function WorkspaceLeads({
  locale,
  workspace,
  canWrite,
  branchId = null,
  departmentId = null,
  workspaceWide = false,
}: {
  locale: Locale;
  workspace: string;
  canWrite: boolean;
  branchId?: string | null;
  departmentId?: string | null;
  workspaceWide?: boolean;
}) {
  const copy = leadMessages[locale];
  const localeRef = useRef(locale);
  useEffect(() => {
    localeRef.current = locale;
  }, [locale]);
  const [page, setPage] = useState<LeadPage | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [cursorHistory, setCursorHistory] = useState<(string | null)[]>([]);
  const [sourceFilter, setSourceFilter] = useState<LeadSource | "all">("all");
  const [assigneeFilter, setAssigneeFilter] = useState("all");
  const [loading, setLoading] = useState(true);
  const [accessChecked, setAccessChecked] = useState(false);
  const [entitlementRequired, setEntitlementRequired] = useState(false);
  const entitlementEpochRef = useRef(0);
  const hasSuccessfulReadRef = useRef(false);
  const [loadError, setLoadError] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const [selected, setSelected] = useState<LeadRecord | null>(null);
  const [selectedEtag, setSelectedEtag] = useState<string | null>(null);
  const selectedEtagRef = useRef<string | null>(null);
  const selectionEpochRef = useRef(0);
  const [editForm, setEditForm] = useState<LeadForm>(EMPTY_FORM);
  const [createForm, setCreateForm] = useState<LeadForm>(EMPTY_FORM);
  const [notice, setNotice] = useState<"created" | "saved" | null>(null);
  const [createError, setCreateError] = useState<string | null>(null);
  const [editError, setEditError] = useState<string | null>(null);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [detailReload, setDetailReload] = useState(0);
  const editFormRef = useRef<HTMLFormElement>(null);
  const focusAfterReload = useRef(false);
  const [createAssignees, setCreateAssignees] = useState<LeadAssignee[]>([]);
  const [createAssigneeCursor, setCreateAssigneeCursor] = useState<
    string | null
  >(null);
  const [createAssigneeLoading, setCreateAssigneeLoading] = useState(false);
  const [editAssignees, setEditAssignees] = useState<LeadAssignee[]>([]);
  const [editAssigneeCursor, setEditAssigneeCursor] = useState<string | null>(
    null,
  );
  const [editAssigneeLoading, setEditAssigneeLoading] = useState(false);
  const [filterAssignees, setFilterAssignees] = useState<LeadAssignee[]>([]);
  const [filterAssigneeCursor, setFilterAssigneeCursor] = useState<
    string | null
  >(null);
  const [filterAssigneeLoading, setFilterAssigneeLoading] = useState(false);
  const [knownAssigneeIdsByWorkspace, setKnownAssigneeIdsByWorkspace] =
    useState<Record<string, string[]>>({});
  const filterAssigneeWorkspaceRef = useRef<string | null>(null);
  const filterMoreController = useRef<AbortController | null>(null);
  const createMoreController = useRef<AbortController | null>(null);
  const editMoreController = useRef<AbortController | null>(null);
  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);
  const [targetBranch, setTargetBranch] = useState<string>(branchId ?? "");
  const [targetDepartment, setTargetDepartment] = useState<string>(
    departmentId ?? "",
  );
  const [createAttempt, setCreateAttempt] = useState<{
    key: string;
    fingerprint: string;
  } | null>(null);

  const createAssignmentScope = useMemo(
    () => ({
      branchId: workspaceWide ? targetBranch || null : branchId,
      departmentId: workspaceWide ? targetDepartment || null : departmentId,
    }),
    [branchId, departmentId, targetBranch, targetDepartment, workspaceWide],
  );
  const editAssignmentScope = useMemo(
    () => ({
      branchId: selected?.branch_id ?? branchId,
      departmentId: selected?.department_id ?? departmentId,
    }),
    [branchId, departmentId, selected?.branch_id, selected?.department_id],
  );
  const knownAssigneeIds = knownAssigneeIdsByWorkspace[workspace] ?? [];

  const denyEntitlement = useCallback(() => {
    entitlementEpochRef.current += 1;
    selectionEpochRef.current += 1;
    abortCurrentController(filterMoreController);
    abortCurrentController(createMoreController);
    abortCurrentController(editMoreController);
    setEntitlementRequired(true);
    setAccessChecked(true);
    setPage(null);
    setSelected(null);
    selectedEtagRef.current = null;
    setSelectedEtag(null);
    setAssigneeFilter("all");
    setCreateAssignees([]);
    setCreateAssigneeCursor(null);
    setEditAssignees([]);
    setEditAssigneeCursor(null);
    setFilterAssignees([]);
    setFilterAssigneeCursor(null);
    setFilterAssigneeLoading(false);
    setCreateAssigneeLoading(false);
    setEditAssigneeLoading(false);
    setKnownAssigneeIdsByWorkspace((current) => {
      const next = { ...current };
      delete next[workspace];
      return next;
    });
    setLoadError(false);
    setLoading(false);
  }, [workspace]);

  const hideDeniedData = useCallback(() => {
    const shouldRevalidate = hasSuccessfulReadRef.current;
    entitlementEpochRef.current += 1;
    selectionEpochRef.current += 1;
    abortCurrentController(filterMoreController);
    abortCurrentController(createMoreController);
    abortCurrentController(editMoreController);
    selectedEtagRef.current = null;
    focusAfterReload.current = false;
    setPage(null);
    setSelected(null);
    setSelectedEtag(null);
    setCreateForm(EMPTY_FORM);
    setEditForm(EMPTY_FORM);
    setCreateError(null);
    setEditError(null);
    setDetailError(null);
    setFieldErrors({});
    setNotice(null);
    setCreateAssignees([]);
    setCreateAssigneeCursor(null);
    setEditAssignees([]);
    setEditAssigneeCursor(null);
    setFilterAssignees([]);
    setFilterAssigneeCursor(null);
    setFilterAssigneeLoading(false);
    setCreateAssigneeLoading(false);
    setEditAssigneeLoading(false);
    setKnownAssigneeIdsByWorkspace((current) => {
      const next = { ...current };
      delete next[workspace];
      return next;
    });
    setAccessChecked(false);
    setLoading(false);
    setLoadError(true);
    if (shouldRevalidate) {
      window.dispatchEvent(new Event("workspace-authority-lost"));
    }
  }, [workspace]);

  useEffect(() => {
    const entitlementEpoch = entitlementEpochRef.current;
    const controller = new AbortController();
    void listLeads(
      locale,
      workspace,
      { cursor, source: sourceFilter, assignee: assigneeFilter },
      controller.signal,
    )
      .then((result) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        setPage(result);
        hasSuccessfulReadRef.current = true;
        setKnownAssigneeIdsByWorkspace((current) => ({
          ...current,
          [workspace]: Array.from(
            new Set([
              ...(current[workspace] ?? []),
              ...result.results.flatMap((lead) =>
                lead.assignee_membership_id
                  ? [lead.assignee_membership_id]
                  : [],
              ),
            ]),
          ),
        }));
        setLoading(false);
        setAccessChecked(true);
        setEntitlementRequired(false);
      })
      .catch((error: unknown) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        setLoading(false);
        if (
          error instanceof LeadError &&
          error.code === "authentication_required"
        ) {
          setAccessChecked(true);
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        setAccessChecked(true);
        if (
          error instanceof LeadError &&
          error.code === "entitlement_required"
        ) {
          denyEntitlement();
          return;
        }
        if (error instanceof LeadError && error.code === "not_found") {
          hideDeniedData();
          return;
        }
        setLoadError(true);
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    cursor,
    sourceFilter,
    assigneeFilter,
    refresh,
    denyEntitlement,
    hideDeniedData,
  ]);

  useEffect(() => {
    const selectedId = selected?.id;
    if (!selectedId || selectedEtagRef.current) return;
    const entitlementEpoch = entitlementEpochRef.current;
    const controller = new AbortController();
    void getLead(localeRef.current, workspace, selectedId, controller.signal)
      .then(({ lead, etag }) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        setSelected(lead);
        selectedEtagRef.current = etag;
        setSelectedEtag(etag);
        const form = asForm(lead);
        setEditForm(form);
        setStale(false);
      })
      .catch((error: unknown) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        if (
          error instanceof LeadError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
          return;
        }
        if (
          error instanceof LeadError &&
          error.code === "entitlement_required"
        ) {
          denyEntitlement();
          return;
        }
        if (error instanceof LeadError && error.code === "not_found") {
          hideDeniedData();
          return;
        }
        setDetailError(
          error instanceof LeadError
            ? errorText(error.code, leadMessages[localeRef.current])
            : leadMessages[localeRef.current].unavailable,
        );
      });
    return () => controller.abort();
  }, [
    workspace,
    selected?.id,
    selectedEtag,
    detailReload,
    denyEntitlement,
    hideDeniedData,
  ]);

  useEffect(() => {
    if (!focusAfterReload.current || !selectedEtag || detailError) return;
    focusAfterReload.current = false;
    editFormRef.current?.querySelector<HTMLInputElement>("input")?.focus();
  }, [selectedEtag, detailError]);

  useEffect(() => {
    if (!canWrite || !accessChecked || entitlementRequired) return;
    const entitlementEpoch = entitlementEpochRef.current;
    const controller = new AbortController();
    void listLeadAssignees(
      locale,
      workspace,
      createAssignmentScope,
      controller.signal,
    )
      .then((result) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        setCreateAssignees(result.results);
        setCreateAssigneeCursor(result.next);
      })
      .catch((error: unknown) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        if (
          error instanceof LeadError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        } else if (
          error instanceof LeadError &&
          error.code === "entitlement_required"
        ) {
          denyEntitlement();
        } else if (error instanceof LeadError && error.code === "not_found") {
          hideDeniedData();
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setCreateAssigneeLoading(false);
      });
    return () => {
      controller.abort();
      abortCurrentController(createMoreController);
    };
  }, [
    locale,
    workspace,
    canWrite,
    accessChecked,
    entitlementRequired,
    createAssignmentScope,
    denyEntitlement,
    hideDeniedData,
  ]);

  useEffect(() => {
    if (!canWrite || !accessChecked || entitlementRequired) return;
    const entitlementEpoch = entitlementEpochRef.current;
    const controller = new AbortController();
    void listLeadAssignees(
      locale,
      workspace,
      { includeAllVisible: true, limit: 100 },
      controller.signal,
    )
      .then((result) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        const sameWorkspace = filterAssigneeWorkspaceRef.current === workspace;
        filterAssigneeWorkspaceRef.current = workspace;
        setFilterAssignees((current) =>
          sameWorkspace
            ? Array.from(
                new Map(
                  [...result.results, ...current].map((assignee) => [
                    assignee.id,
                    assignee,
                  ]),
                ).values(),
              )
            : result.results,
        );
        setFilterAssigneeCursor(result.next);
        if (!sameWorkspace) setAssigneeFilter("all");
      })
      .catch((error: unknown) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        if (
          error instanceof LeadError &&
          error.code === "entitlement_required"
        ) {
          denyEntitlement();
        } else if (
          error instanceof LeadError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        } else if (error instanceof LeadError && error.code === "not_found") {
          hideDeniedData();
        }
      });
    return () => controller.abort();
  }, [
    locale,
    workspace,
    canWrite,
    accessChecked,
    entitlementRequired,
    denyEntitlement,
    hideDeniedData,
  ]);

  async function loadMoreFilterAssignees() {
    if (!filterAssigneeCursor || filterAssigneeLoading) return;
    const cursor = new URL(
      filterAssigneeCursor,
      window.location.origin,
    ).searchParams.get("cursor");
    if (!cursor) return;
    filterMoreController.current?.abort();
    const controller = new AbortController();
    filterMoreController.current = controller;
    const entitlementEpoch = entitlementEpochRef.current;
    setFilterAssigneeLoading(true);
    try {
      const result = await listLeadAssignees(
        locale,
        workspace,
        { includeAllVisible: true, limit: 100, cursor },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        entitlementEpoch !== entitlementEpochRef.current
      )
        return;
      setFilterAssignees((current) =>
        Array.from(
          new Map(
            [...current, ...result.results].map((assignee) => [
              assignee.id,
              assignee,
            ]),
          ).values(),
        ),
      );
      setFilterAssigneeCursor(result.next);
    } catch (error) {
      if (
        !controller.signal.aborted &&
        entitlementEpoch === entitlementEpochRef.current &&
        error instanceof LeadError
      ) {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        } else if (error.code === "entitlement_required") {
          denyEntitlement();
        } else if (error.code === "not_found") {
          hideDeniedData();
        }
      }
    } finally {
      if (!controller.signal.aborted) setFilterAssigneeLoading(false);
    }
  }

  useEffect(() => {
    if (!canWrite || !accessChecked || entitlementRequired || !selected) return;
    const entitlementEpoch = entitlementEpochRef.current;
    const controller = new AbortController();
    void listLeadAssignees(
      locale,
      workspace,
      editAssignmentScope,
      controller.signal,
    )
      .then((result) => {
        if (
          controller.signal.aborted ||
          entitlementEpoch !== entitlementEpochRef.current
        )
          return;
        setEditAssignees(result.results);
        setEditAssigneeCursor(result.next);
      })
      .catch((error: unknown) => {
        if (
          !controller.signal.aborted &&
          entitlementEpoch === entitlementEpochRef.current &&
          error instanceof LeadError &&
          error.code === "authentication_required"
        ) {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        } else if (
          !controller.signal.aborted &&
          entitlementEpoch === entitlementEpochRef.current &&
          error instanceof LeadError &&
          error.code === "entitlement_required"
        ) {
          denyEntitlement();
        } else if (
          !controller.signal.aborted &&
          entitlementEpoch === entitlementEpochRef.current &&
          error instanceof LeadError &&
          error.code === "not_found"
        ) {
          hideDeniedData();
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setEditAssigneeLoading(false);
      });
    return () => {
      controller.abort();
      abortCurrentController(editMoreController);
    };
  }, [
    locale,
    workspace,
    canWrite,
    accessChecked,
    entitlementRequired,
    selected,
    editAssignmentScope,
    denyEntitlement,
    hideDeniedData,
  ]);

  useEffect(() => {
    if (!canWrite || !workspaceWide) return;
    const controller = new AbortController();
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    let retries = 0;
    const load = () => {
      void listBranches(locale, workspace, {
        status: "active",
        limit: 100,
        signal: controller.signal,
      })
        .then((result) => {
          if (!controller.signal.aborted) setBranches(result.results);
        })
        .catch((error: unknown) => {
          if (
            !controller.signal.aborted &&
            error instanceof OrganizationApiError &&
            error.code === "rate_limited" &&
            retries < 2
          ) {
            retries += 1;
            retryTimer = setTimeout(load, Math.max(1, error.retryAfter) * 1000);
          }
        });
    };
    load();
    return () => {
      controller.abort();
      if (retryTimer) clearTimeout(retryTimer);
    };
  }, [locale, workspace, canWrite, workspaceWide]);

  useEffect(() => {
    if (
      !canWrite ||
      !accessChecked ||
      entitlementRequired ||
      !workspaceWide ||
      !targetBranch
    )
      return;
    const controller = new AbortController();
    void listDepartments(locale, workspace, {
      branchId: targetBranch,
      status: "active",
      limit: 100,
      signal: controller.signal,
    })
      .then((result) => {
        if (!controller.signal.aborted) setDepartments(result.results);
      })
      .catch(() => undefined);
    return () => controller.abort();
  }, [
    locale,
    workspace,
    canWrite,
    accessChecked,
    entitlementRequired,
    workspaceWide,
    targetBranch,
  ]);

  function resetPaging() {
    setCursor(null);
    setCursorHistory([]);
  }

  function refreshLeads() {
    setLoading(true);
    setLoadError(false);
    setRefresh((value) => value + 1);
  }

  const openLead = useCallback(
    (lead: LeadRecord, etag: string | null = null) => {
      selectionEpochRef.current += 1;
      focusAfterReload.current = false;
      setSelected(lead);
      setDetailError(null);
      selectedEtagRef.current = etag;
      if (etag) {
        setSelectedEtag(etag);
      } else {
        setDetailReload((value) => value + 1);
        setSelectedEtag(null);
      }
      const form = asForm(lead);
      setEditForm(form);
      setStale(false);
      setEditError(null);
      setFieldErrors({});
      setNotice(null);
    },
    [],
  );

  useEffect(() => {
    let active = true;
    let requestGeneration = 0;
    let currentRequest: AbortController | null = null;
    const listener = (event: Event) => {
      const id = (event as CustomEvent<unknown>).detail;
      if (typeof id !== "string") return;
      const epoch = entitlementEpochRef.current;
      const selectionEpoch = selectionEpochRef.current;
      const requestEpoch = ++requestGeneration;
      currentRequest?.abort();
      const controller = new AbortController();
      currentRequest = controller;
      void getLead(localeRef.current, workspace, id, controller.signal)
        .then(({ lead, etag }) => {
          if (
            !active ||
            epoch !== entitlementEpochRef.current ||
            selectionEpoch !== selectionEpochRef.current ||
            requestEpoch !== requestGeneration
          )
            return;
          openLead(lead, etag);
          document.getElementById("workspace-leads-heading")?.scrollIntoView({
            behavior: "smooth",
          });
        })
        .catch((error: unknown) => {
          if (
            !active ||
            controller.signal.aborted ||
            epoch !== entitlementEpochRef.current ||
            selectionEpoch !== selectionEpochRef.current ||
            requestEpoch !== requestGeneration
          )
            return;
          if (
            error instanceof LeadError &&
            error.code === "authentication_required"
          ) {
            window.dispatchEvent(new Event("workspace-authority-lost"));
            return;
          }
          if (
            error instanceof LeadError &&
            error.code === "entitlement_required"
          ) {
            denyEntitlement();
            return;
          }
          if (error instanceof LeadError && error.code === "not_found") {
            hideDeniedData();
            return;
          }
          setDetailError(
            error instanceof LeadError
              ? errorText(error.code, leadMessages[localeRef.current])
              : leadMessages[localeRef.current].unavailable,
          );
        })
        .finally(() => {
          if (currentRequest === controller) currentRequest = null;
        });
    };
    window.addEventListener("open-workspace-lead", listener);
    return () => {
      active = false;
      ++requestGeneration;
      currentRequest?.abort();
      currentRequest = null;
      window.removeEventListener("open-workspace-lead", listener);
    };
  }, [workspace, denyEntitlement, hideDeniedData, openLead]);

  function reloadSelectedLead() {
    if (!selected) return;
    focusAfterReload.current = true;
    setDetailError(null);
    selectedEtagRef.current = null;
    setSelectedEtag(null);
    setDetailReload((value) => value + 1);
  }

  async function loadMoreAssignees(
    scope: { branchId?: string | null; departmentId?: string | null },
    cursorValue: string | null,
    setRows: Dispatch<SetStateAction<LeadAssignee[]>>,
    setCursorValue: Dispatch<SetStateAction<string | null>>,
    setIsLoading: Dispatch<SetStateAction<boolean>>,
    activeController: MutableRefObject<AbortController | null>,
  ) {
    if (!cursorValue) return;
    activeController.current?.abort();
    const controller = new AbortController();
    activeController.current = controller;
    const entitlementEpoch = entitlementEpochRef.current;
    setIsLoading(true);
    try {
      const next = new URL(
        cursorValue,
        window.location.origin,
      ).searchParams.get("cursor");
      const result = await listLeadAssignees(
        locale,
        workspace,
        { ...scope, cursor: next },
        controller.signal,
      );
      if (
        controller.signal.aborted ||
        entitlementEpoch !== entitlementEpochRef.current
      )
        return;
      setRows((current) => [...current, ...result.results]);
      setCursorValue(result.next);
    } catch (error) {
      if (
        !controller.signal.aborted &&
        entitlementEpoch === entitlementEpochRef.current &&
        error instanceof LeadError &&
        error.code === "entitlement_required"
      ) {
        denyEntitlement();
      } else if (
        !controller.signal.aborted &&
        entitlementEpoch === entitlementEpochRef.current &&
        error instanceof LeadError &&
        error.code === "authentication_required"
      ) {
        window.dispatchEvent(new Event("workspace-authority-lost"));
      } else if (
        !controller.signal.aborted &&
        entitlementEpoch === entitlementEpochRef.current &&
        error instanceof LeadError &&
        error.code === "not_found"
      ) {
        hideDeniedData();
      }
    } finally {
      if (activeController.current === controller) {
        activeController.current = null;
        setIsLoading(false);
      }
    }
  }

  function assignmentSelect(
    value: string,
    onChange: (value: string) => void,
    options: LeadAssignee[],
    nextCursor: string | null,
    isLoading: boolean,
    loadMore: () => void,
  ) {
    const missingAssignee =
      value && !options.some((assignee) => assignee.id === value);
    return (
      <>
        <select
          aria-label={copy.assignee}
          value={value}
          onChange={(event) => onChange(event.currentTarget.value)}
        >
          <option value="">{copy.unassigned}</option>
          {missingAssignee && (
            <option value={value}>{copy.assignedHistory}</option>
          )}
          {options.map((assignee) => (
            <option key={assignee.id} value={assignee.id}>
              {assignee.label}
            </option>
          ))}
        </select>
        {nextCursor && (
          <button
            type="button"
            className="workspace-leads-more"
            onClick={loadMore}
            disabled={isLoading}
          >
            {isLoading ? copy.loadingAssignees : copy.moreAssignees}
          </button>
        )}
      </>
    );
  }

  function createPayload(): LeadInput {
    return {
      full_name: createForm.full_name,
      email: emptyOptional(createForm.email),
      phone: emptyOptional(createForm.phone),
      source: createForm.source,
      notes: emptyOptional(createForm.notes),
      assignee_membership_id: createForm.assignee_membership_id || null,
      ...(workspaceWide && targetBranch
        ? {
            branch_id: targetBranch,
            department_id: targetDepartment || null,
          }
        : {}),
    };
  }

  async function submitCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const selectionEpoch = selectionEpochRef.current;
    const payload = createPayload();
    const fingerprint = JSON.stringify(payload);
    const key =
      createAttempt?.fingerprint === fingerprint
        ? createAttempt.key
        : crypto.randomUUID();
    if (createAttempt?.fingerprint !== fingerprint) {
      setCreateAttempt({ key, fingerprint });
    }
    const controller = new AbortController();
    setBusy(true);
    setCreateError(null);
    setFieldErrors({});
    try {
      const receipt = await createLead(
        locale,
        workspace,
        payload,
        key,
        controller.signal,
      );
      const detail = await getLead(
        locale,
        workspace,
        receipt.data.id,
        controller.signal,
      );
      setCreateForm(EMPTY_FORM);
      setCreateAttempt(null);
      if (selectionEpochRef.current === selectionEpoch) {
        openLead(detail.lead, detail.etag);
      }
      setNotice("created");
      resetPaging();
      setRefresh((value) => value + 1);
    } catch (error) {
      if (!(error instanceof LeadError)) {
        setCreateError(copy.unavailable);
      } else {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        }
        if (error.code === "entitlement_required") {
          denyEntitlement();
          return;
        }
        if (error.code === "not_found") {
          hideDeniedData();
          return;
        }
        setCreateError(errorText(error.code, copy));
        setFieldErrors(
          Object.fromEntries(
            error.errors.map((item) => [item.field ?? "", copy.invalidField]),
          ),
        );
      }
    } finally {
      setBusy(false);
    }
  }

  async function submitEdit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected || !selectedEtag || busy) return;
    const currentForm = editForm;
    const selectionEpoch = selectionEpochRef.current;
    const editedLeadId = selected.id;
    const patch: LeadPatch = {
      full_name: currentForm.full_name,
      email: emptyOptional(currentForm.email),
      phone: emptyOptional(currentForm.phone),
      source: currentForm.source,
      notes: emptyOptional(currentForm.notes),
      assignee_membership_id: currentForm.assignee_membership_id || null,
    };
    const controller = new AbortController();
    setBusy(true);
    setEditError(null);
    setFieldErrors({});
    try {
      const result = await updateLead(
        locale,
        workspace,
        selected.id,
        patch,
        selectedEtag,
        controller.signal,
      );
      if (
        selectionEpochRef.current === selectionEpoch &&
        selected?.id === editedLeadId
      ) {
        setSelected(result.lead);
        selectedEtagRef.current = result.etag;
        setSelectedEtag(result.etag);
        const form = asForm(result.lead);
        setEditForm(form);
        setStale(false);
      }
      setNotice("saved");
      setRefresh((value) => value + 1);
    } catch (error) {
      if (!(error instanceof LeadError)) {
        if (selectionEpochRef.current === selectionEpoch) {
          setEditError(copy.unavailable);
        }
      } else {
        if (error.code === "authentication_required") {
          window.dispatchEvent(new Event("workspace-authority-lost"));
        }
        if (error.code === "entitlement_required") {
          denyEntitlement();
          return;
        }
        if (error.code === "not_found") {
          hideDeniedData();
          return;
        }
        if (
          selectionEpochRef.current === selectionEpoch &&
          selected?.id === editedLeadId
        ) {
          if (error.code === "precondition_failed") setStale(true);
          if (error.code !== "precondition_failed") {
            setEditError(errorText(error.code, copy));
          }
          setFieldErrors(
            Object.fromEntries(
              error.errors.map((item) => [item.field ?? "", copy.invalidField]),
            ),
          );
        }
      }
    } finally {
      setBusy(false);
    }
  }

  const updateEditForm = useCallback((next: LeadForm) => {
    setEditForm(next);
  }, []);

  function loadMoreCreateAssignees() {
    return loadMoreAssignees(
      createAssignmentScope,
      createAssigneeCursor,
      setCreateAssignees,
      setCreateAssigneeCursor,
      setCreateAssigneeLoading,
      createMoreController,
    );
  }

  function loadMoreEditAssignees() {
    return loadMoreAssignees(
      editAssignmentScope,
      editAssigneeCursor,
      setEditAssignees,
      setEditAssigneeCursor,
      setEditAssigneeLoading,
      editMoreController,
    );
  }

  const createFormFields = (
    form: LeadForm,
    update: (next: LeadForm) => void,
    includeScope = true,
  ) => (
    <>
      <label>
        {copy.fullName}
        <input
          required
          maxLength={160}
          value={form.full_name}
          onChange={(event) =>
            update({ ...form, full_name: event.target.value })
          }
        />
      </label>
      <label>
        {copy.email}
        <input
          type="text"
          inputMode="email"
          maxLength={254}
          value={form.email}
          onChange={(event) => update({ ...form, email: event.target.value })}
          aria-invalid={Boolean(fieldErrors.email)}
        />
        {fieldErrors.email && (
          <span className="workspace-leads-error">{fieldErrors.email}</span>
        )}
      </label>
      <label>
        {copy.phone}
        <input
          type="tel"
          maxLength={32}
          value={form.phone}
          onChange={(event) => update({ ...form, phone: event.target.value })}
          aria-invalid={Boolean(fieldErrors.phone)}
        />
        {fieldErrors.phone && (
          <span className="workspace-leads-error">{fieldErrors.phone}</span>
        )}
      </label>
      <label>
        {copy.source}
        <select
          value={form.source}
          onChange={(event) =>
            update({ ...form, source: event.target.value as LeadSource })
          }
        >
          {SOURCES.map((source) => (
            <option value={source} key={source}>
              {copy.sources[source]}
            </option>
          ))}
        </select>
      </label>
      {includeScope && workspaceWide && canWrite && (
        <div className="workspace-leads-scope">
          <label>
            {copy.branch}
            <select
              value={targetBranch}
              onChange={(event) => {
                setTargetBranch(event.target.value);
                setTargetDepartment("");
                setCreateAssignees([]);
                setCreateAssigneeCursor(null);
                update({ ...form, assignee_membership_id: "" });
              }}
            >
              <option value="">{copy.workspaceWide}</option>
              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {orgLocalizedLabel(branch.name, locale)}
                </option>
              ))}
            </select>
          </label>
          {targetBranch && (
            <label>
              {copy.department}
              <select
                value={targetDepartment}
                onChange={(event) => {
                  setTargetDepartment(event.target.value);
                  setCreateAssignees([]);
                  setCreateAssigneeCursor(null);
                  update({ ...form, assignee_membership_id: "" });
                }}
              >
                <option value="">{copy.allDepartments}</option>
                {departments.map((department) => (
                  <option key={department.id} value={department.id}>
                    {orgLocalizedLabel(department.name, locale)}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      <label>
        {copy.assignee}
        {assignmentSelect(
          form.assignee_membership_id,
          (value) => update({ ...form, assignee_membership_id: value }),
          includeScope ? createAssignees : editAssignees,
          includeScope ? createAssigneeCursor : editAssigneeCursor,
          includeScope ? createAssigneeLoading : editAssigneeLoading,
          includeScope ? loadMoreCreateAssignees : loadMoreEditAssignees,
        )}
      </label>
      <label className="workspace-leads-notes">
        {copy.notes}
        <textarea
          rows={3}
          maxLength={2000}
          value={form.notes}
          onChange={(event) => update({ ...form, notes: event.target.value })}
        />
      </label>
    </>
  );

  return (
    <section
      className="workspace-leads"
      aria-labelledby="workspace-leads-heading"
    >
      <div className="workspace-leads-heading">
        <div>
          <h2 id="workspace-leads-heading">{copy.heading}</h2>
          {page && <p>{copy.leadCount(page.results.length)}</p>}
        </div>
        <div className="workspace-leads-filters">
          <label>
            {copy.filterSource}
            <select
              value={sourceFilter}
              onChange={(event) => {
                setLoading(true);
                setLoadError(false);
                setSourceFilter(event.target.value as LeadSource | "all");
                resetPaging();
              }}
            >
              <option value="all">{copy.allSources}</option>
              {SOURCES.map((source) => (
                <option key={source} value={source}>
                  {copy.sources[source]}
                </option>
              ))}
            </select>
          </label>
          {!entitlementRequired && (
            <label>
              {copy.filterAssignee}
              <select
                value={assigneeFilter}
                onChange={(event) => {
                  setLoading(true);
                  setLoadError(false);
                  setAssigneeFilter(event.target.value);
                  resetPaging();
                }}
              >
                <option value="all">{copy.allAssignees}</option>
                <option value="unassigned">{copy.unassigned}</option>
                {canWrite
                  ? filterAssignees.map((assignee) => (
                      <option key={assignee.id} value={assignee.id}>
                        {assignee.label}
                      </option>
                    ))
                  : knownAssigneeIds.map((id) => (
                      <option key={id} value={id}>
                        {`${copy.assignedHistory} (${id.slice(0, 8)})`}
                      </option>
                    ))}
              </select>
            </label>
          )}
          {!entitlementRequired && canWrite && filterAssigneeCursor && (
            <button
              type="button"
              onClick={() => void loadMoreFilterAssignees()}
              disabled={filterAssigneeLoading}
            >
              {copy.moreAssignees}
            </button>
          )}
        </div>
      </div>

      {notice && (
        <p className="workspace-leads-notice" role="status">
          {notice === "created" ? copy.created : copy.saved}
        </p>
      )}
      {entitlementRequired && (
        <p className="workspace-leads-alert" role="status">
          {copy.disabled}
        </p>
      )}
      {loadError && (
        <div className="workspace-leads-alert" role="alert">
          <span>{copy.loadFailed}</span>
          <button type="button" onClick={refreshLeads}>
            {copy.reload}
          </button>
        </div>
      )}
      {loading && <p role="status">{copy.loading}</p>}
      {!loading && !loadError && page?.results.length === 0 && (
        <p className="workspace-leads-empty">{copy.empty}</p>
      )}
      {!loading && !loadError && page && page.results.length > 0 && (
        <>
          <div
            className="workspace-leads-list"
            role="list"
            aria-label={copy.heading}
          >
            {page.results.map((lead) => (
              <article
                className="workspace-lead-row"
                role="listitem"
                key={lead.id}
              >
                <div className="workspace-lead-primary">
                  <strong>{lead.full_name}</strong>
                  <span>{lead.email || lead.phone || copy.noContact}</span>
                </div>
                <div className="workspace-lead-contact">
                  {lead.email && (
                    <span dir="auto">
                      <bdi>{lead.email}</bdi>
                    </span>
                  )}
                  {lead.phone && (
                    <span dir="auto">
                      <bdi>{lead.phone}</bdi>
                    </span>
                  )}
                </div>
                <span className="workspace-lead-source">
                  {copy.sources[lead.source]}
                </span>
                <span className="workspace-lead-assignee">
                  {lead.assignee_membership_id
                    ? (filterAssignees.find(
                        (item) => item.id === lead.assignee_membership_id,
                      )?.label ??
                      createAssignees.find(
                        (item) => item.id === lead.assignee_membership_id,
                      )?.label ??
                      copy.assignedHistory)
                    : copy.unassigned}
                </span>
                <time dateTime={lead.created_at}>
                  {new Date(lead.created_at).toLocaleDateString(locale)}
                </time>
                <button type="button" onClick={() => openLead(lead)}>
                  {copy.open}
                </button>
              </article>
            ))}
          </div>
          <nav
            className="workspace-leads-pagination"
            aria-label={copy.pagination}
          >
            <button
              type="button"
              disabled={cursorHistory.length === 0}
              onClick={() => {
                const history = cursorHistory.slice(0, -1);
                setCursorHistory(history);
                setCursor(history.at(-1) ?? null);
              }}
            >
              {copy.previous}
            </button>
            <button
              type="button"
              disabled={!page.next}
              onClick={() => {
                if (!page.next) return;
                const nextCursor = new URL(
                  page.next,
                  window.location.origin,
                ).searchParams.get("cursor");
                if (!nextCursor) return;
                setCursorHistory((history) => [...history, cursor]);
                setCursor(nextCursor);
              }}
            >
              {copy.next}
            </button>
          </nav>
        </>
      )}

      {canWrite && accessChecked && !entitlementRequired && (
        <form className="workspace-leads-form" onSubmit={submitCreate}>
          <h3>{copy.createHeading}</h3>
          {createError && (
            <p className="workspace-leads-alert" role="alert">
              {createError}
            </p>
          )}
          <fieldset className="workspace-leads-fieldset" disabled={busy}>
            <div className="workspace-leads-form-grid">
              {/* Helper installs event callbacks; controller refs are read only after a click. */}
              {/* eslint-disable-next-line react-hooks/refs */}
              {createFormFields(createForm, (next) => {
                setCreateForm(next);
                setCreateAttempt(null);
              })}
            </div>
          </fieldset>
          <button type="submit" disabled={busy}>
            {busy ? copy.saving : copy.create}
          </button>
        </form>
      )}

      {selected && (
        <section
          className="workspace-leads-detail"
          aria-labelledby="lead-detail-heading"
        >
          <div className="workspace-leads-detail-heading">
            <h3 id="lead-detail-heading">{selected.full_name}</h3>
            <button
              type="button"
              onClick={() => {
                selectionEpochRef.current += 1;
                focusAfterReload.current = false;
                selectedEtagRef.current = null;
                setSelected(null);
                setSelectedEtag(null);
              }}
            >
              {copy.close}
            </button>
          </div>
          <LeadDeal
            key={`${locale}:${workspace}:${selected.id}`}
            locale={locale}
            workspace={workspace}
            leadId={selected.id}
            canWrite={canWrite}
          />
          {stale && (
            <div className="workspace-leads-alert" role="alert">
              <span>{copy.stale}</span>
              <button type="button" onClick={reloadSelectedLead}>
                {copy.reloadItem}
              </button>
            </div>
          )}
          {editError && (
            <p className="workspace-leads-alert" role="alert">
              {editError}
            </p>
          )}
          {detailError && (
            <div className="workspace-leads-alert" role="alert">
              <span>{detailError}</span>
              <button type="button" onClick={reloadSelectedLead}>
                {copy.reloadItem}
              </button>
            </div>
          )}
          {canWrite && !entitlementRequired ? (
            <form ref={editFormRef} onSubmit={submitEdit}>
              <fieldset
                className="workspace-leads-fieldset"
                disabled={!selectedEtag || stale || busy}
              >
                <div className="workspace-leads-form-grid">
                  {/* eslint-disable-next-line react-hooks/refs */}
                  {createFormFields(editForm, updateEditForm, false)}
                </div>
                <div className="workspace-leads-actions">
                  <button type="submit">
                    {busy ? copy.saving : copy.save}
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const form = asForm(selected);
                      setEditForm(form);
                    }}
                  >
                    {copy.reset}
                  </button>
                </div>
              </fieldset>
            </form>
          ) : (
            <dl className="workspace-leads-readonly">
              <div>
                <dt>{copy.fullName}</dt>
                <dd>{selected.full_name}</dd>
              </div>
              <div>
                <dt>{copy.email}</dt>
                <dd>
                  {selected.email ? (
                    <bdi>{selected.email}</bdi>
                  ) : (
                    copy.notProvided
                  )}
                </dd>
              </div>
              <div>
                <dt>{copy.phone}</dt>
                <dd>
                  {selected.phone ? (
                    <bdi>{selected.phone}</bdi>
                  ) : (
                    copy.notProvided
                  )}
                </dd>
              </div>
              <div>
                <dt>{copy.source}</dt>
                <dd>{copy.sources[selected.source]}</dd>
              </div>
              <div>
                <dt>{copy.assignee}</dt>
                <dd>
                  {selected.assignee_membership_id
                    ? (editAssignees.find(
                        (item) => item.id === selected.assignee_membership_id,
                      )?.label ?? copy.assignedHistory)
                    : copy.unassigned}
                </dd>
              </div>
              <div>
                <dt>{copy.notes}</dt>
                <dd>{selected.notes || copy.notProvided}</dd>
              </div>
            </dl>
          )}
        </section>
      )}
    </section>
  );
}
