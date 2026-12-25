import { expect, test, type Page } from "@playwright/test";
import type {
  DeliveryStatus,
  WebhookDeliveryDetail,
  WebhookDeliverySummary,
} from "../src/workspaces/webhookDeliveryApi";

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

const base = "/v1/webhook_deliveries";

async function fixture(page: Page) {
  const rows: WebhookDeliverySummary[] = [
    {
      id: "20000000-0000-4000-8000-000000000001",
      workspace_id: workspace.id,
      event_id: "30000000-0000-4000-8000-000000000001",
      event_type: "workspace.updated",
      endpoint_id: "10000000-0000-4000-8000-000000000001",
      endpoint_label: "CRM Sync",
      status: "exhausted",
      attempt_count: 5,
      next_retry_at: null,
      last_attempt_at: "2026-12-23T14:00:00Z",
      created_at: "2026-12-23T12:00:00Z",
      updated_at: "2026-12-23T14:00:00Z",
    },
    {
      id: "20000000-0000-4000-8000-000000000002",
      workspace_id: workspace.id,
      event_id: "30000000-0000-4000-8000-000000000002",
      event_type: "workspace.created",
      endpoint_id: "10000000-0000-4000-8000-000000000002",
      endpoint_label: "Analytics",
      status: "pending",
      attempt_count: 0,
      next_retry_at: "2026-12-23T14:05:00Z",
      last_attempt_at: null,
      created_at: "2026-12-23T13:00:00Z",
      updated_at: "2026-12-23T13:00:00Z",
    },
  ];

  let owner = true;
  let lose = false;
  let rateLimitNext = false;
  const keys: string[] = [];
  const replays = new Map<string, WebhookDeliverySummary>();
  const lastQueries: URLSearchParams[] = [];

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
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/webhook_endpoints**", async (route) => {
    await route.fulfill({ json: { results: [], next: null, previous: null } });
  });

  await page.route("**/v1/webhook_deliveries**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());

    if (request.method() === "GET" && url.pathname === base) {
      lastQueries.push(new URLSearchParams(url.searchParams));
      const statusFilter = url.searchParams.get(
        "status",
      ) as DeliveryStatus | null;
      const eventFilter = url.searchParams.get("event_type");
      const endpointFilter = url.searchParams.get("endpoint_id");
      const filtered = rows.filter(
        (row) =>
          (!statusFilter || row.status === statusFilter) &&
          (!eventFilter || row.event_type === eventFilter) &&
          (!endpointFilter || row.endpoint_id === endpointFilter),
      );
      const second = url.searchParams.get("cursor") === "next";
      const paged = filtered.length > 25;
      await route.fulfill({
        json: {
          results: paged
            ? second
              ? filtered.slice(25)
              : filtered.slice(0, 25)
            : filtered,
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

    if (request.method() === "GET") {
      const id = url.pathname.split("/").at(-1);
      const target = rows.find((row) => row.id === id)!;
      const detail: WebhookDeliveryDetail = {
        ...target,
        attempts: [
          {
            attempt_number: 1,
            started_at: "2026-12-23T12:00:01Z",
            finished_at: "2026-12-23T12:00:02Z",
            response_status: 500,
            error_code: "http_error",
            duration_ms: 124,
            request_id: "b3e0c7a2-0000-4000-8000-000000000001",
          },
        ],
      };
      await route.fulfill({ json: detail });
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
          request_id: "00000000-0000-4000-8000-000000000009",
          errors: [],
        },
      });
      return;
    }

    const key = request.headers()["idempotency-key"];
    if (key) keys.push(key);
    if (key && replays.has(key)) {
      await route.fulfill({
        status: 202,
        headers: { "Idempotent-Replayed": "true" },
        json: replays.get(key),
      });
      return;
    }

    const id = url.pathname.split("/").at(-2);
    const target = rows.find((row) => row.id === id)!;
    target.status = "pending";
    if (key) replays.set(key, { ...target });
    if (lose) {
      lose = false;
      await route.abort();
      return;
    }
    await route.fulfill({ status: 202, json: target });
  });

  return {
    keys,
    lastQueries,
    seed: () => {
      for (let i = 3; i <= 28; i++) {
        rows.push({
          id: "20000000-0000-4000-8000-" + String(i).padStart(12, "0"),
          workspace_id: workspace.id,
          event_id: "30000000-0000-4000-8000-" + String(i).padStart(12, "0"),
          event_type: "workspace.updated",
          endpoint_id: "10000000-0000-4000-8000-000000000001",
          endpoint_label: "CRM Sync " + i,
          status: "succeeded",
          attempt_count: 1,
          next_retry_at: null,
          last_attempt_at: "2026-12-23T14:00:00Z",
          created_at: "2026-12-23T12:00:00Z",
          updated_at: "2026-12-23T14:00:00Z",
        });
      }
    },
    lose: () => {
      lose = true;
    },
    rateLimit: () => {
      rateLimitNext = true;
    },
    loseAuthority: () => {
      owner = false;
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280] as const) {
    test(`delivery inspection and replay ${locale} @ ${width}px`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      const state = await fixture(page);
      await page.goto("/account/workspace");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();

      const section = page.locator("section.workspace-webhook-deliveries");
      const copy =
        locale === "en"
          ? {
              heading: "Webhook deliveries",
              statusFilter: "Delivery status",
              applyFilters: "Filter deliveries",
              inspect: "Inspect attempts",
              replay: "Replay delivery",
              confirm: "Confirm",
              replayed: "Delivery queued for replay.",
              closeDetail: "Close attempts",
            }
          : {
              heading: "عمليات تسليم الويب هوك",
              statusFilter: "حالة التسليم",
              applyFilters: "تصفية عمليات التسليم",
              inspect: "عرض المحاولات",
              replay: "إعادة الإرسال",
              confirm: "تأكيد",
              replayed: "تمت جدولة إعادة إرسال التسليم.",
              closeDetail: "إغلاق المحاولات",
            };

      await expect(
        section.getByRole("heading", { name: copy.heading }),
      ).toBeVisible();
      await section.getByLabel(copy.statusFilter).selectOption("exhausted");
      await section.getByRole("button", { name: copy.applyFilters }).click();

      await expect(section.getByText("CRM Sync")).toBeVisible();
      await expect(section.getByText("Analytics")).toHaveCount(0);

      await section.getByRole("button", { name: copy.inspect }).click();
      await expect(
        section.getByText("b3e0c7a2-0000-4000-8000-000000000001"),
      ).toBeVisible();
      await section.getByRole("button", { name: copy.closeDetail }).click();

      await section.getByRole("button", { name: copy.replay }).click();
      await expect(
        section.getByRole("heading", { name: /CRM Sync/ }),
      ).toBeFocused();
      await section.getByRole("button", { name: copy.confirm }).click();
      await expect(section.getByText(copy.replayed)).toBeVisible();
      expect(state.keys).toHaveLength(1);
    });
  }
}

test("delivery replay idempotent retry, pagination, and authority loss", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  const section = page.locator("section.workspace-webhook-deliveries");

  state.lose();
  await section.getByRole("button", { name: "Replay delivery" }).click();
  await section.getByRole("button", { name: "Confirm" }).click();
  await section.getByRole("button", { name: "Retry the same request" }).click();
  await expect(section.getByText(/already queued/)).toBeVisible();
  expect(state.keys[0]).toBe(state.keys[1]);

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

  state.loseAuthority();
  await page.evaluate(() =>
    window.dispatchEvent(new Event("workspace-authority-lost")),
  );
  await expect(
    section.getByRole("heading", { name: "Webhook deliveries" }),
  ).toHaveCount(0);
});
