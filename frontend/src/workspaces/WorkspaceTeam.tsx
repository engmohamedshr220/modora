import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import {
  organizationMessages,
  staffMessages,
  type Locale,
} from "../i18n/messages";
import {
  listBranches,
  listDepartments,
  orgLocalizedLabel,
  type BranchRecord,
  type DepartmentRecord,
} from "./organizationApi";
import {
  createStaffInvitation,
  extractCursorParam,
  getMembership,
  listMemberships,
  listStaffInvitations,
  revokeMembership,
  revokeStaffInvitation,
  StaffApiError,
  updateMembershipScope,
  type Membership,
  type StaffInvitation,
  type StaffRole,
} from "./staffApi";

type PendingInviteAttempt = {
  email: string;
  role: StaffRole;
  locale: Locale;
  branch_id: string | null;
  department_id: string | null;
  key: string;
};

type RevokeTarget =
  | { kind: "invitation"; item: StaffInvitation }
  | { kind: "membership"; item: Membership };

export function WorkspaceTeam({
  locale,
  workspace,
}: {
  locale: Locale;
  workspace: string;
}) {
  const copy = staffMessages[locale];
  const orgCopy = organizationMessages[locale];
  const [invitations, setInvitations] = useState<StaffInvitation[]>([]);
  const [invitationsNext, setInvitationsNext] = useState<string | null>(null);
  const [invitationsPrev, setInvitationsPrev] = useState<string | null>(null);
  const [invitationCursor, setInvitationCursor] = useState<string | null>(null);
  const [invitationEtags, setInvitationEtags] = useState<
    Record<string, string>
  >({});

  const [memberships, setMemberships] = useState<Membership[]>([]);
  const [membershipsNext, setMembershipsNext] = useState<string | null>(null);
  const [membershipsPrev, setMembershipsPrev] = useState<string | null>(null);
  const [membershipCursor, setMembershipCursor] = useState<string | null>(null);

  const [branches, setBranches] = useState<BranchRecord[]>([]);
  const [departments, setDepartments] = useState<DepartmentRecord[]>([]);

  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);

  const [email, setEmail] = useState("");
  const [role, setRole] = useState<StaffRole>("receptionist");
  const [inviteBranchId, setInviteBranchId] = useState("");
  const [inviteDepartmentId, setInviteDepartmentId] = useState("");
  const [attempt, setAttempt] = useState<PendingInviteAttempt | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const [revokeTarget, setRevokeTarget] = useState<RevokeTarget | null>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);
  const revokeKeyRef = useRef<string>("");

  const [scopeTarget, setScopeTarget] = useState<Membership | null>(null);
  const [scopeEtag, setScopeEtag] = useState<string | null>(null);
  const [scopeBranchId, setScopeBranchId] = useState("");
  const [scopeDepartmentId, setScopeDepartmentId] = useState("");
  const scopeDialogRef = useRef<HTMLDialogElement>(null);
  const scopeKeyRef = useRef<string>("");

  const notifyAuthorityLost = useCallback(() => {
    window.dispatchEvent(new Event("workspace-authority-lost"));
  }, []);

  const load = useCallback(
    async (
      options: {
        invCursor?: string | null;
        memCursor?: string | null;
        signal?: AbortSignal;
      } = {},
    ) => {
      setLoading(true);
      setLoadFailed(false);
      try {
        const [invPage, memPage, branchPage, deptPage] = await Promise.all([
          listStaffInvitations(locale, workspace, {
            limit: 10,
            cursor: options.invCursor ?? invitationCursor,
            signal: options.signal,
          }),
          listMemberships(locale, workspace, {
            limit: 10,
            cursor: options.memCursor ?? membershipCursor,
            signal: options.signal,
          }),
          listBranches(locale, workspace, {
            status: "active",
            limit: 100,
            signal: options.signal,
          }).catch(() => ({ results: [], next: null, previous: null })),
          listDepartments(locale, workspace, {
            status: "active",
            limit: 100,
            signal: options.signal,
          }).catch(() => ({ results: [], next: null, previous: null })),
        ]);
        if (options.signal?.aborted) return;
        setInvitations(invPage.results);
        setInvitationsNext(extractCursorParam(invPage.next));
        setInvitationsPrev(extractCursorParam(invPage.previous));
        setMemberships(memPage.results);
        setMembershipsNext(extractCursorParam(memPage.next));
        setMembershipsPrev(extractCursorParam(memPage.previous));
        setBranches(branchPage.results);
        setDepartments(deptPage.results);
      } catch (caught) {
        if (options.signal?.aborted) return;
        if (
          caught instanceof StaffApiError &&
          (caught.status === 401 || caught.status === 404)
        ) {
          notifyAuthorityLost();
          return;
        }
        setLoadFailed(true);
      } finally {
        if (!options.signal?.aborted) setLoading(false);
      }
    },
    [
      locale,
      workspace,
      invitationCursor,
      membershipCursor,
      notifyAuthorityLost,
    ],
  );

  useEffect(() => {
    const controller = new AbortController();
    queueMicrotask(() => {
      if (!controller.signal.aborted) {
        void load({ signal: controller.signal });
      }
    });
    return () => controller.abort();
  }, [load]);

  function mapErrorMessage(caught: unknown): string {
    if (caught instanceof StaffApiError) {
      if (caught.code === "conflict") return copy.conflictError;
      if (caught.code === "validation_error") return copy.validationError;
      if (caught.code === "invalid_state_transition") return copy.stateError;
      if (
        caught.code === "precondition_failed" ||
        caught.code === "precondition_required"
      ) {
        return copy.preconditionError;
      }
      if (caught.code === "rate_limited") return copy.rateLimited;
    }
    return copy.unavailable;
  }

  function scopeLabel(
    branchId?: string | null,
    departmentId?: string | null,
  ): string {
    if (!branchId && !departmentId) return orgCopy.scopeNone;
    const branch = branchId
      ? branches.find((item) => item.id === branchId)
      : undefined;
    const dept = departmentId
      ? departments.find((item) => item.id === departmentId)
      : undefined;
    const bName = branch
      ? orgLocalizedLabel(branch.name, locale) || branch.code
      : branchId;
    if (departmentId) {
      const dName = dept
        ? orgLocalizedLabel(dept.name, locale) || dept.code
        : departmentId;
      return `${bName ?? ""} / ${dName}`;
    }
    return `${orgCopy.scopeBranch}: ${bName}`;
  }

  async function submitInvite(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    const trimmed = email.trim();
    const command: PendingInviteAttempt = attempt ?? {
      email: trimmed,
      role,
      locale,
      branch_id: inviteBranchId || null,
      department_id: inviteBranchId ? inviteDepartmentId || null : null,
      key: crypto.randomUUID(),
    };
    if (!command.email) {
      setError(copy.validationError);
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    setAttempt(command);
    try {
      const { invitation, etag } = await createStaffInvitation(
        locale,
        workspace,
        {
          email: command.email,
          role: command.role,
          locale: command.locale,
          branch_id: command.branch_id,
          department_id: command.department_id,
        },
        command.key,
      );
      if (etag) {
        setInvitationEtags((prev) => ({ ...prev, [invitation.id]: etag }));
      }
      setAttempt(null);
      setEmail("");
      setInviteBranchId("");
      setInviteDepartmentId("");
      setNotice(copy.invited);
      await load({ invCursor: null, memCursor: membershipCursor });
    } catch (caught) {
      if (
        caught instanceof StaffApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        setAttempt(null);
        notifyAuthorityLost();
        return;
      }
      if (
        caught instanceof StaffApiError &&
        (caught.code === "validation_error" ||
          caught.code === "conflict" ||
          caught.code === "idempotency_key_reused")
      ) {
        setAttempt(null);
      }
      setError(mapErrorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function openRevokeDialog(target: RevokeTarget) {
    setRevokeTarget(target);
    revokeKeyRef.current = crypto.randomUUID();
    setError("");
    setNotice("");
    dialogRef.current?.showModal();
  }

  function closeRevokeDialog() {
    dialogRef.current?.close();
    setRevokeTarget(null);
  }

  async function confirmRevoke() {
    if (!revokeTarget || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    const target = revokeTarget;
    const key = revokeKeyRef.current || crypto.randomUUID();
    dialogRef.current?.close();
    try {
      if (target.kind === "invitation") {
        const expectedEtag = invitationEtags[target.item.id] ?? null;
        await revokeStaffInvitation(
          locale,
          workspace,
          target.item.id,
          key,
          expectedEtag,
        );
        setNotice(copy.invitationRevoked);
      } else {
        await revokeMembership(locale, workspace, target.item.id, key);
        setNotice(copy.memberRevoked);
      }
      setRevokeTarget(null);
      await load();
    } catch (caught) {
      if (
        caught instanceof StaffApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      setError(mapErrorMessage(caught));
      if (
        caught instanceof StaffApiError &&
        (caught.code === "invalid_state_transition" ||
          caught.code === "precondition_failed")
      ) {
        await load();
      }
      setRevokeTarget(null);
    } finally {
      setBusy(false);
    }
  }

  async function openScopeDialog(member: Membership) {
    setError("");
    setNotice("");
    setBusy(true);
    try {
      const { membership, etag } = await getMembership(
        locale,
        workspace,
        member.id,
      );
      setScopeTarget(membership);
      setScopeEtag(
        etag ?? `"membership-v1:${membership.id}:${membership.updated_at}"`,
      );
      setScopeBranchId(membership.branch_id ?? "");
      setScopeDepartmentId(membership.department_id ?? "");
      scopeKeyRef.current = crypto.randomUUID();
      scopeDialogRef.current?.showModal();
    } catch (caught) {
      if (
        caught instanceof StaffApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      setError(mapErrorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  function closeScopeDialog() {
    scopeDialogRef.current?.close();
    setScopeTarget(null);
    setScopeEtag(null);
  }

  async function confirmScopeUpdate(event: FormEvent) {
    event.preventDefault();
    if (!scopeTarget || !scopeEtag || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    const target = scopeTarget;
    const etag = scopeEtag;
    const key = scopeKeyRef.current || crypto.randomUUID();
    scopeDialogRef.current?.close();
    try {
      await updateMembershipScope(
        locale,
        workspace,
        target.id,
        {
          branch_id: scopeBranchId || null,
          department_id: scopeBranchId ? scopeDepartmentId || null : null,
        },
        etag,
        key,
      );
      setScopeTarget(null);
      setScopeEtag(null);
      setNotice(orgCopy.scopeUpdated);
      await load();
    } catch (caught) {
      if (
        caught instanceof StaffApiError &&
        (caught.status === 401 || caught.status === 404)
      ) {
        notifyAuthorityLost();
        return;
      }
      setError(mapErrorMessage(caught));
      if (
        caught instanceof StaffApiError &&
        (caught.code === "precondition_failed" ||
          caught.code === "invalid_state_transition")
      ) {
        await load();
      }
      setScopeTarget(null);
      setScopeEtag(null);
    } finally {
      setBusy(false);
    }
  }

  function formatTimestamp(iso: string): string {
    try {
      return new Intl.DateTimeFormat(locale, {
        dateStyle: "medium",
        timeStyle: "short",
      }).format(new Date(iso));
    } catch {
      return iso;
    }
  }

  const inviteDepartments = departments.filter(
    (dept) => dept.branch_id === inviteBranchId,
  );
  const scopeDepartments = departments.filter(
    (dept) => dept.branch_id === scopeBranchId,
  );

  return (
    <section
      className="workspace-team"
      aria-labelledby="workspace-team-heading"
    >
      <div className="profile-header">
        <h2 id="workspace-team-heading">{copy.heading}</h2>
        <button
          type="button"
          disabled={loading || busy}
          onClick={() => void load()}
        >
          {copy.reload}
        </button>
      </div>

      <form onSubmit={(event) => void submitInvite(event)} noValidate>
        <h3>{copy.inviteHeading}</h3>
        <label>
          {copy.email}
          <input
            type="email"
            inputMode="email"
            autoComplete="email"
            dir="ltr"
            required
            maxLength={254}
            readOnly={!!attempt}
            disabled={busy}
            value={email}
            onChange={(event) => {
              setEmail(event.target.value);
              setError("");
            }}
          />
        </label>
        <label>
          {copy.role}
          <select
            disabled={busy || !!attempt}
            value={role}
            onChange={(event) => setRole(event.target.value as StaffRole)}
          >
            <option value="receptionist">{copy.roles.receptionist}</option>
            <option value="provider">{copy.roles.provider}</option>
          </select>
        </label>
        {branches.length > 0 && (
          <>
            <label>
              {orgCopy.scopeBranch}
              <select
                disabled={busy || !!attempt}
                value={inviteBranchId}
                onChange={(event) => {
                  setInviteBranchId(event.target.value);
                  setInviteDepartmentId("");
                }}
              >
                <option value="">{orgCopy.scopeWorkspaceWide}</option>
                {branches.map((branch) => (
                  <option key={branch.id} value={branch.id}>
                    {orgLocalizedLabel(branch.name, locale) || branch.code}
                  </option>
                ))}
              </select>
            </label>
            {inviteBranchId && inviteDepartments.length > 0 && (
              <label>
                {orgCopy.scopeDepartment}
                <select
                  disabled={busy || !!attempt}
                  value={inviteDepartmentId}
                  onChange={(event) =>
                    setInviteDepartmentId(event.target.value)
                  }
                >
                  <option value="">{orgCopy.scopeBranch}</option>
                  {inviteDepartments.map((dept) => (
                    <option key={dept.id} value={dept.id}>
                      {orgLocalizedLabel(dept.name, locale) || dept.code}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </>
        )}
        <div className="registration-actions">
          <button type="submit" disabled={busy}>
            {busy ? copy.inviting : attempt ? copy.retryInvite : copy.invite}
          </button>
          {attempt && (
            <button
              type="button"
              disabled={busy}
              onClick={() => {
                setAttempt(null);
                setError("");
              }}
            >
              {copy.cancel}
            </button>
          )}
        </div>
      </form>

      {notice && <p role="status">{notice}</p>}
      {error && <p role="alert">{error}</p>}
      {loading && <p role="status">{copy.loading}</p>}
      {loadFailed && !loading && <p role="alert">{copy.unavailable}</p>}

      <h3>{copy.invitationsHeading}</h3>
      {!loading && invitations.length === 0 ? (
        <p>{copy.emptyInvitations}</p>
      ) : (
        <ul className="location-list" aria-label={copy.invitationsHeading}>
          {invitations.map((inv) => (
            <li key={inv.id} className="location-card">
              <div className="location-card-header">
                <bdi dir="ltr">{inv.email}</bdi>
                <div className="location-badges">
                  <span className="location-badge">{copy.roles[inv.role]}</span>
                  <span className="location-badge">
                    {copy.statuses[inv.status]}
                  </span>
                  <span className="location-badge">
                    {copy.deliveryStates[inv.delivery_state]}
                  </span>
                  <span className="location-badge">
                    {scopeLabel(inv.branch_id, inv.department_id)}
                  </span>
                </div>
              </div>
              <p className="profile-hint">
                {copy.expires}:{" "}
                <bdi dir="ltr">{formatTimestamp(inv.expires_at)}</bdi>
              </p>
              {inv.status === "pending" && (
                <div className="registration-actions">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      openRevokeDialog({ kind: "invitation", item: inv })
                    }
                  >
                    {copy.revokeInvitation}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {(invitationsPrev !== null || invitationsNext !== null) && (
        <div className="registration-actions">
          <button
            type="button"
            disabled={loading || invitationsPrev === null}
            onClick={() => setInvitationCursor(invitationsPrev)}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={loading || invitationsNext === null}
            onClick={() => setInvitationCursor(invitationsNext)}
          >
            {copy.next}
          </button>
        </div>
      )}

      <h3>{copy.membersHeading}</h3>
      {!loading && memberships.length === 0 ? (
        <p>{copy.emptyMembers}</p>
      ) : (
        <ul className="location-list" aria-label={copy.membersHeading}>
          {memberships.map((member) => (
            <li key={member.id} className="location-card">
              <div className="location-card-header">
                <bdi dir="ltr">{member.user_email}</bdi>
                <div className="location-badges">
                  <span className="location-badge">
                    {copy.roles[member.role]}
                  </span>
                  <span className="location-badge">
                    {copy.statuses[member.status]}
                  </span>
                  <span className="location-badge">
                    {scopeLabel(member.branch_id, member.department_id)}
                  </span>
                </div>
              </div>
              {member.revoked_at && (
                <p className="profile-hint">
                  {copy.revokedAt}:{" "}
                  <bdi dir="ltr">{formatTimestamp(member.revoked_at)}</bdi>
                </p>
              )}
              {member.role !== "owner" && member.status === "active" && (
                <div className="registration-actions">
                  {branches.length > 0 && (
                    <button
                      type="button"
                      disabled={busy}
                      onClick={() => void openScopeDialog(member)}
                    >
                      {orgCopy.editScope}
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() =>
                      openRevokeDialog({ kind: "membership", item: member })
                    }
                  >
                    {copy.revokeMember}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
      {(membershipsPrev !== null || membershipsNext !== null) && (
        <div className="registration-actions">
          <button
            type="button"
            disabled={loading || membershipsPrev === null}
            onClick={() => setMembershipCursor(membershipsPrev)}
          >
            {copy.previous}
          </button>
          <button
            type="button"
            disabled={loading || membershipsNext === null}
            onClick={() => setMembershipCursor(membershipsNext)}
          >
            {copy.next}
          </button>
        </div>
      )}

      <dialog
        ref={dialogRef}
        aria-labelledby="staff-revoke-title"
        aria-describedby="staff-revoke-description"
        onCancel={() => setRevokeTarget(null)}
      >
        <h2 id="staff-revoke-title">
          {revokeTarget?.kind === "invitation"
            ? copy.confirmRevokeInvitationTitle
            : copy.confirmRevokeMemberTitle}
        </h2>
        <p id="staff-revoke-description">
          {revokeTarget?.kind === "invitation"
            ? copy.confirmRevokeInvitationBody
            : copy.confirmRevokeMemberBody}
        </p>
        <div className="registration-actions">
          <button type="button" onClick={closeRevokeDialog}>
            {copy.cancel}
          </button>
          <button type="button" onClick={() => void confirmRevoke()}>
            {copy.confirm}
          </button>
        </div>
      </dialog>

      <dialog
        ref={scopeDialogRef}
        aria-labelledby="member-scope-title"
        aria-describedby="member-scope-description"
        onCancel={closeScopeDialog}
      >
        <h2 id="member-scope-title">{orgCopy.editScopeTitle}</h2>
        <p id="member-scope-description">{orgCopy.editScopeBody}</p>
        <form onSubmit={(event) => void confirmScopeUpdate(event)}>
          <label>
            {orgCopy.scopeBranch}
            <select
              value={scopeBranchId}
              onChange={(event) => {
                setScopeBranchId(event.target.value);
                setScopeDepartmentId("");
              }}
            >
              <option value="">{orgCopy.scopeWorkspaceWide}</option>
              {branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {orgLocalizedLabel(branch.name, locale) || branch.code}
                </option>
              ))}
            </select>
          </label>
          {scopeBranchId && scopeDepartments.length > 0 && (
            <label>
              {orgCopy.scopeDepartment}
              <select
                value={scopeDepartmentId}
                onChange={(event) => setScopeDepartmentId(event.target.value)}
              >
                <option value="">{orgCopy.scopeBranch}</option>
                {scopeDepartments.map((dept) => (
                  <option key={dept.id} value={dept.id}>
                    {orgLocalizedLabel(dept.name, locale) || dept.code}
                  </option>
                ))}
              </select>
            </label>
          )}
          <div className="registration-actions">
            <button type="button" onClick={closeScopeDialog}>
              {orgCopy.cancel}
            </button>
            <button type="submit" disabled={busy}>
              {orgCopy.saveScope}
            </button>
          </div>
        </form>
      </dialog>
    </section>
  );
}
