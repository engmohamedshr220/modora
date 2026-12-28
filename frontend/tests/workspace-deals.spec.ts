import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

type Lead = {
  id: string;
  workspace_id: string;
  branch_id: string | null;
  department_id: string | null;
  full_name: string;
  email: string | null;
  phone: string | null;
  source: "manual" | "referral" | "website" | "social" | "phone" | "other";
  notes: string | null;
  assignee_membership_id: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

async function setupFixture(
  page: Page,
  initial: Lead[] = [],
  role?: "provider",
  entitlementDisabled = false,
) {
  const leads = new Map(initial.map((lead) => [lead.id, { ...lead }]));
  let nextId = 1;
  let forceStale = false;
  let lastListQuery = "";
  let delayedMutation: {
    method: string;
    path: string;
    started: () => void;
    gate: Promise<void>;
  } | null = null;

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname } = url;
    const method = request.method();
    if (
      delayedMutation &&
      delayedMutation.method === method &&
      delayedMutation.path === pathname
    ) {
      const pending = delayedMutation;
      pending.started();
      await pending.gate;
      if (delayedMutation === pending) delayedMutation = null;
    }

    if (pathname === "/v1/identity/sessions/current") {
      await route.fulfill({ json: session });
      return;
    }
    if (pathname === "/v1/identity/sessions/csrf") {
      await route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
      return;
    }
    if (pathname === "/v1/workspaces/owned") {
      await route.fulfill({ json: { workspace } });
      return;
    }
    if (pathname === "/v1/workspaces/accessible") {
      await route.fulfill({
        json: {
          results: role
            ? [
                {
                  workspace,
                  membership: {
                    id: "membership-provider",
                    role,
                    branch_id: null,
                    department_id: null,
                    status: "active",
                  },
                },
              ]
            : [],
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/workspaces/current") {
      await route.fulfill({
        json: workspace,
        headers: { ETag: '"workspace-v1"' },
      });
      return;
    }
    if (pathname === "/v1/workspace_plan_access") {
      await route.fulfill({
        json: {
          workspace_id: workspace.id,
          plan_tier: "starter",
          commercial_status: "active",
          commercial_notice: { en: "", ar: "" },
          version: "v1",
          limit_reached: false,
          upgrade_needed: false,
          modules: [
            {
              module_code: "crm",
              label: { en: "CRM", ar: "إدارة العملاء" },
              is_enabled: true,
              unit_limit: null,
              current_usage: null,
              remaining_units: null,
              usage_status: "unlimited",
              limit_reached: false,
              upgrade_needed: false,
            },
          ],
        },
        headers: { ETag: '"plan-v1"' },
      });
      return;
    }
    if (pathname === "/v1/leads" && method === "GET") {
      lastListQuery = url.search;
      if (entitlementDisabled) {
        await route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
        return;
      }
      await route.fulfill({
        json: {
          results: Array.from(leads.values()),
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/leads" && method === "POST") {
      const input = request.postDataJSON() as Record<string, unknown>;
      const created: Lead = {
        id: `lead-${nextId++}`,
        workspace_id: workspace.id,
        branch_id: (input.branch_id as string | null) ?? null,
        department_id: (input.department_id as string | null) ?? null,
        full_name: input.full_name as string,
        email: (input.email as string | null) ?? null,
        phone: (input.phone as string | null) ?? null,
        source: (input.source as Lead["source"]) ?? "manual",
        notes: (input.notes as string | null) ?? null,
        assignee_membership_id:
          (input.assignee_membership_id as string | null) ?? null,
        version: 1,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:00:00Z",
      };
      leads.set(created.id, created);
      await route.fulfill({
        status: 201,
        json: {
          id: created.id,
          workspace_id: workspace.id,
          version: 1,
          created_at: created.created_at,
          updated_at: created.updated_at,
        },
        headers: { ETag: '"v1"', Location: `/v1/leads/${created.id}` },
      });
      return;
    }
    if (pathname.startsWith("/v1/leads/")) {
      const id = pathname.split("/").at(-1) ?? "";
      const lead = leads.get(id);
      if (!lead) {
        await route.fulfill({ status: 404, json: { code: "not_found" } });
        return;
      }
      if (method === "GET") {
        await route.fulfill({
          json: lead,
          headers: { ETag: `"v${lead.version}"` },
        });
        return;
      }
      if (method === "PATCH") {
        if (forceStale) {
          forceStale = false;
          lead.full_name = "Updated elsewhere";
          lead.version += 1;
          leads.set(id, lead);
          await route.fulfill({
            status: 412,
            json: { code: "precondition_failed" },
          });
          return;
        }
        const input = request.postDataJSON() as Partial<Lead>;
        Object.assign(lead, input, {
          email: input.email ?? null,
          phone: input.phone ?? null,
          assignee_membership_id: input.assignee_membership_id ?? null,
          version: lead.version + 1,
          updated_at: "2026-12-27T10:05:00Z",
        });
        leads.set(id, lead);
        await route.fulfill({
          json: lead,
          headers: { ETag: `"v${lead.version}"` },
        });
        return;
      }
    }
    if (pathname === "/v1/lead_assignees") {
      const branchId = url.searchParams.get("branch_id");
      const departmentId = url.searchParams.get("department_id");
      const visible = url.searchParams.has("visible");
      const results = visible
        ? url.searchParams.has("cursor")
          ? [{ id: "membership-branch-2", label: "south@example.com" }]
          : [{ id: "membership-branch-1", label: "north@example.com" }]
        : branchId === "branch-2"
          ? [{ id: "membership-branch-2", label: "south@example.com" }]
          : departmentId === "department-1"
            ? [
                { id: "membership-branch-1", label: "north@example.com" },
                { id: "membership-department-1", label: "sales@example.com" },
              ]
            : [{ id: "membership-branch-1", label: "north@example.com" }];
      await route.fulfill({
        json: {
          results,
          next:
            visible && !url.searchParams.has("cursor")
              ? "/v1/lead_assignees?limit=100&visible=1&cursor=next-page"
              : null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/branches" || pathname === "/v1/departments") {
      await route.fulfill({
        json: {
          results:
            pathname === "/v1/branches"
              ? [
                  { id: "branch-1", name: { en: "North", ar: "الشمال" } },
                  { id: "branch-2", name: { en: "South", ar: "الجنوب" } },
                ]
              : [{ id: "department-1", name: { en: "Sales", ar: "المبيعات" } }],
          next: null,
          previous: null,
        },
      });
      return;
    }
    if (pathname === "/v1/customer_identity_policy") {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }
    await route.fulfill({
      json: { results: [], next: null, previous: null },
    });
  });

  return {
    delayMutation(method: string, path: string) {
      let started!: () => void;
      let release!: () => void;
      const startedPromise = new Promise<void>((resolve) => {
        started = resolve;
      });
      const gate = new Promise<void>((resolve) => {
        release = resolve;
      });
      delayedMutation = { method, path, started, gate };
      return { started: startedPromise, release };
    },
    lastListQuery() {
      return lastListQuery;
    },
    externalUpdate(id: string) {
      forceStale = true;
      return id;
    },
  };
}

async function expectNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => {
    const doc = document.documentElement;
    return doc.scrollWidth > doc.clientWidth;
  });
  expect(overflow).toBe(false);
}

test("converts a lead and moves its deal with revision and idempotency headers", async ({
  page,
}) => {
  const lead: Lead = {
    id: "11111111-1111-4111-8111-111111111111",
    workspace_id: workspace.id,
    branch_id: null,
    department_id: null,
    full_name: "Mona",
    email: null,
    phone: null,
    source: "manual",
    notes: null,
    assignee_membership_id: null,
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  };
  await setupFixture(page, [lead]);
  let created = false;
  let stage = "qualified";
  let version = 1;
  const id = "22222222-2222-4222-8222-222222222222";
  const stages = [
    {
      code: "qualified",
      label_en: "Qualified",
      label_ar: "مؤهل",
      kind: "open",
      state: "active",
      position: 0,
    },
    {
      code: "proposal",
      label_en: "Proposal",
      label_ar: "عرض",
      kind: "open",
      state: "active",
      position: 1,
    },
    {
      code: "won",
      label_en: "Won",
      label_ar: "فوز",
      kind: "won",
      state: "active",
      position: null,
    },
    {
      code: "lost",
      label_en: "Lost",
      label_ar: "خسارة",
      kind: "lost",
      state: "active",
      position: null,
    },
  ];
  const deal = () => ({
    id,
    workspace_id: workspace.id,
    lead_id: lead.id,
    branch_id: null,
    department_id: null,
    assignee_membership_id: null,
    title: "Consultation",
    stage_code: stage,
    version,
    created_at: lead.created_at,
    updated_at: lead.updated_at,
  });
  await page.route("**/v1/**", async (route) => {
    const req = route.request();
    const path = new URL(req.url()).pathname;
    if (path === "/v1/pipeline")
      return route.fulfill({
        json: { version: 0, stages },
        headers: { ETag: '"v0"' },
      });
    if (path === "/v1/deals")
      return route.fulfill({
        json: { results: created ? [deal()] : [], next: null, previous: null },
      });
    if (path === `/v1/leads/${lead.id}` && req.method() === "GET")
      return route.fulfill({
        json: lead,
        headers: {
          ETag: '"v1"',
          ...(created ? { Link: `</v1/deals/${id}>; rel="related"` } : {}),
        },
      });
    if (path === `/v1/leads/${lead.id}/deal`) {
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      created = true;
      return route.fulfill({
        status: 201,
        json: { id },
        headers: { ETag: '"v1"' },
      });
    }
    if (path === `/v1/deals/${id}/activity`)
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    if (path === `/v1/deals/${id}/stage`) {
      expect(req.headers()["if-match"]).toBe('"v1"');
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      stage = req.postDataJSON().stage_code;
      version++;
      return route.fulfill({
        json: { id, version, stage_code: stage, updated_at: lead.updated_at },
        headers: { ETag: '"v2"' },
      });
    }
    if (path === `/v1/deals/${id}`)
      return route.fulfill({
        json: deal(),
        headers: { ETag: `"v${version}"` },
      });
    return route.fallback();
  });
  await page.setViewportSize({ width: 320, height: 900 });
  await page.goto("/account/workspace");
  const leads = page.getByRole("region", { name: "Leads" });
  await leads.getByRole("button", { name: "Open" }).click();
  await leads.getByLabel("Deal title").fill("Consultation");
  await leads.getByRole("button", { name: "Create deal" }).click();
  await leads.getByRole("button", { name: "Open related deal" }).click();
  const deals = page.getByRole("region", { name: "Deals" });
  await expect(
    deals.getByRole("heading", { name: "Consultation" }),
  ).toBeVisible();
  await deals.getByLabel("Move deal").selectOption("proposal");
  await deals.getByRole("button", { name: "Move deal" }).click();
  await expect(deals.getByText("Stage: Proposal")).toBeVisible();
  await deals.getByRole("button", { name: "Configure pipeline" }).click();
  const stageLabel = deals
    .locator("fieldset")
    .first()
    .getByLabel("English label");
  await stageLabel.fill("Draft survives board refresh");
  await deals
    .locator(".workspace-leads-heading")
    .getByRole("combobox")
    .selectOption("proposal");
  await expect(stageLabel).toHaveValue("Draft survives board refresh");
  await deals.getByRole("button", { name: "Add stage" }).click();
  const newCode = deals.locator("fieldset").last().getByLabel("Stage code");
  await newCode.fill("qualified-extra");
  await expect(newCode).toBeEnabled();
  await expect(newCode).toHaveValue("qualified-extra");
  await expectNoHorizontalOverflow(page);
});

test("creates a deal follow-up with workspace-local time in English and Arabic", async ({
  page,
}) => {
  page.on("pageerror", (error) => console.error("follow-up page error", error));
  await setupFixture(page);
  const dealId = "22222222-2222-4222-8222-222222222222";
  const leadId = "11111111-1111-4111-8111-111111111111";
  const membershipId = "33333333-3333-4333-8333-333333333333";
  const deal = {
    id: dealId,
    workspace_id: workspace.id,
    lead_id: leadId,
    branch_id: null,
    department_id: null,
    assignee_membership_id: null,
    title: "Proposal review",
    stage_code: "qualified",
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
  };
  const stages = [
    {
      code: "qualified",
      label_en: "Qualified",
      label_ar: "مؤهل",
      kind: "open",
      state: "active",
      position: 0,
    },
  ];
  let posted: Record<string, unknown> | null = null;
  let created = false;
  let createAttempts = 0;
  let followUpVersion = 1;
  let followUpTitle = "Call about proposal";
  let followUpStatus = "open";
  let lastFollowUpPatch: Record<string, unknown> | null = null;
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === "/v1/pipeline")
      return route.fulfill({
        json: { version: 1, stages },
        headers: { ETag: '"v1"' },
      });
    if (path === "/v1/deals")
      return route.fulfill({
        json: { results: [deal], next: null, previous: null },
      });
    if (path === `/v1/deals/${dealId}`)
      return route.fulfill({
        json: deal,
        headers: { ETag: '"v1"' },
      });
    if (path === `/v1/deals/${dealId}/activity`)
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    if (path === `/v1/deals/${dealId}/follow_ups` && request.method() === "GET")
      return route.fulfill({
        json: {
          results: created
            ? [
                {
                  id: "44444444-4444-4444-8444-444444444444",
                  workspace_id: workspace.id,
                  deal_id: dealId,
                  title: followUpTitle,
                  assignee_membership_id: membershipId,
                  assignee_label: "sales@example.com",
                  assignee_available: true,
                  due_at: "2027-01-11T07:30:00Z",
                  workspace_time_zone: workspace.time_zone,
                  status: "open",
                  is_overdue: false,
                  version: 1,
                  created_at: "2026-12-27T10:00:00Z",
                  updated_at: "2026-12-27T10:00:00Z",
                  resolved_at: null,
                },
              ]
            : [],
          next: null,
          previous: null,
        },
      });
    if (path === `/v1/deals/${dealId}/follow_up_assignees`)
      return route.fulfill({
        json: {
          results: [{ id: membershipId, label: "sales@example.com" }],
          next: null,
          previous: null,
        },
      });
    if (
      path === `/v1/deals/${dealId}/follow_ups` &&
      request.method() === "POST"
    ) {
      createAttempts += 1;
      posted = request.postDataJSON() as Record<string, unknown>;
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      expect(request.headers()["modora-workspace"]).toBe(workspace.id);
      if (createAttempts === 1)
        return route.fulfill({
          status: 422,
          json: { code: "ambiguous_local_time", allowed_offsets: [120, 180] },
        });
      created = true;
      followUpTitle = String(posted.title);
      return route.fulfill({
        status: 201,
        json: {
          id: "44444444-4444-4444-8444-444444444444",
          workspace_id: workspace.id,
          deal_id: dealId,
          title: posted.title,
          assignee_membership_id: membershipId,
          assignee_label: "sales@example.com",
          assignee_available: true,
          due_at: "2027-01-11T07:30:00Z",
          workspace_time_zone: workspace.time_zone,
          status: "open",
          is_overdue: false,
          version: 1,
          created_at: "2026-12-27T10:00:00Z",
          updated_at: "2026-12-27T10:00:00Z",
          resolved_at: null,
        },
        headers: { ETag: '"v1"' },
      });
    }
    if (
      path === "/v1/follow_ups/44444444-4444-4444-8444-444444444444" &&
      request.method() === "GET"
    )
      return route.fulfill({
        json: {
          id: "44444444-4444-4444-8444-444444444444",
          workspace_id: workspace.id,
          deal_id: dealId,
          title: followUpTitle,
          assignee_membership_id: membershipId,
          assignee_label: "sales@example.com",
          assignee_available: true,
          due_at: "2027-01-11T07:30:00Z",
          workspace_time_zone: workspace.time_zone,
          status: followUpStatus,
          is_overdue: false,
          version: followUpVersion,
          created_at: "2026-12-27T10:00:00Z",
          updated_at: "2026-12-27T10:00:00Z",
          resolved_at:
            followUpStatus === "open" ? null : "2026-12-27T10:00:00Z",
        },
        headers: { ETag: `"v${followUpVersion}"` },
      });
    if (
      path === "/v1/follow_ups/44444444-4444-4444-8444-444444444444" &&
      request.method() === "PATCH"
    ) {
      expect(request.headers()["if-match"]).toBe(`"v${followUpVersion}"`);
      expect(request.headers()["idempotency-key"]).toBeTruthy();
      const input = request.postDataJSON() as Record<string, unknown>;
      lastFollowUpPatch = input;
      followUpTitle = (input.title as string | undefined) ?? followUpTitle;
      followUpStatus = (input.status as string | undefined) ?? followUpStatus;
      followUpVersion += 1;
      return route.fulfill({
        json: {
          id: "44444444-4444-4444-8444-444444444444",
          workspace_id: workspace.id,
          deal_id: dealId,
          title: followUpTitle,
          assignee_membership_id: membershipId,
          assignee_label: "sales@example.com",
          assignee_available: true,
          due_at: "2027-01-11T07:30:00Z",
          workspace_time_zone: workspace.time_zone,
          status: followUpStatus,
          is_overdue: false,
          version: followUpVersion,
          created_at: "2026-12-27T10:00:00Z",
          updated_at: "2026-12-27T10:05:00Z",
          resolved_at:
            followUpStatus === "open" ? null : "2026-12-27T10:05:00Z",
        },
        headers: { ETag: `"v${followUpVersion}"` },
      });
    }
    return route.fallback();
  });
  await page.goto("/account/workspace");
  const deals = page.getByRole("region", { name: "Deals" });
  await deals.getByRole("button", { name: "Open" }).click();
  const followUps = deals.getByRole("region", { name: "Sales follow-ups" });
  await followUps.getByLabel("Action").fill("Call about proposal");
  const assigneeSelect = followUps.getByLabel("Assigned to");
  await assigneeSelect.focus();
  await assigneeSelect.press("End");
  await assigneeSelect.press("Enter");
  await expect(assigneeSelect).toHaveValue(membershipId);
  await followUps.getByLabel("Due in workspace time").fill("2027-01-11T09:30");
  await followUps.getByRole("button", { name: "Add follow-up" }).click();
  await expect(
    followUps.getByRole("alert").getByText("This time occurs twice."),
  ).toBeVisible();
  await followUps.getByLabel("Choose the matching offset").selectOption("120");
  await followUps.getByRole("button", { name: "Add follow-up" }).click();
  await expect(followUps.getByText("Call about proposal")).toBeVisible();
  expect(posted).toMatchObject({
    title: "Call about proposal",
    assignee_membership_id: membershipId,
    due_local: "2027-01-11T09:30",
    time_zone: "Africa/Cairo",
    utc_offset_minutes: 120,
  });
  await followUps.getByRole("button", { name: /Call about proposal/ }).click();
  const followUpDialog = followUps.getByRole("dialog", {
    name: "Follow-up details",
  });
  await followUpDialog.getByLabel("Action").fill("Call after proposal review");
  await followUpDialog.getByRole("button", { name: "Save changes" }).focus();
  await page.keyboard.press("Enter");
  await expect
    .poll(() => lastFollowUpPatch)
    .toEqual({
      title: "Call after proposal review",
    });
  await expect(
    followUpDialog.getByRole("heading", { name: "Call after proposal review" }),
  ).toBeVisible();
  await followUpDialog.getByRole("button", { name: "Complete" }).focus();
  await page.keyboard.press("Enter");
  await expect(followUpDialog.getByText(/Status: Completed/)).toBeVisible();

  await page.getByRole("button", { name: "العربية", exact: true }).click();
  const arabicDeals = page.getByRole("region", { name: "الصفقات" });
  await arabicDeals.getByRole("button", { name: "فتح الصفقة" }).click();
  const arabicFollowUps = arabicDeals.getByRole("region", {
    name: "متابعات المبيعات",
  });
  await expect(arabicFollowUps.getByLabel("المهمة")).toBeVisible();
  await expect(
    arabicFollowUps.getByLabel("موعد الاستحقاق بتوقيت مساحة العمل"),
  ).toBeVisible();
  await arabicFollowUps.getByLabel("المهمة").fill("مراجعة تجديد العقد");
  const arabicAssignee = arabicFollowUps.getByLabel("المسؤول");
  await arabicAssignee.focus();
  await arabicAssignee.press("End");
  await arabicAssignee.press("Enter");
  await expect(arabicAssignee).toHaveValue(membershipId);
  await arabicFollowUps
    .getByLabel("موعد الاستحقاق بتوقيت مساحة العمل")
    .fill("2027-01-11T09:30");
  const arabicCreate = arabicFollowUps.getByRole("button", {
    name: "إضافة متابعة",
  });
  const arabicCreateResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === `/v1/deals/${dealId}/follow_ups` &&
      response.request().method() === "POST",
  );
  await arabicCreate.focus();
  await page.keyboard.press("Enter");
  expect((await arabicCreateResponse).status()).toBe(201);
  await expect(arabicFollowUps.getByText("مراجعة تجديد العقد")).toBeVisible();
  await page.setViewportSize({ width: 320, height: 900 });
  await expectNoHorizontalOverflow(page);
});

for (const scenario of [
  { locale: "ar", width: 320 },
  { locale: "ar", width: 1280 },
  { locale: "en", width: 320 },
  { locale: "en", width: 1280 },
] as const) {
  test(`provider pages and completes an assigned follow-up with keyboard (${scenario.locale}, ${scenario.width}px)`, async ({
    page,
  }) => {
    await setupFixture(page, [], "provider");
    let completed = false;
    await page.route("**/v1/follow_ups**", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const id = "55555555-5555-4555-8555-555555555555";
      const row = (rowId: string, title: string, status = "open") => ({
        id: rowId,
        workspace_id: workspace.id,
        deal_id: "66666666-6666-4666-8666-666666666666",
        title,
        assignee_membership_id: "membership-provider",
        assignee_label: "provider@example.com",
        assignee_available: true,
        due_at: "2027-01-11T07:30:00Z",
        workspace_time_zone: workspace.time_zone,
        status,
        is_overdue: false,
        version: status === "open" ? 1 : 2,
        created_at: "2026-12-27T10:00:00Z",
        updated_at: "2026-12-27T10:05:00Z",
        resolved_at: status === "open" ? null : "2026-12-27T10:05:00Z",
      });
      if (url.pathname === "/v1/follow_ups" && request.method() === "GET") {
        const cursor = url.searchParams.get("cursor");
        return route.fulfill({
          json: {
            results:
              url.searchParams.get("status") === "open"
                ? completed
                  ? [
                      row(
                        "77777777-7777-4777-8777-777777777777",
                        "Next provider task",
                      ),
                    ]
                  : cursor
                    ? [
                        row(
                          "77777777-7777-4777-8777-777777777777",
                          "Next provider task",
                        ),
                      ]
                    : [row(id, "Provider assigned task")]
                : [],
            next:
              !cursor && !completed
                ? `${new URL(request.url()).origin}/v1/follow_ups?status=open&cursor=page-2`
                : null,
            previous: null,
          },
        });
      }
      if (url.pathname === `/v1/follow_ups/${id}` && request.method() === "GET")
        return route.fulfill({
          json: row(id, "Provider assigned task"),
          headers: { ETag: '"v1"' },
        });
      if (
        url.pathname === `/v1/follow_ups/${id}` &&
        request.method() === "PATCH"
      ) {
        completed = true;
        return route.fulfill({
          json: row(id, "Provider assigned task", "completed"),
          headers: { ETag: '"v2"' },
        });
      }
      return route.fallback();
    });
    await page.setViewportSize({ width: scenario.width, height: 900 });
    await page.goto("/account/workspace");
    if (scenario.locale === "ar")
      await page.getByRole("button", { name: "العربية", exact: true }).click();
    const queue = page.getByRole("region", {
      name: scenario.locale === "ar" ? "متابعات المبيعات" : "Sales follow-ups",
    });
    await expect(queue.getByText("Provider assigned task")).toBeVisible();
    const more = queue.getByRole("button", {
      name:
        scenario.locale === "ar"
          ? "تحميل مزيد من المتابعات"
          : "Load more follow-ups",
    });
    await more.focus();
    await page.keyboard.press("Enter");
    await expect(queue.getByText("Next provider task")).toBeVisible();
    const task = queue.getByRole("button", { name: /Provider assigned task/ });
    await task.focus();
    await page.keyboard.press("Enter");
    const detail = queue.getByRole("dialog", {
      name: scenario.locale === "ar" ? "تفاصيل المتابعة" : "Follow-up details",
    });
    const completeLabel = scenario.locale === "ar" ? "إكمال" : "Complete";
    await expect(
      detail.getByRole("button", { name: completeLabel }),
    ).toBeVisible();
    const completedResponse = page.waitForResponse(
      (response) =>
        new URL(response.url()).pathname ===
          "/v1/follow_ups/55555555-5555-4555-8555-555555555555" &&
        response.request().method() === "PATCH",
    );
    await detail.getByRole("button", { name: completeLabel }).focus();
    await page.keyboard.press("Enter");
    const completedResult = await completedResponse;
    const completedBody = (await completedResult.json()) as {
      resolved_at: string | null;
    };
    expect(completedBody.resolved_at).toBeTruthy();
    await expect(detail).toContainText(
      scenario.locale === "ar" ? "تاريخ الإنهاء" : "Resolved",
    );
    await detail
      .getByRole("button", {
        name: scenario.locale === "ar" ? "إغلاق" : "Close",
      })
      .click();
    await expect(queue.getByText("Provider assigned task")).toHaveCount(0);
    await expectNoHorizontalOverflow(page);
  });
}

test("late CRM detail denial conceals data after a newer read was authorized", async ({
  page,
}) => {
  await setupFixture(page, [], "provider");
  let firstStarted!: () => void;
  let secondStarted!: () => void;
  let releaseFirst!: () => void;
  let releaseSecond!: () => void;
  const firstPending = new Promise<void>((resolve) => {
    firstStarted = resolve;
  });
  const secondPending = new Promise<void>((resolve) => {
    secondStarted = resolve;
  });
  const holdFirst = new Promise<void>((resolve) => {
    releaseFirst = resolve;
  });
  const holdSecond = new Promise<void>((resolve) => {
    releaseSecond = resolve;
  });
  const firstId = "88888888-8888-4888-8888-888888888888";
  const secondId = "99999999-9999-4999-8999-999999999999";
  const followUp = (id: string, title: string) => ({
    id,
    workspace_id: workspace.id,
    deal_id: "66666666-6666-4666-8666-666666666666",
    title,
    assignee_membership_id: "membership-provider",
    assignee_label: "provider@example.com",
    assignee_available: true,
    due_at: "2027-01-11T07:30:00Z",
    workspace_time_zone: workspace.time_zone,
    status: "open",
    is_overdue: false,
    version: 1,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T10:00:00Z",
    resolved_at: null,
  });
  await page.route("**/v1/follow_ups**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/v1/follow_ups" && request.method() === "GET")
      return route.fulfill({
        json: {
          results: [
            followUp(firstId, "First private task"),
            followUp(secondId, "Second private task"),
          ],
          next: null,
          previous: null,
        },
      });
    if (url.pathname === `/v1/follow_ups/${firstId}`) {
      firstStarted();
      await holdFirst;
      return route.fulfill({
        status: 403,
        json: { code: "permission_denied" },
      });
    }
    if (url.pathname === `/v1/follow_ups/${secondId}`) {
      secondStarted();
      await holdSecond;
      return route.fulfill({
        json: followUp(secondId, "Second private task"),
        headers: { ETag: '"v1"' },
      });
    }
    return route.fallback();
  });
  await page.goto("/account/workspace");
  const queue = page.getByRole("region", { name: "Sales follow-ups" });
  await expect(queue.getByText("First private task")).toBeVisible();
  await queue.getByRole("button", { name: /First private task/ }).click();
  await firstPending;
  await queue.getByRole("button", { name: /Second private task/ }).click();
  await secondPending;
  releaseFirst();
  await expect(queue.getByText("First private task")).toHaveCount(0);
  await expect(queue.getByText("Second private task")).toHaveCount(0);
  releaseSecond();
  await expect(queue.getByRole("dialog")).toHaveCount(0);
  await expect(queue.getByText("Second private task")).toHaveCount(0);
});
