import { expect, test, type Page } from "@playwright/test";
import type { Credential, Scope } from "../src/workspaces/credentialApi";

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
const base = "/v1/api_credentials";
const secret = (generation: number) => "mdc_" + String(generation).repeat(43);

async function fixture(page: Page) {
  const rows: Credential[] = [];
  let owner = true;
  let lose = false;
  let hold = false;
  let started: (() => void) | undefined;
  let release: (() => void) | undefined;
  let waiting: Promise<void> | undefined;
  const keys: string[] = [];
  const retries = new Map<string, Credential>();
  let sequence = 0;
  function create(label: string, scopes: Scope[]) {
    sequence++;
    const row: Credential = {
      id: "00000000-0000-4000-8000-" + String(sequence).padStart(12, "0"),
      workspace_id: workspace.id,
      label,
      scopes,
      status: "active",
      created_at: workspace.created_at,
      updated_at: workspace.updated_at,
      expires_at: "2027-03-23T10:00:00Z",
      revoked_at: null,
    };
    rows.push(row);
    return row;
  }
  await page.route("**/v1/identity/sessions/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({
      json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
    });
  });
  await page.route("**/v1/workspaces/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/owned"))
      await route.fulfill({ json: { workspace: owner ? workspace : null } });
    else
      await route.fulfill({
        json: workspace,
        headers: { ETag: '"workspace-v1:fixture"' },
      });
  });
  await page.route("**/v1/api_credentials**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (request.method() === "GET") {
      const second = url.searchParams.get("cursor") === "next";
      const paged = rows.length > 25;
      await route.fulfill({
        json: {
          results: paged ? (second ? rows.slice(25) : rows.slice(0, 25)) : rows,
          next:
            paged && !second
              ? url.origin + base + "?limit=25&cursor=next"
              : null,
          previous: second
            ? url.origin + base + "?limit=25&cursor=previous"
            : null,
        },
      });
      return;
    }
    const key = request.headers()["idempotency-key"];
    if (key) keys.push(key);
    if (key && retries.has(key)) {
      await route.fulfill({
        status: 200,
        headers: { "Idempotent-Replayed": "true" },
        json: { ...retries.get(key), secret: null },
      });
      return;
    }
    const action = url.pathname.split("/").at(-1);
    const id = url.pathname.split("/").at(-2);
    const body = request.postDataJSON() as { label: string; scopes: Scope[] };
    let result: Credential;
    if (url.pathname === base) result = create(body.label, body.scopes);
    else {
      const old = rows.find((row) => row.id === id)!;
      old.status = "revoked";
      old.revoked_at = workspace.updated_at;
      if (action === "revoke") {
        await route.fulfill({ json: old });
        return;
      }
      result = create(old.label, old.scopes);
    }
    if (key) retries.set(key, result);
    const response = { ...result, secret: secret(sequence) };
    if (lose) {
      lose = false;
      await route.abort();
      return;
    }
    if (hold) {
      hold = false;
      started?.();
      await waiting;
    }
    await route.fulfill({ status: 201, json: response }).catch(() => {});
  });
  return {
    keys,
    seed: () => {
      for (let i = 0; i < 26; i++)
        create("Integration " + i, ["workspace_settings:read"]);
    },
    lose: () => {
      lose = true;
    },
    hold: () => {
      hold = true;
      waiting = new Promise<void>((resolve) => {
        release = resolve;
      });
      return new Promise<void>((resolve) => {
        started = resolve;
      });
    },
    release: () => release?.(),
    loseAuthority: () => {
      owner = false;
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  test("credential lifecycle " + locale, async ({ page }) => {
    const state = await fixture(page);
    await page.goto("/account/workspace");
    await page
      .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
      .click();
    const copy =
      locale === "en"
        ? {
            heading: "API credentials",
            label: "Credential label",
            read: "Read workspace settings",
            followUpRead: "Read sales follow-ups",
            followUpWrite: "Create and manage sales follow-ups",
            followUpComplete: "Complete assigned sales follow-ups",
            issue: "Issue credential",
            rotate: "Rotate",
            revoke: "Revoke",
            confirm: "Confirm",
            dismiss: "Dismiss secret",
          }
        : {
            heading: "بيانات اعتماد API",
            label: "اسم بيانات الاعتماد",
            read: "قراءة إعدادات مساحة العمل",
            followUpRead: "قراءة متابعات المبيعات",
            followUpWrite: "إنشاء وإدارة متابعات المبيعات",
            followUpComplete: "إكمال متابعات المبيعات المسندة",
            issue: "إصدار بيانات اعتماد",
            rotate: "تدوير",
            revoke: "إلغاء الاعتماد",
            confirm: "تأكيد",
            dismiss: "إخفاء السر",
          };
    await expect(
      page.getByRole("heading", { name: copy.heading }),
    ).toBeVisible();
    await expect(page.getByLabel(copy.followUpRead)).toBeVisible();
    await expect(page.getByLabel(copy.followUpWrite)).toBeVisible();
    await expect(page.getByLabel(copy.followUpComplete)).toBeVisible();
    await page.getByLabel(copy.label).fill("Integration");
    await page.getByLabel(copy.read).check();
    await page.getByRole("button", { name: copy.issue }).click();
    await expect(page.locator("code")).toHaveText(secret(1));
    expect(
      await page.evaluate(() =>
        JSON.stringify({ ...localStorage, ...sessionStorage }),
      ),
    ).not.toContain(secret(1));
    await page.getByRole("button", { name: copy.dismiss }).click();
    await page.getByRole("button", { name: copy.rotate }).click();
    await expect(
      page.getByRole("heading", { name: /Integration/ }),
    ).toBeFocused();
    await page.getByRole("button", { name: copy.confirm }).click();
    await expect(page.locator("code")).toHaveText(secret(2));
    await page.getByRole("button", { name: copy.revoke }).click();
    await page.getByRole("button", { name: copy.confirm }).click();
    await expect(page.locator("code")).toHaveCount(0);
    await page.reload();
    await expect(
      page.getByRole("heading", { name: copy.heading }),
    ).toBeVisible();
    await expect(page.locator("code")).toHaveCount(0);
    expect(state.keys).toHaveLength(2);
  });
}

test("pagination and lost response retry", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Credential label").fill("Integration");
  await page.getByLabel("Read workspace settings").check();
  state.lose();
  await page.getByRole("button", { name: "Issue credential" }).click();
  await page.getByRole("button", { name: "Retry the same request" }).click();
  await expect(page.getByText(/already completed/)).toBeVisible();
  expect(state.keys[0]).toBe(state.keys[1]);
  await expect(page.locator("code")).toHaveCount(0);
  state.seed();
  await page.reload();
  await page.getByRole("button", { name: "Next page" }).click();
  await expect(
    page.getByRole("button", { name: "Previous page" }),
  ).toBeEnabled();
  await page.getByRole("button", { name: "Previous page" }).click();
  await expect(page.getByRole("button", { name: "Next page" })).toBeEnabled();
});

test("authority loss fences a delayed secret", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Credential label").fill("Integration");
  await page.getByLabel("Read workspace settings").check();
  const started = state.hold();
  await page.getByRole("button", { name: "Issue credential" }).click();
  await started;
  state.loseAuthority();
  await page.evaluate(() =>
    window.dispatchEvent(new Event("workspace-authority-lost")),
  );
  await expect(
    page.getByRole("heading", { name: "API credentials" }),
  ).toHaveCount(0);
  state.release();
  await expect(page.locator("code")).toHaveCount(0);
});

test("page hide clears the disclosed secret", async ({ page }) => {
  await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Credential label").fill("Integration");
  await page.getByLabel("Read workspace settings").check();
  await page.getByRole("button", { name: "Issue credential" }).click();
  await expect(page.locator("code")).toHaveText(secret(1));
  await page.evaluate(() =>
    window.dispatchEvent(new PageTransitionEvent("pagehide")),
  );
  await expect(page.locator("code")).toHaveCount(0);
});

test("visibility loss clears a disclosed secret and requires revalidation", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Credential label").fill("Integration");
  await page.getByLabel("Read workspace settings").check();
  await page.getByRole("button", { name: "Issue credential" }).click();
  await expect(page.locator("code")).toHaveText(secret(1));
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page.locator("code")).toHaveCount(0);
  state.loseAuthority();
  await page.evaluate(() => {
    Reflect.deleteProperty(document, "visibilityState");
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(
    page.getByRole("heading", { name: "API credentials" }),
  ).toHaveCount(0);
});

test("copy and dismiss a one-time secret", async ({ page, context }) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await fixture(page);
  await page.goto("/account/workspace");
  await page.getByLabel("Credential label").fill("Integration");
  await page.getByLabel("Read workspace settings").check();
  await page.getByRole("button", { name: "Issue credential" }).click();
  await page.getByRole("button", { name: "Copy secret" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    secret(1),
  );
  await page.getByRole("button", { name: "Dismiss secret" }).click();
  await expect(page.locator("code")).toHaveCount(0);
});
