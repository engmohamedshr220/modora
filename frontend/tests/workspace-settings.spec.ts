import { expect, test, type Page } from "@playwright/test";

const initial = {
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
const tag = (version: number) =>
  `"workspace-v1:${initial.id}:2026-12-23T10:00:0${version}Z"`;

async function fixture(page: Page) {
  let workspace = { ...initial };
  let version = 0;
  let next:
    | "invalid"
    | "limited"
    | "lost"
    | "lost-before"
    | "unavailable"
    | "hold"
    | null = null;
  let release: (() => void) | undefined;
  let held: Promise<void> | undefined;
  let heldResponse: Promise<void> | undefined;
  let responseHandled: (() => void) | undefined;
  let readFailure = false;
  let denied = false;
  let ownedDenied = false;
  let email = session.account.email;
  const patches: {
    body: unknown;
    etag: string | undefined;
    scope: string | undefined;
  }[] = [];
  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf")
        ? { csrf_token: "synthetic" }
        : { ...session, account: { email } },
    });
  });
  await page.route("**/v1/workspaces/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/owned")) {
      await route.fulfill(
        ownedDenied
          ? { status: 404, json: { code: "not_found" } }
          : { json: { workspace } },
      );
      return;
    }
    if (route.request().method() === "GET") {
      if (denied || readFailure) {
        await route.fulfill({
          status: denied ? 404 : 503,
          json: { code: denied ? "not_found" : "service_unavailable" },
        });
      } else
        await route.fulfill({
          json: workspace,
          headers: { ETag: tag(version) },
        });
      return;
    }
    const body = route.request().postDataJSON() as Partial<typeof initial>;
    patches.push({
      body,
      etag: route.request().headers()["if-match"],
      scope: route.request().headers()["modora-workspace"],
    });
    const behavior = next;
    next = null;
    if (
      behavior === "invalid" ||
      behavior === "limited" ||
      behavior === "unavailable"
    ) {
      const status =
        behavior === "invalid" ? 400 : behavior === "limited" ? 429 : 503;
      await route.fulfill({
        status,
        headers: { "Retry-After": "1" },
        json: {
          code:
            behavior === "invalid"
              ? "validation_error"
              : behavior === "limited"
                ? "rate_limited"
                : "service_unavailable",
          errors: [{ field: "currency" }],
        },
      });
      return;
    }
    if (behavior === "lost-before") {
      await route.abort();
      return;
    }
    if (route.request().headers()["if-match"] !== tag(version)) {
      await route.fulfill({
        status: 412,
        json: { code: "precondition_failed" },
      });
      return;
    }
    workspace = { ...workspace, ...body };
    version++;
    if (behavior === "hold") await held;
    try {
      if (behavior === "lost") await route.abort();
      else
        await route.fulfill({
          json: workspace,
          headers: { ETag: tag(version) },
        });
    } finally {
      if (behavior === "hold") responseHandled?.();
    }
  });
  return {
    patches,
    release: async () => {
      release?.();
      await heldResponse;
    },
    next: (value: typeof next) => {
      next = value;
      if (value === "hold") {
        held = new Promise<void>((resolve) => {
          release = resolve;
        });
        heldResponse = new Promise<void>((resolve) => {
          responseHandled = resolve;
        });
      }
    },
    external: (values: Partial<typeof initial>) => {
      workspace = { ...workspace, ...values };
      version++;
    },
    failRead: (value: boolean) => {
      readFailure = value;
    },
    deny: () => {
      denied = true;
    },
    denyOwned: () => {
      ownedDenied = true;
    },
    switchAccount: () => {
      email = "other@example.com";
      denied = true;
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280]) {
    test(`settings read and partial save ${locale} ${width}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 800 });
      const state = await fixture(page);
      await page.goto("/account/workspace");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      const copy =
        locale === "en"
          ? {
              heading: "Workspace settings",
              edit: "Edit settings",
              language: "Workspace language",
              currency: "Currency",
              save: "Save",
              saved: "Settings saved.",
              option: "Saudi riyal (SAR)",
            }
          : {
              heading: "إعدادات مساحة العمل",
              edit: "تعديل الإعدادات",
              language: "لغة مساحة العمل",
              currency: "العملة",
              save: "حفظ",
              saved: "تم حفظ الإعدادات.",
              option: "الريال السعودي (SAR)",
            };
      await expect(
        page.getByRole("heading", { name: copy.heading }),
      ).toBeVisible();
      await page.getByRole("button", { name: copy.edit }).click();
      await expect(page.getByLabel(copy.language)).toBeFocused();
      await page.getByLabel(copy.currency).selectOption("SAR");
      await page.getByRole("button", { name: copy.save, exact: true }).click();
      await expect(
        page.getByRole("status").filter({ hasText: copy.saved }),
      ).toBeVisible();
      await expect(
        page.getByRole("heading", { name: copy.heading }),
      ).toBeFocused();
      expect(state.patches).toEqual([
        { body: { currency: "SAR" }, etag: tag(0), scope: initial.id },
      ]);
      await page.reload();
      await expect(page.getByText(copy.option, { exact: true })).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    });
  }
}

test("field errors and cooldown preserve the draft", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("USD");
  state.next("invalid");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByLabel("Currency")).toBeFocused();
  await expect(page.getByLabel("Currency")).toHaveAttribute(
    "aria-invalid",
    "true",
  );
  state.next("limited");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toBeEnabled();
  await expect(page.getByLabel("Currency")).toHaveValue("USD");
});

test("stale edits require explicit review and a separate save", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("USD");
  await page.getByRole("button", { name: "العربية" }).click();
  await expect(page.getByLabel("العملة")).toHaveValue("USD");
  await page.getByRole("button", { name: "English" }).click();
  state.external({ time_zone: "Asia/Dubai" });
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText("Settings changed. Review the latest values before saving."),
  ).toBeVisible();
  await expect(page.getByText("Dubai", { exact: true })).toBeVisible();
  expect(state.patches).toHaveLength(1);
  await page
    .getByRole("button", { name: "Apply my changes to the latest settings" })
    .click();
  await expect(page.getByLabel("Time zone")).toHaveValue("Asia/Dubai");
  await expect(page.getByLabel("Currency")).toHaveValue("USD");
  expect(state.patches).toHaveLength(1);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();
  expect(state.patches[1]).toEqual({
    body: { currency: "USD" },
    etag: tag(1),
    scope: initial.id,
  });
});

test("lost committed response is reconciled without a second patch", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("SAR");
  state.next("lost");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByText("Settings saved.")).toBeVisible();
  await expect(page.getByText("Saudi riyal (SAR)")).toBeVisible();
  expect(state.patches).toHaveLength(1);
});

test("failed reconciliation requires a retry and review", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("USD");
  state.next("lost-before");
  state.failRead(true);
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(page.getByRole("button", { name: "Retry check" })).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toHaveCount(0);
  state.failRead(false);
  await page.getByRole("button", { name: "Retry check" }).click();
  await expect(
    page.getByRole("button", {
      name: "Apply my changes to the latest settings",
    }),
  ).toBeVisible();
  expect(state.patches).toHaveLength(1);
  await page.getByRole("button", { name: "Cancel" }).click();
  await expect(
    page.getByRole("button", { name: "Edit settings" }),
  ).toBeFocused();
});

test("known unavailable save rechecks before allowing another attempt", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("USD");
  state.next("unavailable");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect(
    page.getByText("Please wait before saving again."),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Save", exact: true }),
  ).toBeEnabled();
  await expect(page.getByLabel("Currency")).toHaveValue("USD");
  expect(state.patches).toHaveLength(1);
});

test("account change fences a delayed save response", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "Edit settings" }).click();
  await page.getByLabel("Currency").selectOption("USD");
  state.next("hold");
  await page.getByRole("button", { name: "Save", exact: true }).click();
  await expect.poll(() => state.patches.length).toBe(1);
  state.switchAccount();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(
    page.getByText("Workspace settings are unavailable."),
  ).toBeVisible();
  await state.release();
  await expect(page.getByText("Clinic", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Edit settings" })).toHaveCount(
    0,
  );
});

for (const locale of ["en", "ar"] as const) {
  test(`losing workspace membership fences a delayed save in ${locale}`, async ({
    page,
  }) => {
    const copy =
      locale === "en"
        ? {
            language: "English",
            edit: "Edit settings",
            currency: "Currency",
            save: "Save",
            unavailable: "Workspace settings are unavailable.",
          }
        : {
            language: "العربية",
            edit: "تعديل الإعدادات",
            currency: "العملة",
            save: "حفظ",
            unavailable: "إعدادات مساحة العمل غير متاحة.",
          };
    const state = await fixture(page);
    await page.goto("/account/workspace");
    await page.getByRole("button", { name: copy.language }).click();
    await page.getByRole("button", { name: copy.edit }).click();
    await page.getByLabel(copy.currency).selectOption("USD");
    state.next("hold");
    await page.getByRole("button", { name: copy.save, exact: true }).click();
    await expect.poll(() => state.patches.length).toBe(1);

    try {
      state.denyOwned();
      await page.evaluate(() => window.dispatchEvent(new Event("focus")));
      await expect(page.getByRole("alert")).toHaveText(copy.unavailable);
    } finally {
      await state.release();
    }

    await expect(page).toHaveURL(/\/account\/workspace$/);
    await expect(page.getByRole("alert")).toHaveText(copy.unavailable);
    await expect(page.getByText(initial.name, { exact: true })).toHaveCount(0);
    await expect(page.getByText(initial.id, { exact: true })).toHaveCount(0);
    await expect(page.getByLabel(copy.currency)).toHaveCount(0);
    await expect(page.getByRole("button", { name: copy.edit })).toHaveCount(0);
    await expect(
      page.getByRole("button", { name: copy.save, exact: true }),
    ).toHaveCount(0);
  });
}
