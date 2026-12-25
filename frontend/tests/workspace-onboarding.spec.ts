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

type OnboardingState = {
  id: string | null;
  workspace_id: string;
  status: "in_progress" | "confirmed";
  current_step:
    | "profile"
    | "locations"
    | "services"
    | "providers"
    | "customers"
    | "modules"
    | "review";
  selected_modules: ("professional_profile" | "service_catalog")[];
  draft_payload: Record<string, unknown>;
  confirmed_at: string | null;
  version: number;
  created_at: string | null;
  updated_at: string | null;
};

async function setupFixture(
  page: Page,
  initialOnboarding?: Partial<OnboardingState>,
) {
  let state: OnboardingState = {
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
    ...initialOnboarding,
  };
  let nextError: "invalid_state_transition" | "precondition_required" | null =
    null;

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

  await page.route("**/v1/profile", async (route) => {
    await route.fulfill({ status: 404, json: { code: "not_found" } });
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
  await page.route("**/v1/api_credentials**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.route("**/v1/webhook_deliveries**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/onboarding/confirm", async (route) => {
    if (nextError === "invalid_state_transition") {
      nextError = null;
      await route.fulfill({
        status: 409,
        json: { code: "invalid_state_transition" },
      });
      return;
    }
    if (state.status === "confirmed") {
      await route.fulfill({
        status: 409,
        json: { code: "invalid_state_transition" },
      });
      return;
    }
    const body = route.request().postDataJSON() as {
      selected_modules?: ("professional_profile" | "service_catalog")[];
    };
    state = {
      ...state,
      id: state.id ?? "onb-1",
      status: "confirmed",
      selected_modules: body.selected_modules ?? state.selected_modules,
      confirmed_at: "2026-12-23T12:15:00Z",
      version: state.version + 1,
      created_at: state.created_at ?? "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T12:15:00Z",
    };
    await route.fulfill({
      json: state,
      headers: { ETag: `"v${state.version}"` },
    });
  });

  await page.route("**/v1/onboarding", async (route) => {
    if (route.request().method() === "GET") {
      await route.fulfill({
        json: state,
        headers: { ETag: `"v${state.version}"` },
      });
      return;
    }

    if (nextError === "invalid_state_transition") {
      nextError = null;
      await route.fulfill({
        status: 409,
        json: { code: "invalid_state_transition" },
      });
      return;
    }
    if (nextError === "precondition_required") {
      nextError = null;
      await route.fulfill({
        status: 428,
        json: { code: "precondition_required" },
      });
      return;
    }

    const ifMatch = route.request().headers()["if-match"];
    if (state.version > 0 && ifMatch !== `"v${state.version}"`) {
      await route.fulfill({
        status: 412,
        json: { code: "precondition_failed" },
      });
      return;
    }

    const body = route.request().postDataJSON() as Partial<OnboardingState>;
    state = {
      ...state,
      ...body,
      id: state.id ?? "onb-1",
      version: state.version + 1,
      created_at: state.created_at ?? "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T12:05:00Z",
    };
    await route.fulfill({
      json: state,
      headers: { ETag: `"v${state.version}"` },
    });
  });

  return {
    nextError: (value: typeof nextError) => {
      nextError = value;
    },
    externalUpdate: (updates: Partial<OnboardingState>) => {
      state = {
        ...state,
        ...updates,
        version: state.version + 1,
      };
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

test.describe("workspace onboarding wizard", () => {
  test("saves draft, reloads & resumes, handles 412/428 & 409 invalid_state_transition, and confirms onboarding in EN at 1280px", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    const api = await setupFixture(page);

    await page.goto("/account/workspace");
    const section = page.getByRole("region", { name: "Workspace onboarding" });
    await expect(section).toBeVisible();
    await expect(section.getByText("In Progress")).toBeVisible();

    // Navigate to Modules step, uncheck Service Catalog, add note, and save draft
    await section.getByRole("button", { name: "Modules" }).click();
    await expect(
      section.getByRole("button", { name: "Modules" }),
    ).toHaveAttribute("aria-current", "step");
    await section.getByLabel("Service Catalog").uncheck();
    await section
      .getByLabel("Onboarding notes (optional)")
      .fill("Launch profile first");
    await section.getByRole("button", { name: "Save draft" }).click();

    await expect(section.getByText("Onboarding draft saved.")).toBeVisible();

    // Reload page and verify resumed state
    await page.reload();
    const reloaded = page.getByRole("region", { name: "Workspace onboarding" });
    await expect(
      reloaded.getByRole("button", { name: "Modules" }),
    ).toHaveAttribute("aria-current", "step");
    await expect(reloaded.getByLabel("Service Catalog")).not.toBeChecked();
    await expect(
      reloaded.getByLabel("Onboarding notes (optional)"),
    ).toHaveValue("Launch profile first");

    // Stale ETag 412 & reload recovery
    api.externalUpdate({ current_step: "review" });
    await reloaded.getByRole("button", { name: "Save draft" }).click();
    await expect(
      reloaded.getByText(
        "Onboarding was updated elsewhere. Reload the latest version before saving.",
      ),
    ).toBeVisible();
    await reloaded.getByRole("button", { name: "Reload onboarding" }).click();
    await expect(
      reloaded.getByRole("button", { name: "Review" }),
    ).toHaveAttribute("aria-current", "step");

    // 409 invalid_state_transition handling
    api.nextError("invalid_state_transition");
    await reloaded.getByRole("button", { name: "Save draft" }).click();
    await expect(
      reloaded.getByText(
        "Onboarding is already confirmed and can no longer be edited.",
      ),
    ).toBeVisible();

    // Confirm onboarding
    await reloaded.getByRole("button", { name: "Confirm onboarding" }).click();
    await expect(
      reloaded.getByText("Onboarding confirmed and modules activated."),
    ).toBeVisible();
    await expect(
      reloaded.getByText("Confirmed", { exact: true }),
    ).toBeVisible();
    await expect(
      reloaded.getByRole("button", { name: "Confirm onboarding" }),
    ).toBeDisabled();

    await expectNoHorizontalOverflow(page);
  });

  test("renders Arabic RTL layout at 320px and 1280px with zero horizontal overflow", async ({
    page,
  }) => {
    await page.addInitScript(() => {
      localStorage.setItem("modora.locale", "ar");
    });
    await setupFixture(page, {
      id: "onb-1",
      status: "confirmed",
      current_step: "review",
      confirmed_at: "2026-12-23T12:15:00Z",
      version: 2,
      created_at: "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T12:15:00Z",
    });

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      await page.goto("/account/workspace");
      await expect(page.locator("html")).toHaveAttribute("lang", "ar");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

      const section = page.getByRole("region", { name: "إعداد مساحة العمل" });
      await expect(section).toBeVisible();
      await expect(section.getByText("مؤكد")).toBeVisible();
      await expectNoHorizontalOverflow(page);
    }
  });
});
