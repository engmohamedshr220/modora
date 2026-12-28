import { expect, test, type Page } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Hospital A",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

const PARTNER_WS = "22222222-2222-4222-8222-222222222222";
const PROV_ID = "33333333-3333-4333-8333-333333333333";
const RES_ID = "44444444-4444-4444-8444-444444444444";
const INCOMING_PENDING_ID = "55555555-5555-4555-8555-555555555501";
const INCOMING_ACTIVE_ID = "55555555-5555-4555-8555-555555555502";

const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

type GrantState = {
  id: string;
  source_workspace_id: string;
  target_workspace_id: string;
  direction: "outgoing" | "incoming";
  subject_type: "provider" | "resource";
  subject_id: string;
  status: "pending" | "active" | "revoked";
  expires_at: string | null;
  accepted_at: string | null;
  revoked_at: string | null;
  version: number;
  created_at: string;
  updated_at: string;
};

type FixtureOptions = {
  initialGrants?: GrantState[];
  listStatus?: number;
  listCode?: string;
};

async function setupFixture(page: Page, options: FixtureOptions = {}) {
  const grants = new Map<string, GrantState>(
    (options.initialGrants ?? []).map((item) => [item.id, { ...item }]),
  );
  const acceptIfMatch: string[] = [];
  const revokeIfMatch: string[] = [];
  let nextSeq = grants.size + 1;

  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
    });
  });

  await page.route("**/v1/workspaces/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/owned")) {
      await route.fulfill({ json: { workspace } });
      return;
    }
    await route.fulfill({
      json: workspace,
      headers: { ETag: `"workspace-v1:${workspace.id}:2026-12-27T10:00:00Z"` },
    });
  });

  await page.route("**/v1/profile", async (route) => {
    await route.fulfill({ status: 404, json: { code: "not_found" } });
  });
  await page.route("**/v1/services**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/locations**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/provider_assignments**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/api_credentials**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_deliveries**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/resources**", async (route) => {
    await route.fulfill({
      json: {
        results: [
          {
            id: RES_ID,
            workspace_id: workspace.id,
            location_id: "loc-1",
            name: { en: "MRI Room 1", ar: "غرفة الرنين 1" },
            code: "mri-1",
            resource_type: "room",
            status: "active",
            version: 1,
            created_at: "2026-12-27T10:00:00Z",
            updated_at: "2026-12-27T10:00:00Z",
          },
        ],
        next: null,
        previous: null,
      },
    });
  });
  await page.route("**/v1/providers**", async (route) => {
    await route.fulfill({
      json: {
        results: [
          {
            id: PROV_ID,
            workspace_id: workspace.id,
            membership_id: null,
            display_name: { en: "Dr. Salma", ar: "د. سلمى" },
            is_active: true,
            version: 1,
            created_at: "2026-12-27T10:00:00Z",
            updated_at: "2026-12-27T10:00:00Z",
          },
        ],
        next: null,
        previous: null,
      },
    });
  });

  await page.route("**/v1/free_busy_grants**", async (route) => {
    const url = new URL(route.request().url());
    const method = route.request().method();
    const path = url.pathname;

    if (path === "/v1/free_busy_grants" && method === "GET") {
      if (options.listStatus && options.listStatus !== 200) {
        await route.fulfill({
          status: options.listStatus,
          json: { code: options.listCode ?? "entitlement_required" },
        });
        return;
      }
      const direction = url.searchParams.get("direction");
      const status = url.searchParams.get("status");
      const results = Array.from(grants.values()).filter(
        (item) =>
          (!direction || item.direction === direction) &&
          (!status || item.status === status),
      );
      await route.fulfill({
        json: { results, next: null, previous: null },
      });
      return;
    }

    if (path === "/v1/free_busy_grants" && method === "POST") {
      const body = route.request().postDataJSON() as {
        target_workspace_id: string;
        subject_type: "provider" | "resource";
        subject_id: string;
        expires_at?: string | null;
      };
      const duplicate = Array.from(grants.values()).some(
        (item) =>
          item.source_workspace_id === workspace.id &&
          item.target_workspace_id === body.target_workspace_id &&
          item.subject_id === body.subject_id &&
          item.status !== "revoked",
      );
      if (duplicate) {
        await route.fulfill({ status: 409, json: { code: "conflict" } });
        return;
      }
      const id = `55555555-5555-4555-8555-${String(nextSeq++).padStart(12, "0")}`;
      const record: GrantState = {
        id,
        source_workspace_id: workspace.id,
        target_workspace_id: body.target_workspace_id,
        direction: "outgoing",
        subject_type: body.subject_type,
        subject_id: body.subject_id,
        status: "pending",
        expires_at: body.expires_at ?? null,
        accepted_at: null,
        revoked_at: null,
        version: 1,
        created_at: "2026-12-27T12:00:00Z",
        updated_at: "2026-12-27T12:00:00Z",
      };
      grants.set(id, record);
      await route.fulfill({
        status: 201,
        json: record,
        headers: { ETag: '"v1"' },
      });
      return;
    }

    const parts = path.split("/");
    const action = parts[parts.length - 1];
    const id = parts[parts.length - 2] ?? "";
    const existing = grants.get(id);
    if (!existing) {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }

    if (method === "POST" && (action === "accept" || action === "revoke")) {
      const ifMatch = route.request().headers()["if-match"] ?? "";
      if (action === "accept") acceptIfMatch.push(ifMatch);
      else revokeIfMatch.push(ifMatch);

      if (ifMatch !== `"v${existing.version}"`) {
        await route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
        return;
      }
      const updated: GrantState = {
        ...existing,
        status: action === "accept" ? "active" : "revoked",
        accepted_at:
          action === "accept" ? "2026-12-27T12:05:00Z" : existing.accepted_at,
        revoked_at:
          action === "revoke" ? "2026-12-27T12:10:00Z" : existing.revoked_at,
        version: existing.version + 1,
        updated_at: "2026-12-27T12:10:00Z",
      };
      grants.set(id, updated);
      await route.fulfill({
        json: updated,
        headers: { ETag: `"v${updated.version}"` },
      });
    }
  });

  await page.route("**/v1/cross_workspace_free_busy**", async (route) => {
    const url = new URL(route.request().url());
    const grantId = url.searchParams.get("grant_id") ?? "";
    const grant = grants.get(grantId);
    if (!grant || grant.direction !== "incoming" || grant.status !== "active") {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }
    await route.fulfill({
      json: {
        grant_id: grant.id,
        subject_type: grant.subject_type,
        subject_id: grant.subject_id,
        start_date: url.searchParams.get("start_date"),
        end_date: url.searchParams.get("end_date"),
        opaque_busy_intervals: [
          {
            occupied_start: "2026-12-28T09:00:00Z",
            occupied_end: "2026-12-28T10:30:00Z",
            reason: "unavailable",
          },
        ],
      },
    });
  });

  return {
    acceptIfMatch,
    revokeIfMatch,
    externalBumpVersion: (id: string) => {
      const existing = grants.get(id);
      if (!existing) return;
      grants.set(id, { ...existing, version: existing.version + 1 });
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

test.describe("cross-workspace free/busy sharing", () => {
  test("creates grant, handles 409 duplicate, accepts with If-Match, queries opaque intervals, handles 412, and revokes via dialog in EN", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page, {
      initialGrants: [
        {
          id: INCOMING_PENDING_ID,
          source_workspace_id: PARTNER_WS,
          target_workspace_id: workspace.id,
          direction: "incoming",
          subject_type: "provider",
          subject_id: PROV_ID,
          status: "pending",
          expires_at: null,
          accepted_at: null,
          revoked_at: null,
          version: 1,
          created_at: "2026-12-27T11:00:00Z",
          updated_at: "2026-12-27T11:00:00Z",
        },
      ],
    });

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Cross-workspace free/busy sharing",
    });
    await expect(section).toBeVisible();

    // Create outgoing provider grant
    await section.locator("#fb-target-workspace").fill(PARTNER_WS);
    await section.locator("#fb-subject-select").selectOption(PROV_ID);
    await section.getByRole("button", { name: "Create grant" }).click();
    await expect(
      section.getByText(
        "Free/busy grant offered and awaiting partner acceptance.",
      ),
    ).toBeVisible();

    // Duplicate outgoing grant -> 409 conflict
    await section.locator("#fb-target-workspace").fill(PARTNER_WS);
    await section.locator("#fb-subject-select").selectOption(PROV_ID);
    await section.getByRole("button", { name: "Create grant" }).click();
    await expect(
      section.getByText(
        "An open grant already exists for this partner and subject, or the subject is inactive.",
      ),
    ).toBeVisible();

    // Accept incoming pending grant with If-Match: "v1"
    const grantList = section.getByRole("list", {
      name: "Cross-workspace free/busy sharing",
    });
    const incomingCard = grantList.locator("li", { hasText: "Incoming" });
    await incomingCard.getByRole("button", { name: "Accept" }).click();
    await expect(
      section.getByText("Grant accepted. Free/busy sharing is now active."),
    ).toBeVisible();
    expect(api.acceptIfMatch[0]).toBe('"v1"');

    // Query opaque free/busy intervals for active incoming grant
    await section.locator("#fb-query-grant").selectOption(INCOMING_PENDING_ID);
    await section.getByRole("button", { name: "Check availability" }).click();
    const opaqueList = section.getByRole("list", {
      name: "Opaque busy intervals (UTC)",
    });
    await expect(opaqueList).toBeVisible();
    await expect(opaqueList.getByText("Unavailable")).toBeVisible();
    await expect(
      opaqueList.getByText("2026-12-28T09:00:00Z – 2026-12-28T10:30:00Z"),
    ).toBeVisible();

    // Simulate 412 stale version on revoke via dialog
    api.externalBumpVersion(INCOMING_PENDING_ID);
    await incomingCard.getByRole("button", { name: "Revoke" }).click();
    const dialog = page.getByRole("dialog", {
      name: "Revoke free/busy grant",
    });
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Confirm revoke" }).click();
    await expect(
      section.getByText(
        "This grant was updated elsewhere. Reload grants to view the latest version.",
      ),
    ).toBeVisible();

    // Reload and revoke cleanly
    await section.getByRole("button", { name: "Reload grants" }).click();
    await incomingCard.getByRole("button", { name: "Revoke" }).click();
    await expect(dialog).toBeVisible();
    await dialog.getByRole("button", { name: "Confirm revoke" }).click();
    await expect(
      section.getByText("Grant revoked. Sharing has stopped immediately."),
    ).toBeVisible();

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page, {
      initialGrants: [
        {
          id: INCOMING_ACTIVE_ID,
          source_workspace_id: PARTNER_WS,
          target_workspace_id: workspace.id,
          direction: "incoming",
          subject_type: "provider",
          subject_id: PROV_ID,
          status: "active",
          expires_at: null,
          accepted_at: "2026-12-27T11:30:00Z",
          revoked_at: null,
          version: 2,
          created_at: "2026-12-27T11:00:00Z",
          updated_at: "2026-12-27T11:30:00Z",
        },
      ],
    });

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", {
        name: "مشاركة التوفّر عبر مساحات العمل",
      });
      await expect(section).toBeVisible();
      await section.locator("#fb-query-grant").selectOption(INCOMING_ACTIVE_ID);
      await section.getByRole("button", { name: "تحقق من التوفّر" }).click();
      await expect(section.getByText("غير متاح")).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });

  test("shows localized notice when appointment_booking entitlement is disabled", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await setupFixture(page, {
      listStatus: 403,
      listCode: "entitlement_required",
    });

    await page.goto("/account/workspace");
    const section = page.getByRole("region", {
      name: "Cross-workspace free/busy sharing",
    });
    await expect(
      section.getByText(
        "Appointment booking must be enabled to use cross-workspace free/busy sharing.",
      ),
    ).toBeVisible();
    await expect(section.locator("#fb-target-workspace")).toHaveCount(0);
  });
});
