import { expect, test, type Page } from "@playwright/test";

const session = {
  account: { email: "person@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};
const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};

async function fixture(page: Page) {
  let saved: typeof workspace | null = null;
  let signedIn = true;
  let email = session.account.email;
  let next: "lost" | "limited" | "owned" | "hold" | null = null;
  let release: (() => void) | undefined;
  let held: Promise<void> | undefined;
  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/csrf"))
      await route.fulfill({ json: { csrf_token: "synthetic" } });
    else
      await route.fulfill({
        status: signedIn ? 200 : 401,
        json: signedIn
          ? { ...session, account: { email } }
          : { code: "authentication_required" },
      });
  });
  const commands: {
    body: { name: string; default_locale: string };
    key: string;
  }[] = [];
  await page.route("**/v1/workspaces**", async (route) => {
    if (new URL(route.request().url()).pathname.endsWith("/current")) {
      await route.fulfill({
        status: saved ? 200 : 404,
        headers: { ETag: '"fixture"' },
        json: saved ?? { code: "not_found" },
      });
    } else if (route.request().method() === "GET") {
      await route.fulfill({ json: { workspace: saved } });
    } else {
      const body = route.request().postDataJSON() as {
        name: string;
        default_locale: string;
      };
      commands.push({
        body,
        key: route.request().headers()["idempotency-key"],
      });
      const behavior = next;
      next = null;
      if (behavior === "limited") {
        await route.fulfill({
          status: 429,
          headers: { "Retry-After": "2" },
          json: { code: "rate_limited" },
        });
        return;
      }
      if (behavior === "hold") await held;
      saved = { ...workspace, ...body };
      if (behavior === "lost") {
        await route.abort();
        return;
      }
      if (behavior === "owned") {
        await route.fulfill({
          status: 409,
          json: { code: "workspace_already_owned" },
        });
        return;
      }
      await route.fulfill({ status: 201, json: saved });
    }
  });
  return {
    commands,
    next: (behavior: "lost" | "limited" | "owned" | "hold") => {
      next = behavior;
      if (behavior === "hold")
        held = new Promise<void>((resolve) => {
          release = resolve;
        });
    },
    release: () => release?.(),
    switchAccount: () => {
      email = "other@example.com";
      saved = null;
    },
    expire: () => {
      signedIn = false;
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280]) {
    test(`create and reopen ${locale} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      const state = await fixture(page);
      await page.goto("/account");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await page
        .getByRole("link", {
          name: locale === "en" ? "Workspace" : "مساحة العمل",
        })
        .click();
      const field = page.getByLabel(
        locale === "en" ? "Workspace name" : "اسم مساحة العمل",
      );
      const submit = page.getByRole("button", {
        name: locale === "en" ? "Create workspace" : "إنشاء مساحة العمل",
      });
      await submit.click();
      await expect(field).toBeFocused();
      await expect(field).toHaveAttribute("aria-invalid", "true");
      await field.fill(locale === "en" ? "Clinic" : "عيادة");
      await submit.click();
      await expect(
        page.getByRole("heading", {
          name: locale === "en" ? "Workspace saved" : "تم حفظ مساحة العمل",
        }),
      ).toBeFocused();
      expect(state.commands[0].body.default_locale).toBe(locale);
      await page.reload();
      await expect(page.getByText(workspace.id)).toBeVisible();
      await expect(submit).toHaveCount(0);
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
    });
  }
}

test("lost confirmation retries the frozen command after a language switch", async ({
  page,
}) => {
  const state = await fixture(page);
  state.next("hold");
  await page.goto("/account/workspace");
  await page.getByLabel("Workspace name").fill("Clinic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect.poll(() => state.commands.length).toBe(1);
  await page.getByRole("button", { name: "العربية" }).click();
  state.release();
  await expect(page.getByText("Clinic", { exact: true })).toBeVisible();
  expect(state.commands[0].body.default_locale).toBe("en");
});

for (const locale of ["en", "ar"] as const) {
  test(`lost confirmation and retry in ${locale}`, async ({ page }) => {
    const state = await fixture(page);
    state.next("lost");
    await page.goto("/account/workspace");
    await page
      .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
      .click();
    await page
      .getByLabel(locale === "en" ? "Workspace name" : "اسم مساحة العمل")
      .fill("Clinic");
    await page
      .getByRole("button", {
        name: locale === "en" ? "Create workspace" : "إنشاء مساحة العمل",
      })
      .click();
    await page
      .getByRole("button", {
        name: locale === "en" ? "Retry" : "إعادة المحاولة",
      })
      .click();
    await expect(page.getByText(workspace.id)).toBeVisible();
    expect(state.commands).toHaveLength(2);
    expect(state.commands[1]).toEqual(state.commands[0]);
    await page.reload();
    await expect(page.getByText(workspace.id)).toBeVisible();
  });
}

test("rate limit cooldown and ownership conflict recover", async ({ page }) => {
  const state = await fixture(page);
  state.next("limited");
  await page.goto("/account/workspace");
  await page.getByLabel("Workspace name").fill("Clinic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  const retry = page.getByRole("button", { name: "Retry" });
  await expect(retry).toBeDisabled();
  await expect(retry).toBeEnabled();
  state.next("owned");
  await retry.click();
  await expect(page.getByText(workspace.id)).toBeVisible();
  expect(state.commands[1]).toEqual(state.commands[0]);
  await expect(
    page.getByRole("button", { name: "Create workspace" }),
  ).toHaveCount(0);
});

test("private deep link requires sign-in", async ({ page }) => {
  const state = await fixture(page);
  state.expire();
  await page.goto("/account/workspace");
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByLabel("Workspace name")).toHaveCount(0);
});

test("page hide and account switch conceal private workspace", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Workspace name").fill("Clinic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByText(workspace.id)).toBeVisible();
  await page.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pagehide")),
  );
  await expect(page.getByText(workspace.id)).toHaveCount(0);
  state.switchAccount();
  await page.evaluate(() =>
    window.dispatchEvent(
      new PageTransitionEvent("pageshow", { persisted: true }),
    ),
  );
  await expect(page.getByLabel("Workspace name")).toBeVisible();
  await expect(page.getByText(workspace.id)).toHaveCount(0);
  await expect(page.getByLabel("Workspace name")).toHaveValue("");
  expect(
    await page.evaluate(() =>
      JSON.stringify({ ...localStorage, ...sessionStorage }),
    ),
  ).not.toContain("Clinic");
});

test("revalidation hides details until both reads succeed", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Workspace name").fill("Clinic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page.getByText(workspace.id)).toBeVisible();
  let release: (() => void) | undefined;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route("**/v1/workspaces/owned", async (route) => {
    await hold;
    await route.fulfill({ status: 503, json: { code: "service_unavailable" } });
  });
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByText(workspace.id)).toHaveCount(0);
  release?.();
  await expect(page.getByRole("alert")).toBeVisible();
  await page.unroute("**/v1/workspaces/owned");
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText(workspace.id)).toBeVisible();
  state.expire();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByText(workspace.id)).toHaveCount(0);
});

test("obsolete pending submission cannot reveal a previous account", async ({
  page,
}) => {
  const state = await fixture(page);
  state.next("hold");
  await page.goto("/account/workspace");
  await page.getByLabel("Workspace name").fill("Clinic");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect.poll(() => state.commands.length).toBe(1);
  state.switchAccount();
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
  await expect(page.getByLabel("Workspace name")).toHaveValue("");
  state.release();
  await expect(page.getByText(workspace.id)).toHaveCount(0);
});
