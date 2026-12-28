import { expect, test, type Page } from "@playwright/test";
import {
  type WebhookEndpoint,
  type WebhookEventType,
  webhookEventName,
  webhookEventTypes,
} from "../src/workspaces/webhookApi";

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

const base = "/v1/webhook_endpoints";
const secret = (generation: number) => "whsec_" + String(generation).repeat(43);

test("deal and pipeline webhook choices are bilingual", async ({ page }) => {
  await fixture(page);
  await page.goto("/account/workspace");
  const section = page.locator("section.workspace-webhooks");
  for (const event of [
    "deal.created",
    "deal.stage_changed",
    "pipeline.updated",
    "follow_up.created",
    "follow_up.updated",
    "follow_up.completed",
    "follow_up.cancelled",
  ] as const) {
    expect(webhookEventTypes).toContain(event);
    await expect(
      section.getByLabel(webhookEventName("en", event)),
    ).toBeVisible();
  }
  await page.getByRole("button", { name: "العربية", exact: true }).click();
  for (const event of [
    "deal.created",
    "deal.stage_changed",
    "pipeline.updated",
    "follow_up.created",
    "follow_up.updated",
    "follow_up.completed",
    "follow_up.cancelled",
  ] as const) {
    await expect(
      section.getByLabel(webhookEventName("ar", event)),
    ).toBeVisible();
  }
});

async function fixture(page: Page) {
  const rows: WebhookEndpoint[] = [];
  let owner = true;
  let lose = false;
  let hold = false;
  let rateLimitNext = false;
  let started: (() => void) | undefined;
  let release: (() => void) | undefined;
  let waiting: Promise<void> | undefined;
  const keys: string[] = [];
  const retries = new Map<string, WebhookEndpoint>();
  let sequence = 0;

  function create(label: string, url: string, event_types: WebhookEventType[]) {
    sequence++;
    const row: WebhookEndpoint = {
      id: "10000000-0000-4000-8000-" + String(sequence).padStart(12, "0"),
      workspace_id: workspace.id,
      label,
      url,
      event_types,
      status: "active",
      signing_secret_prefix: "whsec_" + String(sequence).repeat(6),
      signing_secret_overlap_until: null,
      created_at: workspace.created_at,
      updated_at: workspace.updated_at,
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
    await route.fulfill({
      json: { results: [], next: null, previous: null },
    });
  });

  await page.route("**/v1/webhook_endpoints**", async (route) => {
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

    if (rateLimitNext) {
      rateLimitNext = false;
      await route.fulfill({
        status: 429,
        headers: { "Retry-After": "1" },
        json: {
          type: "/errors/rate_limited",
          title: "Too many requests",
          status: 429,
          code: "rate_limited",
          detail: "Rate limit exceeded.",
          request_id: "00000000-0000-4000-8000-000000000001",
          errors: [],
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
        json: retries.get(key),
      });
      return;
    }

    const action = url.pathname.split("/").at(-1);
    const id = url.pathname.split("/").at(-2);
    let result: WebhookEndpoint;
    let status = 200;

    if (url.pathname === base) {
      const body = request.postDataJSON() as {
        label: string;
        url: string;
        event_types: WebhookEventType[];
      };
      result = create(body.label, body.url, body.event_types);
      status = 201;
    } else {
      const target = rows.find((row) => row.id === id)!;
      if (action === "disable") {
        target.status = "disabled";
        await route.fulfill({ status: 200, json: target });
        return;
      }
      if (action === "enable") {
        target.status = "active";
        await route.fulfill({ status: 200, json: target });
        return;
      }
      sequence++;
      target.signing_secret_prefix = "whsec_" + String(sequence).repeat(6);
      target.signing_secret_overlap_until = "2026-12-24T10:00:00Z";
      result = target;
    }

    if (key) retries.set(key, { ...result });
    const response = { ...result, signing_secret: secret(sequence) };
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
    await route.fulfill({ status, json: response }).catch(() => {});
  });

  return {
    keys,
    seed: () => {
      for (let i = 0; i < 26; i++)
        create("Endpoint " + i, "https://hooks.example.com/e/" + i, [
          "workspace.updated",
        ]);
    },
    lose: () => {
      lose = true;
    },
    rateLimit: () => {
      rateLimitNext = true;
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
  for (const width of [320, 1280] as const) {
    test(`webhook lifecycle ${locale} @ ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 });
      const state = await fixture(page);
      await page.goto("/account/workspace");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();

      const section = page.locator("section.workspace-webhooks");
      const copy =
        locale === "en"
          ? {
              heading: "Webhook endpoints",
              label: "Endpoint label",
              url: "Destination URL (HTTPS)",
              event: "Workspace updated",
              create: "Create endpoint",
              rotate: "Rotate secret",
              disable: "Disable",
              enable: "Enable",
              confirm: "Confirm",
              dismiss: "Dismiss secret",
              disabled: "Disabled",
              active: "Active",
            }
          : {
              heading: "نقاط نهاية الويب هوك",
              label: "اسم نقطة النهاية",
              url: "رابط الوجهة (HTTPS)",
              event: "تحديث مساحة العمل",
              create: "إنشاء نقطة نهاية",
              rotate: "تدوير السر",
              disable: "تعطيل",
              enable: "تفعيل",
              confirm: "تأكيد",
              dismiss: "إخفاء السر",
              disabled: "معطّل",
              active: "نشط",
            };

      await expect(
        section.getByRole("heading", { name: copy.heading }),
      ).toBeVisible();
      await section.getByLabel(copy.label).fill("CRM Sync");
      await section
        .getByLabel(copy.url)
        .fill("https://hooks.example.com/modora");
      await section.getByLabel(copy.event).check();
      await section.getByRole("button", { name: copy.create }).click();

      await expect(section.locator("code")).toHaveText(secret(1));
      expect(
        await page.evaluate(() =>
          JSON.stringify({ ...localStorage, ...sessionStorage }),
        ),
      ).not.toContain(secret(1));
      await section.getByRole("button", { name: copy.dismiss }).click();
      await expect(section.locator("code")).toHaveCount(0);

      await section.getByRole("button", { name: copy.rotate }).click();
      await expect(
        section.getByRole("heading", { name: /CRM Sync/ }),
      ).toBeFocused();
      await section.getByRole("button", { name: copy.confirm }).click();
      await expect(section.locator("code")).toHaveText(secret(2));
      await expect(
        section.getByText("2026-12-24T10:00:00Z").first(),
      ).toBeVisible();

      await section.getByRole("button", { name: copy.disable }).click();
      await section.getByRole("button", { name: copy.confirm }).click();
      await expect(section.locator("code")).toHaveCount(0);
      await expect(section.getByText(new RegExp(copy.disabled))).toBeVisible();

      await section.getByRole("button", { name: copy.enable }).click();
      await expect(section.getByText(new RegExp(copy.active))).toBeVisible();

      await page.reload();
      await expect(
        section.getByRole("heading", { name: copy.heading }),
      ).toBeVisible();
      await expect(section.locator("code")).toHaveCount(0);
      expect(state.keys).toHaveLength(2);
    });
  }
}

test("webhook pagination, lost response retry, and rate-limit cooldown", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  const section = page.locator("section.workspace-webhooks");

  await section.getByLabel("Endpoint label").fill("CRM Sync");
  await section
    .getByLabel("Destination URL (HTTPS)")
    .fill("https://hooks.example.com/modora");
  await section.getByLabel("Workspace updated").check();
  state.lose();
  await section.getByRole("button", { name: "Create endpoint" }).click();
  await section.getByRole("button", { name: "Retry the same request" }).click();
  await expect(section.getByText(/already completed/)).toBeVisible();
  expect(state.keys[0]).toBe(state.keys[1]);
  await expect(section.locator("code")).toHaveCount(0);

  await section.getByLabel("Endpoint label").fill("Rate Limited");
  await section
    .getByLabel("Destination URL (HTTPS)")
    .fill("https://hooks.example.com/limited");
  await section.getByLabel("Workspace created").check();
  state.rateLimit();
  await section.getByRole("button", { name: "Create endpoint" }).click();
  await expect(
    section.getByText(/Please wait before trying again/),
  ).toBeVisible();
  await section
    .getByRole("button", { name: "Discard attempt and refresh" })
    .click();

  state.seed();
  await page.reload();
  await section.getByRole("button", { name: "Next page" }).click();
  await expect(
    section.getByRole("button", { name: "Previous page" }),
  ).toBeEnabled();
  await section.getByRole("button", { name: "Previous page" }).click();
  await expect(
    section.getByRole("button", { name: "Next page" }),
  ).toBeEnabled();
});

test("webhook secret wipes on visibilitychange, pagehide, and authority loss", async ({
  page,
  context,
}) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  const state = await fixture(page);
  await page.goto("/account/workspace");
  const section = page.locator("section.workspace-webhooks");

  await section.getByLabel("Endpoint label").fill("CRM Sync");
  await section
    .getByLabel("Destination URL (HTTPS)")
    .fill("https://hooks.example.com/modora");
  await section.getByLabel("Workspace updated").check();
  await section.getByRole("button", { name: "Create endpoint" }).click();
  await expect(section.locator("code")).toHaveText(secret(1));

  await section.getByRole("button", { name: "Copy secret" }).click();
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    secret(1),
  );

  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(section.locator("code")).toHaveCount(0);

  state.loseAuthority();
  await page.evaluate(() => {
    Reflect.deleteProperty(document, "visibilityState");
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(
    section.getByRole("heading", { name: "Webhook endpoints" }),
  ).toHaveCount(0);
});
