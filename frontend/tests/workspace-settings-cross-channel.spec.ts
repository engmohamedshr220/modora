import { expect, test, type Page } from "@playwright/test";

const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

async function fixture(page: Page) {
  let version = 1;
  let workspace = {
    id: "c954be4e-e891-4345-9191-b4084a057bb3",
    name: "Clinic",
    default_locale: "en",
    currency: "EGP",
    time_zone: "Africa/Cairo",
    created_at: "2026-12-23T10:00:00Z",
    updated_at: "2026-12-23T10:00:00Z",
  };
  const patchHeaders: Record<string, string>[] = [];
  const patchBodies: Record<string, unknown>[] = [];

  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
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

  await page.route("**/v1/workspaces/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith("/owned")) {
      await route.fulfill({ json: { workspace } });
      return;
    }
    if (request.method() === "PATCH") {
      patchHeaders.push(request.headers());
      const body = request.postDataJSON() as Partial<typeof workspace>;
      patchBodies.push(body);
      version += 1;
      workspace = {
        ...workspace,
        ...body,
        updated_at: `2026-12-23T10:0${version}:00Z`,
      };
      await route.fulfill({
        json: workspace,
        headers: { ETag: `"workspace-v${version}:fixture"` },
      });
      return;
    }
    await route.fulfill({
      json: workspace,
      headers: { ETag: `"workspace-v${version}:fixture"` },
    });
  });

  return {
    patchHeaders,
    patchBodies,
    applyExternalApiUpdate: (patch: Partial<typeof workspace>) => {
      version += 1;
      workspace = {
        ...workspace,
        ...patch,
        updated_at: `2026-12-23T10:0${version}:00Z`,
      };
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280] as const) {
    test(`cross-channel workspace settings ${locale} @ ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      const state = await fixture(page);
      await page.goto("/account/workspace");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();

      const copy =
        locale === "en"
          ? {
              heading: "Workspace settings",
              currency: "Currency",
              edit: "Edit settings",
              save: "Save",
              saved: "Settings saved.",
              sar: "Saudi riyal (SAR)",
              aed: "UAE dirham (AED)",
            }
          : {
              heading: "إعدادات مساحة العمل",
              currency: "العملة",
              edit: "تعديل الإعدادات",
              save: "حفظ",
              saved: "تم حفظ الإعدادات.",
              sar: "الريال السعودي (SAR)",
              aed: "الدرهم الإماراتي (AED)",
            };

      await expect(
        page.getByRole("heading", { name: copy.heading }),
      ).toBeVisible();

      // 1. Simulate external Bearer API update -> reload reflects new value
      state.applyExternalApiUpdate({ currency: "SAR" });
      await page.reload();
      await expect(page.getByText(copy.sar)).toBeVisible();

      // 2. Dashboard UI update sends PATCH with If-Match and updates cleanly
      await page.getByRole("button", { name: copy.edit }).click();
      await page.getByLabel(copy.currency).selectOption("AED");
      await page.getByRole("button", { name: copy.save, exact: true }).click();

      await expect(page.getByText(copy.saved)).toBeVisible();
      await expect(page.getByText(copy.aed)).toBeVisible();
      expect(state.patchHeaders).toHaveLength(1);
      expect(state.patchHeaders[0]["if-match"]).toBe('"workspace-v2:fixture"');
      expect(state.patchBodies[0]).toEqual({ currency: "AED" });
    });
  }
}
