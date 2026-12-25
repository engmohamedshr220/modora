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
  account: { email: "person@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

async function setupFixture(page: Page) {
  let profile = {
    id: "prof-1",
    workspace_id: workspace.id,
    slug: "cairo-clinic",
    display_name: { ar: "عيادة القاهرة", en: "Cairo Clinic" },
    headline: { ar: "رعاية شاملة", en: "Comprehensive Care" },
    bio: { ar: "نبذة عن العيادة.", en: "Trusted family clinic." },
    status: "draft" as "draft" | "published",
    published_at: null as string | null,
    version: 1,
    created_at: "2026-12-23T10:00:00Z",
    updated_at: "2026-12-23T10:00:00Z",
  };

  let nextPublishError: "entitlement_required" | "validation_error" | null =
    null;

  const offeringPayload = () => ({
    profile: {
      id: profile.id,
      slug: profile.slug,
      display_name: profile.display_name,
      headline: profile.headline,
      bio: profile.bio,
      status: profile.status,
      published_at: profile.published_at,
      updated_at: profile.updated_at,
    },
    locations: [
      {
        id: "loc-1",
        name: { ar: "فرع المعادي", en: "Maadi Branch" },
        kind: "physical",
        time_zone: "Africa/Cairo",
        address: { ar: "المعادي", en: "12 Road 9, Maadi" },
        meeting_instructions: null,
      },
    ],
    services: [
      {
        id: "svc-1",
        name: { ar: "استشارة", en: "Consultation" },
        description: { ar: "كشف عام", en: "General checkup" },
        booking_model: "appointment",
        duration_minutes: 30,
        price_amount: "300.00",
        currency: "EGP",
      },
    ],
    providers: [
      {
        id: "prov-1",
        display_name: { ar: "د. أحمد", en: "Dr. Ahmed" },
        assignments: [{ service_id: "svc-1", location_id: "loc-1" }],
      },
    ],
  });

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
      headers: { ETag: `"workspace-v1:${workspace.id}:2026-12-23T10:00:00Z"` },
    });
  });

  await page.route("**/v1/locations**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/services**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/providers**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/provider_assignments**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/customer_identity_policy", async (route) => {
    await route.fulfill({
      json: {
        id: null,
        workspace_id: workspace.id,
        mode: "reuse_existing",
        match_fields: ["email", "phone"],
        allow_guest_booking: false,
        version: 0,
        created_at: null,
        updated_at: null,
      },
      headers: { ETag: '"v0"' },
    });
  });
  await page.route("**/v1/customers**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/onboarding", async (route) => {
    await route.fulfill({
      json: {
        id: null,
        workspace_id: workspace.id,
        status: "in_progress",
        current_step: "profile",
        selected_modules: ["professional_profile", "service_catalog"],
        draft_payload: {},
        confirmed_at: null,
        version: 0,
        created_at: null,
        updated_at: null,
      },
      headers: { ETag: '"v0"' },
    });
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

  await page.route("**/v1/profile/preview", async (route) => {
    await route.fulfill({ json: offeringPayload() });
  });

  await page.route("**/v1/profile/publish", async (route) => {
    const err = nextPublishError;
    nextPublishError = null;
    if (err === "entitlement_required") {
      await route.fulfill({
        status: 403,
        json: { code: "entitlement_required" },
      });
      return;
    }
    if (err === "validation_error") {
      await route.fulfill({
        status: 400,
        json: {
          code: "validation_error",
          errors: [{ field: "locations" }],
        },
      });
      return;
    }
    profile = {
      ...profile,
      status: "published",
      published_at: "2026-12-23T12:00:00Z",
      version: profile.version + 1,
    };
    await route.fulfill({
      json: profile,
      headers: { ETag: `"v${profile.version}"` },
    });
  });

  await page.route("**/v1/profile/unpublish", async (route) => {
    profile = {
      ...profile,
      status: "draft",
      published_at: null,
      version: profile.version + 1,
    };
    await route.fulfill({
      json: profile,
      headers: { ETag: `"v${profile.version}"` },
    });
  });

  await page.route("**/v1/profile", async (route) => {
    await route.fulfill({
      json: profile,
      headers: { ETag: `"v${profile.version}"` },
    });
  });

  await page.route("**/v1/public/profiles/**", async (route) => {
    const slug = new URL(route.request().url()).pathname.split("/").pop();
    if (slug !== profile.slug || profile.status !== "published") {
      await route.fulfill({ status: 404, json: { code: "not_found" } });
      return;
    }
    await route.fulfill({ json: offeringPayload() });
  });

  return {
    nextPublishError: (value: typeof nextPublishError) => {
      nextPublishError = value;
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

test.describe("profile preview, publish/unpublish & public profile", () => {
  test("previews draft, handles publish errors, publishes, views /p/:slug, unpublishes, and verifies 404 in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", { name: "Professional profile" });
    await expect(section).toBeVisible();

    // Preview draft
    await section.getByRole("button", { name: "Preview offering" }).click();
    await expect(
      section.getByRole("heading", { name: "Offering preview" }),
    ).toBeVisible();
    await expect(section.getByText("Maadi Branch")).toBeVisible();
    await expect(section.getByText("Dr. Ahmed")).toBeVisible();

    // 403 entitlement_required
    api.nextPublishError("entitlement_required");
    await section.getByRole("button", { name: "Publish profile" }).click();
    await expect(
      section.getByText(
        "Your current plan does not include the Professional Profile module.",
      ),
    ).toBeVisible();

    // 400 validation_error (missing location/service)
    api.nextPublishError("validation_error");
    await section.getByRole("button", { name: "Publish profile" }).click();
    await expect(
      section.getByText(
        "Add at least one active public location and one active public service before publishing.",
      ),
    ).toBeVisible();

    // Publish success & shareable /p/:slug link
    await section.getByRole("button", { name: "Publish profile" }).click();
    await expect(section.getByText("Profile published.")).toBeVisible();
    await expect(
      section.getByRole("link", { name: "/p/cairo-clinic" }),
    ).toBeVisible();

    // Visit /p/:slug while published
    await page.goto("/p/cairo-clinic");
    await expect(
      page.getByRole("heading", { level: 1, name: "Cairo Clinic" }),
    ).toBeVisible();
    await expect(page.getByText("Comprehensive Care")).toBeVisible();
    await expect(page.getByText("Maadi Branch", { exact: true })).toBeVisible();
    await expect(page.getByText("Consultation", { exact: true })).toBeVisible();
    await expect(page.getByText("Dr. Ahmed", { exact: true })).toBeVisible();
    await expectNoHorizontalOverflow(page);

    // Unpublish & verify 404 on /p/:slug
    await page.goto("/account/workspace");
    const reloadedSection = page.getByRole("region", {
      name: "Professional profile",
    });
    await reloadedSection
      .getByRole("button", { name: "Unpublish profile" })
      .click();
    await reloadedSection
      .getByRole("button", { name: "Confirm unpublish" })
      .click();
    await expect(
      reloadedSection.getByText("Profile unpublished and returned to draft."),
    ).toBeVisible();

    await page.goto("/p/cairo-clinic");
    await expect(
      page.getByRole("heading", { level: 1, name: "Profile not available" }),
    ).toBeVisible();
    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL public profile at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page);

    // Publish first
    await page.goto("/account/workspace");
    const section = page.getByRole("region", { name: "الملف المهني" });
    await section.getByRole("button", { name: "نشر الملف المهني" }).click();
    await expect(section.getByText("تم نشر الملف المهني.")).toBeVisible();

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/p/cairo-clinic");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      await expect(
        page.getByRole("heading", { level: 1, name: "عيادة القاهرة" }),
      ).toBeVisible();
      await expect(
        page.getByText("فرع المعادي", { exact: true }),
      ).toBeVisible();
      await expect(page.getByText("استشارة", { exact: true })).toBeVisible();
      await expect(page.getByText("د. أحمد", { exact: true })).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
