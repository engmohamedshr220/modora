import { expect, test, type Page } from "@playwright/test";
import type { CaseParty, LegalCase } from "../src/workspaces/legalApi";
import type {
  CaseDocument,
  CaseDocumentGrant,
} from "../src/workspaces/legalDocumentsApi";
import type { CaseTask } from "../src/workspaces/legalTasksApi";

const workspace = {
  id: "p1200000-0000-4000-8000-000000000001",
  name: "Nile Counsel",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

const staffMember = {
  id: "mem-staff-1",
  workspace_id: workspace.id,
  user_id: "acc-staff-0000-4000-8000-000000000002",
  user_email: "associate@example.com",
  role: "receptionist" as const,
  status: "active" as const,
  branch_id: null,
  department_id: null,
  revoked_at: null,
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

const sampleCustomer = {
  id: "cust-0000-0000-4000-8000-000000000001",
  workspace_id: workspace.id,
  full_name: "Layla Hassan",
  email: "layla@example.com",
  phone: "+201001234567",
  preferred_locale: "en" as const,
  notes: "",
  is_active: true,
  version: 1,
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

function makeCase(overrides: Partial<LegalCase> = {}): LegalCase {
  return {
    id: overrides.id ?? "case0000-0000-4000-8000-000000000001",
    case_number: overrides.case_number ?? "CASE-2026-000001",
    title: "Acme v. Globex",
    case_type: "litigation",
    status: "open",
    summary: "Commercial contract dispute",
    branch_id: null,
    department_id: null,
    lead_account_id: null,
    opened_at: "2026-12-27T12:00:00Z",
    closed_at: null,
    version: 1,
    created_at: "2026-12-27T12:00:00Z",
    updated_at: "2026-12-27T12:00:00Z",
    ...overrides,
  };
}

function makeDocument(overrides: Partial<CaseDocument> = {}): CaseDocument {
  return {
    id: overrides.id ?? "doc00000-0000-4000-8000-000000000001",
    case_id: overrides.case_id ?? "case0000-0000-4000-8000-000000000001",
    title: "Signed Engagement Letter",
    filename: "engagement.pdf",
    content_type: "application/pdf",
    size_bytes: 128,
    sha256_digest:
      "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    visibility: "restricted",
    status: "active",
    uploaded_by_account_id: "acc-owner",
    version: 1,
    archived_at: null,
    created_at: "2026-12-27T12:20:00Z",
    updated_at: "2026-12-27T12:20:00Z",
    ...overrides,
  };
}

function makeTask(overrides: Partial<CaseTask> = {}): CaseTask {
  return {
    id: overrides.id ?? "task0000-0000-4000-8000-000000000001",
    case_id: overrides.case_id ?? "case0000-0000-4000-8000-000000000001",
    case_number: overrides.case_number ?? "CASE-2026-000001",
    title: "File response brief",
    description: "Submit signed response to court clerk",
    priority: "high",
    status: "todo",
    due_at: "2020-01-01T12:00:00Z",
    assignee_account_id: staffMember.user_id,
    completed_at: null,
    version: 1,
    created_at: "2026-12-27T12:30:00Z",
    updated_at: "2026-12-27T12:30:00Z",
    ...overrides,
  };
}

type LegalMockOptions = {
  legalEntitled?: boolean;
  cases?: LegalCase[];
  parties?: CaseParty[];
  documents?: CaseDocument[];
  grants?: CaseDocumentGrant[];
  tasks?: CaseTask[];
};

async function mockLegalApis(page: Page, options: LegalMockOptions = {}) {
  const state = {
    legalEntitled: options.legalEntitled ?? true,
    cases: (options.cases ?? []).map((item) => ({ ...item })),
    parties: (options.parties ?? []).map((item) => ({ ...item })),
    documents: (options.documents ?? []).map((item) => ({ ...item })),
    grants: (options.grants ?? []).map((item) => ({ ...item })),
    tasks: (options.tasks ?? []).map((item) => ({ ...item })),
    seq: 1,
    denyCasesAfterFirst: false,
    casesGetCount: 0,
    emptyBodyPosts: [] as Array<{
      path: string;
      body: string | null;
      contentType: string | null;
      ifMatch: string | null;
    }>,
    caseCreateKeys: [] as Array<string | null>,
    uploadHeaders: [] as Array<{
      contentType: string | null;
      idempotencyKey: string | null;
    }>,
    downloadCount: 0,
    overdueQueries: [] as string[],
  };

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname, searchParams } = url;
    const method = request.method();

    if (pathname === "/v1/identity/sessions/current") {
      return route.fulfill({
        json: {
          account: { email: "owner@example.com" },
          idle_expires_at: "2099-01-01T00:15:00Z",
          absolute_expires_at: "2099-01-01T08:00:00Z",
          server_time: "2099-01-01T00:00:00Z",
        },
      });
    }
    if (pathname === "/v1/identity/sessions/csrf") {
      return route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
    }
    if (pathname === "/v1/workspaces/owned") {
      return route.fulfill({ json: { workspace } });
    }
    if (pathname === "/v1/workspaces/current") {
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
        },
      });
    }
    if (pathname === "/v1/workspaces/accessible") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname === "/v1/workspace_plan_access") {
      return route.fulfill({
        json: {
          workspace_id: workspace.id,
          plan_tier: "pro",
          commercial_status: "active",
          commercial_notice: { en: "", ar: "" },
          version: "v1",
          limit_reached: false,
          upgrade_needed: false,
          modules: [
            {
              module_code: "legal",
              label: { en: "Legal Cases", ar: "القضايا القانونية" },
              is_enabled: state.legalEntitled,
              unit_limit: null,
              current_usage: null,
              remaining_units: null,
              usage_status: state.legalEntitled ? "unlimited" : "disabled",
              limit_reached: false,
              upgrade_needed: false,
            },
          ],
        },
      });
    }
    if (pathname === "/v1/memberships" && method === "GET") {
      return route.fulfill({
        json: { results: [staffMember], next: null, previous: null },
      });
    }
    if (pathname === "/v1/customers" && method === "GET") {
      return route.fulfill({
        json: { results: [sampleCustomer], next: null, previous: null },
      });
    }
    if (pathname === "/v1/branches" || pathname === "/v1/departments") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }

    // Cases endpoints
    if (pathname === "/v1/cases" && method === "GET") {
      state.casesGetCount += 1;
      if (!state.legalEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      if (state.denyCasesAfterFirst && state.casesGetCount > 1) {
        return route.fulfill({
          status: 403,
          json: { code: "permission_denied" },
        });
      }
      let items = [...state.cases];
      const st = searchParams.get("status");
      if (st) items = items.filter((row) => row.status === st);
      const ct = searchParams.get("case_type");
      if (ct) items = items.filter((row) => row.case_type === ct);
      return route.fulfill({ json: { items, next_cursor: null } });
    }
    if (pathname === "/v1/cases" && method === "POST") {
      state.caseCreateKeys.push(request.headers()["idempotency-key"] ?? null);
      const body = request.postDataJSON() as Partial<LegalCase>;
      const num = state.seq++;
      const created = makeCase({
        ...body,
        id: `case0000-0000-4000-8000-${String(100 + num).padStart(12, "0")}`,
        case_number: `CASE-2026-${String(num).padStart(6, "0")}`,
        status: "open",
        version: 1,
      });
      state.cases.unshift(created);
      return route.fulfill({
        status: 201,
        headers: { ETag: '"1"', Location: `/v1/cases/${created.id}` },
        json: created,
      });
    }

    const caseDetailMatch = pathname.match(/^\/v1\/cases\/([^/]+)$/);
    if (caseDetailMatch) {
      const caseId = decodeURIComponent(caseDetailMatch[1]);
      const idx = state.cases.findIndex((c) => c.id === caseId);
      if (idx === -1)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      if (method === "GET") {
        return route.fulfill({
          headers: { ETag: `"${state.cases[idx].version}"` },
          json: state.cases[idx],
        });
      }
      if (method === "PATCH") {
        const patch = request.postDataJSON() as Partial<LegalCase>;
        const updated: LegalCase = {
          ...state.cases[idx],
          ...patch,
          version: state.cases[idx].version + 1,
          updated_at: "2026-12-27T13:30:00Z",
        };
        state.cases[idx] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
    }

    const caseTransitionMatch = pathname.match(
      /^\/v1\/cases\/([^/]+)\/(start|hold|close|reopen|archive)$/,
    );
    if (caseTransitionMatch && method === "POST") {
      const caseId = decodeURIComponent(caseTransitionMatch[1]);
      const action = caseTransitionMatch[2];
      state.emptyBodyPosts.push({
        path: pathname,
        body: request.postData(),
        contentType: request.headers()["content-type"] ?? null,
        ifMatch: request.headers()["if-match"] ?? null,
      });
      const idx = state.cases.findIndex((c) => c.id === caseId);
      if (idx === -1)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      const current = state.cases[idx];
      const nextStatus: LegalCase["status"] =
        action === "start"
          ? "in_progress"
          : action === "hold"
            ? "on_hold"
            : action === "close"
              ? "closed"
              : action === "reopen"
                ? "open"
                : "archived";
      const updated: LegalCase = {
        ...current,
        status: nextStatus,
        closed_at: action === "close" ? "2026-12-27T14:00:00Z" : null,
        version: current.version + 1,
        updated_at: "2026-12-27T14:00:00Z",
      };
      state.cases[idx] = updated;
      return route.fulfill({
        headers: { ETag: `"${updated.version}"` },
        json: updated,
      });
    }

    // Parties endpoints
    const partiesMatch = pathname.match(
      /^\/v1\/cases\/([^/]+)\/parties(?:\/([^/]+))?$/,
    );
    if (partiesMatch) {
      const caseId = decodeURIComponent(partiesMatch[1]);
      const partyId = partiesMatch[2]
        ? decodeURIComponent(partiesMatch[2])
        : null;
      if (method === "GET" && !partyId) {
        return route.fulfill({
          json: {
            items: state.parties.filter((p) => p.case_id === caseId),
          },
        });
      }
      if (method === "POST" && !partyId) {
        const body = request.postDataJSON() as Partial<CaseParty>;
        const created: CaseParty = {
          id: `party-${state.seq++}`,
          case_id: caseId,
          party_role: body.party_role ?? "client",
          display_name: body.display_name ?? "",
          customer_id: body.customer_id ?? null,
          contact_email: body.contact_email ?? "",
          contact_phone: body.contact_phone ?? "",
          created_at: "2026-12-27T12:15:00Z",
          updated_at: "2026-12-27T12:15:00Z",
        };
        state.parties.push(created);
        return route.fulfill({ status: 201, json: created });
      }
      if (method === "DELETE" && partyId) {
        state.parties = state.parties.filter((p) => p.id !== partyId);
        return route.fulfill({ status: 204 });
      }
    }

    // Document grants endpoints
    const grantsMatch = pathname.match(
      /^\/v1\/cases\/([^/]+)\/documents\/([^/]+)\/grants(?:\/([^/]+))?$/,
    );
    if (grantsMatch) {
      const docId = decodeURIComponent(grantsMatch[2]);
      const grantId = grantsMatch[3]
        ? decodeURIComponent(grantsMatch[3])
        : null;
      if (method === "GET" && !grantId) {
        return route.fulfill({
          json: {
            items: state.grants.filter((g) => g.document_id === docId),
          },
        });
      }
      if (method === "POST" && !grantId) {
        const body = request.postDataJSON() as {
          account_id: string;
          permission: "read" | "manage";
        };
        const created: CaseDocumentGrant = {
          id: `grant-${state.seq++}`,
          document_id: docId,
          account_id: body.account_id,
          permission: body.permission,
          granted_by_account_id: "acc-owner",
          created_at: "2026-12-27T12:25:00Z",
        };
        state.grants.push(created);
        return route.fulfill({ status: 201, json: created });
      }
      if (method === "DELETE" && grantId) {
        state.grants = state.grants.filter((g) => g.id !== grantId);
        return route.fulfill({ status: 204 });
      }
    }

    // Document download & archive
    const docActionMatch = pathname.match(
      /^\/v1\/cases\/([^/]+)\/documents\/([^/]+)\/(download|archive)$/,
    );
    if (docActionMatch) {
      const docId = decodeURIComponent(docActionMatch[2]);
      const action = docActionMatch[3];
      const idx = state.documents.findIndex((d) => d.id === docId);
      if (idx === -1)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      if (action === "download" && method === "GET") {
        state.downloadCount += 1;
        return route.fulfill({
          status: 200,
          headers: {
            "Content-Type": state.documents[idx].content_type,
            "Content-Disposition": `attachment; filename="${state.documents[idx].filename}"`,
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
          },
          body: Buffer.from("%PDF-1.4\nsynthetic test pdf\n"),
        });
      }
      if (action === "archive" && method === "POST") {
        state.emptyBodyPosts.push({
          path: pathname,
          body: request.postData(),
          contentType: request.headers()["content-type"] ?? null,
          ifMatch: request.headers()["if-match"] ?? null,
        });
        const updated: CaseDocument = {
          ...state.documents[idx],
          status: "archived",
          archived_at: "2026-12-27T13:00:00Z",
          version: state.documents[idx].version + 1,
        };
        state.documents[idx] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
    }

    // Documents list / upload / detail
    const docsMatch = pathname.match(
      /^\/v1\/cases\/([^/]+)\/documents(?:\/([^/]+))?$/,
    );
    if (docsMatch) {
      const caseId = decodeURIComponent(docsMatch[1]);
      const docId = docsMatch[2] ? decodeURIComponent(docsMatch[2]) : null;
      if (method === "GET" && !docId) {
        let items = state.documents.filter((d) => d.case_id === caseId);
        const st = searchParams.get("status");
        if (st) items = items.filter((d) => d.status === st);
        return route.fulfill({ json: { items, next_cursor: null } });
      }
      if (method === "GET" && docId) {
        const doc = state.documents.find((d) => d.id === docId);
        if (!doc)
          return route.fulfill({ status: 404, json: { code: "not_found" } });
        return route.fulfill({
          headers: { ETag: `"${doc.version}"` },
          json: doc,
        });
      }
      if (method === "POST" && !docId) {
        state.uploadHeaders.push({
          contentType: request.headers()["content-type"] ?? null,
          idempotencyKey: request.headers()["idempotency-key"] ?? null,
        });
        const created = makeDocument({
          id: `doc00000-0000-4000-8000-${String(200 + state.seq++).padStart(12, "0")}`,
          case_id: caseId,
          title: "Signed NDA",
          filename: "nda.pdf",
          visibility: "restricted",
          status: "active",
          version: 1,
        });
        state.documents.unshift(created);
        return route.fulfill({
          status: 201,
          headers: { ETag: '"1"' },
          json: created,
        });
      }
    }

    // Tasks endpoints
    const caseTasksMatch = pathname.match(/^\/v1\/cases\/([^/]+)\/tasks$/);
    if (caseTasksMatch) {
      const caseId = decodeURIComponent(caseTasksMatch[1]);
      if (method === "GET") {
        let items = state.tasks.filter((t) => t.case_id === caseId);
        const st = searchParams.get("status");
        if (st) items = items.filter((t) => t.status === st);
        return route.fulfill({ json: { items, next_cursor: null } });
      }
      if (method === "POST") {
        const body = request.postDataJSON() as Partial<CaseTask>;
        const parent = state.cases.find((c) => c.id === caseId);
        const created = makeTask({
          id: `task0000-0000-4000-8000-${String(300 + state.seq++).padStart(12, "0")}`,
          case_id: caseId,
          case_number: parent?.case_number ?? "CASE-2026-000001",
          title: body.title ?? "Task",
          description: body.description ?? "",
          priority: body.priority ?? "normal",
          due_at: body.due_at ?? null,
          assignee_account_id: body.assignee_account_id ?? null,
          status: "todo",
          version: 1,
        });
        state.tasks.unshift(created);
        return route.fulfill({
          status: 201,
          headers: { ETag: '"1"' },
          json: created,
        });
      }
    }

    if (pathname === "/v1/case_tasks" && method === "GET") {
      const overdue = searchParams.get("overdue");
      if (overdue) state.overdueQueries.push(overdue);
      let items = [...state.tasks];
      const st = searchParams.get("status");
      if (st) items = items.filter((t) => t.status === st);
      if (overdue === "true") {
        items = items.filter(
          (t) =>
            (t.status === "todo" || t.status === "in_progress") &&
            t.due_at !== null &&
            Date.parse(t.due_at) < Date.now(),
        );
      }
      return route.fulfill({ json: { items, next_cursor: null } });
    }

    const taskActionMatch = pathname.match(
      /^\/v1\/case_tasks\/([^/]+)(?:\/(start|complete|cancel))?$/,
    );
    if (taskActionMatch) {
      const taskId = decodeURIComponent(taskActionMatch[1]);
      const action = taskActionMatch[2];
      const idx = state.tasks.findIndex((t) => t.id === taskId);
      if (idx === -1)
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      if (method === "GET" && !action) {
        return route.fulfill({
          headers: { ETag: `"${state.tasks[idx].version}"` },
          json: state.tasks[idx],
        });
      }
      if (method === "POST" && action) {
        state.emptyBodyPosts.push({
          path: pathname,
          body: request.postData(),
          contentType: request.headers()["content-type"] ?? null,
          ifMatch: request.headers()["if-match"] ?? null,
        });
        const nextStatus: CaseTask["status"] =
          action === "start"
            ? "in_progress"
            : action === "complete"
              ? "completed"
              : "cancelled";
        const updated: CaseTask = {
          ...state.tasks[idx],
          status: nextStatus,
          completed_at: action === "complete" ? "2026-12-27T15:00:00Z" : null,
          version: state.tasks[idx].version + 1,
        };
        state.tasks[idx] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
    }

    if (pathname === "/v1/api_credentials" && method === "GET") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }

    return route.fulfill({
      json: { results: [], items: [], next: null, previous: null },
    });
  });

  return state;
}

test("cases lifecycle, parties, empty-body transition POSTs, and 1280px EN LTR layout", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const state = await mockLegalApis(page);
  await page.goto("/account/workspace");

  const casesSection = page.locator(".workspace-cases");
  await expect(casesSection).toBeVisible();

  // Create case
  await casesSection.getByLabel("Case Title").fill("Acme v. Globex");
  await casesSection.getByLabel("Summary").fill("Breach of contract");
  await casesSection.getByRole("button", { name: "Create case" }).click();

  await expect(
    casesSection.getByText("Case created: CASE-2026-000001"),
  ).toBeVisible();
  expect(state.caseCreateKeys[0]).toBeTruthy();

  // Add party with optional customer link
  await casesSection.getByLabel("Display Name").fill("Layla Hassan");
  await casesSection
    .getByLabel("Linked Customer (Optional)")
    .selectOption(sampleCustomer.id);
  await casesSection.getByRole("button", { name: "Add party" }).click();
  await expect(casesSection.getByText("Party added.")).toBeVisible();

  // Remove party via <dialog>
  await casesSection.getByRole("button", { name: "Remove" }).click();
  const removeDialog = casesSection.locator("dialog[open]");
  await expect(removeDialog).toBeVisible();
  await removeDialog.getByRole("button", { name: "Confirm" }).click();
  await expect(casesSection.getByText("Party removed.")).toBeVisible();

  // Case transitions: start -> close (dialog) -> archive (dialog)
  await casesSection.getByRole("button", { name: "Start" }).first().click();
  await expect(casesSection.getByText("Case status updated.")).toBeVisible();

  await casesSection
    .getByRole("button", { name: "Close case" })
    .first()
    .click();
  await casesSection
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(
    casesSection
      .locator(".legal-badge")
      .getByText("Closed", { exact: true })
      .first(),
  ).toBeVisible();

  await casesSection.getByRole("button", { name: "Archive" }).first().click();
  await casesSection
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(
    casesSection.getByText(
      "This case is archived. Editing, transitions, and party changes are locked.",
    ),
  ).toBeVisible();

  // Assert ALL transition POSTs sent empty body and NO Content-Type header
  expect(state.emptyBodyPosts.length).toBeGreaterThanOrEqual(3);
  for (const post of state.emptyBodyPosts) {
    expect(post.body).toBeNull();
    expect(post.contentType).toBeNull();
    expect(post.ifMatch).toMatch(/^"\d+"$/);
  }

  // Zero horizontal overflow at 1280px EN LTR
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});

test("multipart document upload, grants grant/revoke, download revoke, archive dialog", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const initialCase = makeCase();
  const state = await mockLegalApis(page, { cases: [initialCase] });

  await page.addInitScript(() => {
    const win = window as unknown as {
      __revokedUrls: string[];
      __origRevoke: typeof URL.revokeObjectURL;
    };
    win.__revokedUrls = [];
    win.__origRevoke = URL.revokeObjectURL.bind(URL);
    URL.revokeObjectURL = (url: string) => {
      win.__revokedUrls.push(url);
      win.__origRevoke(url);
    };
  });

  await page.goto("/account/workspace");
  const casesSection = page.locator(".workspace-cases");
  await casesSection.getByRole("button", { name: "Open case" }).click();
  await casesSection.getByRole("tab", { name: "Documents" }).click();

  const docsSection = casesSection.locator(".workspace-case-documents");
  await expect(docsSection).toBeVisible();

  // Client-side invalid extension rejection
  await docsSection.locator('input[type="file"]').setInputFiles({
    name: "script.html",
    mimeType: "text/html",
    buffer: Buffer.from("<script>alert(1)</script>"),
  });
  await expect(
    docsSection.getByText(
      "Unsupported file type. Allowed: PDF, TXT, PNG, JPG, DOCX.",
    ),
  ).toBeVisible();

  // Valid multipart PDF upload (NO manual Content-Type header)
  await docsSection.getByLabel("Document Title").fill("Signed NDA");
  await docsSection.locator('input[type="file"]').setInputFiles({
    name: "nda.pdf",
    mimeType: "application/pdf",
    buffer: Buffer.from("%PDF-1.4\nhello world\n"),
  });
  await docsSection.getByRole("button", { name: "Upload document" }).click();
  await expect(
    docsSection.getByText("Document uploaded privately."),
  ).toBeVisible();
  expect(state.uploadHeaders[0]?.contentType).toContain(
    "multipart/form-data; boundary=",
  );

  // Restricted grant / revoke dialog
  await docsSection.getByRole("button", { name: "Manage access" }).click();
  const grantsDialog = docsSection.locator("dialog[open]");
  await expect(grantsDialog).toBeVisible();
  await grantsDialog
    .getByLabel("Staff Account")
    .selectOption(staffMember.user_id);
  await grantsDialog.getByRole("button", { name: "Grant access" }).click();
  await expect(docsSection.getByText("Access grant added.")).toBeVisible();
  await grantsDialog.getByRole("button", { name: "Revoke" }).click();
  await expect(
    docsSection.getByText("Access grant revoked immediately."),
  ).toBeVisible();
  await grantsDialog.getByRole("button", { name: "Close" }).click();

  // Authorized download revokes object URL immediately
  await docsSection.getByRole("button", { name: "Download" }).click();
  await expect(docsSection.getByText("Download started.")).toBeVisible();
  expect(state.downloadCount).toBe(1);
  const revokedCount = await page.evaluate(
    () =>
      (window as unknown as { __revokedUrls: string[] }).__revokedUrls.length,
  );
  expect(revokedCount).toBe(1);

  // Archive document via <dialog> with empty POST
  await docsSection.getByRole("button", { name: "Archive" }).click();
  await docsSection
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(docsSection.getByText("Document archived.")).toBeVisible();

  const archivePost = state.emptyBodyPosts.find((p) =>
    p.path.endsWith("/archive"),
  );
  expect(archivePost).toBeDefined();
  expect(archivePost?.body).toBeNull();
  expect(archivePost?.contentType).toBeNull();
});

test("tasks create, deadline queue overdue filter, and start/complete/cancel empty POSTs", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  const initialCase = makeCase();
  const state = await mockLegalApis(page, {
    cases: [initialCase],
    tasks: [makeTask({ status: "todo" })],
  });
  await page.goto("/account/workspace");

  // Workspace deadline queue overdue filter
  const queueSection = page.locator("section.workspace-case-tasks").first();
  await expect(queueSection).toBeVisible();
  await queueSection.getByLabel("Overdue only").check();
  await expect.poll(() => state.overdueQueries.includes("true")).toBe(true);
  await expect(queueSection.getByText("File response brief")).toBeVisible();

  // Start -> Complete via <dialog>
  await queueSection.getByRole("button", { name: "Start" }).click();
  await queueSection
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(queueSection.getByText("Task status updated.")).toBeVisible();

  await queueSection.getByRole("button", { name: "Complete" }).click();
  await queueSection
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(queueSection.getByText("Task status updated.")).toBeVisible();
  await queueSection.getByLabel("Overdue only").uncheck();
  await expect(
    queueSection
      .locator(".legal-badge")
      .getByText("Completed", { exact: true }),
  ).toBeVisible();

  // Create a second task inside the selected case and cancel it
  const casesSection = page.locator(".workspace-cases");
  await casesSection.getByRole("button", { name: "Open case" }).click();
  await casesSection.getByRole("tab", { name: "Tasks" }).click();
  const caseTasks = casesSection.locator(".workspace-case-tasks");
  await caseTasks.getByLabel("Task Title").fill("Prepare witness packet");
  await caseTasks.getByRole("button", { name: "Create task" }).click();
  await expect(caseTasks.getByText("Task created.")).toBeVisible();

  await caseTasks.getByRole("button", { name: "Cancel task" }).first().click();
  await caseTasks
    .locator("dialog[open]")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(
    caseTasks.locator(".legal-badge").getByText("Cancelled", { exact: true }),
  ).toBeVisible();

  // Verify empty POST body + NO Content-Type on all task transitions
  const taskPosts = state.emptyBodyPosts.filter((p) =>
    p.path.startsWith("/v1/case_tasks/"),
  );
  expect(taskPosts.length).toBe(3);
  for (const post of taskPosts) {
    expect(post.body).toBeNull();
    expect(post.contentType).toBeNull();
    expect(post.ifMatch).toMatch(/^"\d+"$/);
  }
});

test("entitlement disabled notice and authority-loss concealment", async ({
  page,
}) => {
  await mockLegalApis(page, { legalEntitled: false });
  await page.goto("/account/workspace");
  await expect(
    page.getByText("The Legal module is not enabled for this workspace."),
  ).toBeVisible();

  // Now verify authority-loss concealment on 403 permission_denied
  const state = await mockLegalApis(page, {
    legalEntitled: true,
    cases: [makeCase()],
  });
  state.denyCasesAfterFirst = true;
  await page.goto("/account/workspace");
  await expect(page.getByText("Acme v. Globex")).toBeVisible();
  await page.getByRole("button", { name: "Reload cases" }).click();
  await expect(page.getByText("Acme v. Globex")).toHaveCount(0);
});

test("AR RTL mobile 320px layout has zero horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await mockLegalApis(page, {
    cases: [makeCase()],
    documents: [makeDocument()],
    tasks: [makeTask()],
  });
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "العربية" }).click();

  await expect(
    page.getByRole("heading", { name: "القضايا القانونية والأطراف" }),
  ).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "قائمة المواعيد النهائية القانونية" }),
  ).toBeVisible();

  const casesSection = page.locator(".workspace-cases");
  await casesSection.getByRole("button", { name: "فتح القضية" }).click();
  await casesSection.getByRole("tab", { name: "المستندات" }).click();

  const overflowAr = await page.evaluate(
    () =>
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth,
  );
  expect(overflowAr).toBe(false);
});
