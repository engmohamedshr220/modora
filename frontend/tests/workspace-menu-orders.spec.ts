import { expect, test, type Page } from "@playwright/test";
import type { MenuItem } from "../src/workspaces/menuApi";
import type { OrderRecord } from "../src/workspaces/ordersApi";
import type { PublicMenuItem } from "../src/public/publicOrderApi";

const workspace = {
  id: "p1100000-0000-4000-8000-000000000001",
  name: "Cairo Roasters",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};

function makeMenuItem(overrides: Partial<MenuItem> = {}): MenuItem {
  return {
    id: overrides.id ?? "mi000000-0000-4000-8000-000000000001",
    name_en: "Flat White",
    name_ar: "فلات وايت",
    description_en: "Double ristretto with velvety milk",
    description_ar: "إسبريسو مزدوج مع حليب مخملي",
    category_en: "Coffee",
    category_ar: "قهوة",
    display_order: 1,
    price_minor: 6500,
    currency: "EGP",
    status: "published",
    is_available: true,
    location_id: null,
    branch_id: null,
    department_id: null,
    version: 1,
    published_at: "2026-12-27T11:00:00Z",
    archived_at: null,
    created_at: "2026-12-27T10:00:00Z",
    updated_at: "2026-12-27T11:00:00Z",
    ...overrides,
  };
}

function makeOrder(overrides: Partial<OrderRecord> = {}): OrderRecord {
  return {
    id: overrides.id ?? "ord00000-0000-4000-8000-000000000001",
    order_number: overrides.order_number ?? "ORD-2026-000001",
    status: "submitted",
    source: "dashboard",
    currency: "EGP",
    subtotal_minor: 13000,
    total_minor: 13000,
    item_count: 2,
    customer_id: null,
    guest_name: "Sara Ahmed",
    guest_phone: "+201000000000",
    guest_email: "sara@example.com",
    notes: "No sugar",
    location_id: null,
    branch_id: null,
    department_id: null,
    billing_record_id: null,
    line_items: [
      {
        id: "li-1",
        menu_item_id: "mi000000-0000-4000-8000-000000000001",
        name_en_snapshot: "Flat White",
        name_ar_snapshot: "فلات وايت",
        unit_price_minor_snapshot: 6500,
        quantity: 2,
        line_total_minor: 13000,
        currency: "EGP",
        sort_order: 0,
      },
    ],
    submitted_at: "2026-12-27T12:10:00Z",
    confirmed_at: null,
    preparing_at: null,
    ready_at: null,
    completed_at: null,
    cancelled_at: null,
    cancellation_reason: "",
    version: 1,
    created_at: "2026-12-27T12:10:00Z",
    updated_at: "2026-12-27T12:10:00Z",
    ...overrides,
  };
}

type WorkspaceMockOptions = {
  ordersEntitled?: boolean;
  menuItems?: MenuItem[];
  orders?: OrderRecord[];
};

async function mockWorkspaceApis(
  page: Page,
  options: WorkspaceMockOptions = {},
) {
  const state = {
    ordersEntitled: options.ordersEntitled ?? true,
    menuItems: (options.menuItems ?? []).map((item) => ({ ...item })),
    orders: (options.orders ?? []).map((order) => ({ ...order })),
    seq: 1,
    orderSubmitKeys: [] as Array<string | null>,
    failNextOrderSubmit: false,
    failNextMenuPatch412: false,
    denyOrdersAfterFirst: false,
    ordersGetCount: 0,
    menuIfMatches: [] as Array<string | null>,
    menuTransitionBodies: [] as Array<{
      action: string;
      body: string | null;
      contentType: string | null;
    }>,
    orderTransitions: [] as Array<{
      id: string;
      action: string;
      ifMatch: string | null;
      reason?: string;
    }>,
  };

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const { pathname, searchParams } = url;
    const method = request.method();

    if (pathname === "/v1/identity/sessions/current") {
      return route.fulfill({
        json: {
          account: { email: "owner@example.com" },
          idle_expires_at: "2099-01-01T00:15:00Z",
          absolute_expires_at: "2099-01-01T08:00:00Z",
          server_time: "2099-01-01T00:00:00Z",
        },
      });
    }
    if (pathname === "/v1/identity/sessions/csrf") {
      return route.fulfill({ json: { csrf_token: "synthetic-csrf" } });
    }
    if (pathname === "/v1/workspaces/owned") {
      return route.fulfill({ json: { workspace } });
    }
    if (pathname === "/v1/workspaces/current") {
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
        },
      });
    }
    if (pathname === "/v1/workspaces/accessible") {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname === "/v1/workspace_plan_access") {
      return route.fulfill({
        json: {
          workspace_id: workspace.id,
          plan_tier: "pro",
          commercial_status: "active",
          commercial_notice: { en: "", ar: "" },
          version: "v1",
          limit_reached: false,
          upgrade_needed: false,
          modules: [
            {
              module_code: "orders",
              label: { en: "Orders & Menu", ar: "الطلبات والقائمة" },
              is_enabled: state.ordersEntitled,
              unit_limit: null,
              current_usage: null,
              remaining_units: null,
              usage_status: state.ordersEntitled ? "unlimited" : "disabled",
              limit_reached: false,
              upgrade_needed: false,
            },
          ],
        },
      });
    }

    // Menu endpoints
    if (pathname === "/v1/menu_items" && method === "GET") {
      if (!state.ordersEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      let filtered = [...state.menuItems];
      const st = searchParams.get("status");
      if (st) filtered = filtered.filter((item) => item.status === st);
      const avail = searchParams.get("is_available");
      if (avail === "true")
        filtered = filtered.filter((item) => item.is_available);
      if (avail === "false")
        filtered = filtered.filter((item) => !item.is_available);
      return route.fulfill({
        json: { items: filtered, next_cursor: null },
      });
    }
    if (pathname === "/v1/menu_items" && method === "POST") {
      const body = request.postDataJSON() as Partial<MenuItem>;
      const id = `mi000000-0000-4000-8000-${String(100 + state.seq++).padStart(12, "0")}`;
      const created = makeMenuItem({
        ...body,
        id,
        status: "draft",
        version: 1,
        published_at: null,
        archived_at: null,
      });
      state.menuItems.push(created);
      return route.fulfill({
        status: 201,
        headers: { ETag: `"${created.version}"` },
        json: created,
      });
    }
    const menuItemMatch = pathname.match(
      /^\/v1\/menu_items\/([^/]+)(?:\/(publish|unpublish|archive))?$/,
    );
    if (menuItemMatch) {
      const itemId = decodeURIComponent(menuItemMatch[1]);
      const action = menuItemMatch[2];
      const index = state.menuItems.findIndex((row) => row.id === itemId);
      if (index === -1) {
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
      const item = state.menuItems[index];
      if (method === "GET" && !action) {
        return route.fulfill({
          headers: { ETag: `"${item.version}"` },
          json: item,
        });
      }
      if (method === "PATCH" && !action) {
        state.menuIfMatches.push(request.headers()["if-match"] ?? null);
        if (state.failNextMenuPatch412) {
          state.failNextMenuPatch412 = false;
          return route.fulfill({
            status: 412,
            json: { code: "precondition_failed" },
          });
        }
        const patch = request.postDataJSON() as Partial<MenuItem>;
        const updated: MenuItem = {
          ...item,
          ...patch,
          version: item.version + 1,
          updated_at: "2026-12-27T12:30:00Z",
        };
        state.menuItems[index] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
      if (method === "POST" && action) {
        state.menuIfMatches.push(request.headers()["if-match"] ?? null);
        state.menuTransitionBodies.push({
          action,
          body: request.postData(),
          contentType: request.headers()["content-type"] ?? null,
        });
        const updated: MenuItem = {
          ...item,
          status:
            action === "publish"
              ? "published"
              : action === "unpublish"
                ? "draft"
                : "archived",
          published_at:
            action === "publish"
              ? "2026-12-27T12:35:00Z"
              : action === "unpublish"
                ? null
                : item.published_at,
          archived_at: action === "archive" ? "2026-12-27T12:40:00Z" : null,
          version: item.version + 1,
          updated_at: "2026-12-27T12:40:00Z",
        };
        state.menuItems[index] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
    }

    // Orders endpoints
    if (pathname === "/v1/orders" && method === "GET") {
      state.ordersGetCount += 1;
      if (!state.ordersEntitled) {
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      }
      if (state.denyOrdersAfterFirst && state.ordersGetCount > 1) {
        return route.fulfill({
          status: 403,
          json: { code: "permission_denied" },
        });
      }
      let filtered = [...state.orders];
      const st = searchParams.get("status");
      if (st) filtered = filtered.filter((order) => order.status === st);
      return route.fulfill({
        json: { items: filtered, next_cursor: null },
      });
    }
    if (pathname === "/v1/orders" && method === "POST") {
      const key = request.headers()["idempotency-key"] ?? null;
      state.orderSubmitKeys.push(key);
      if (state.failNextOrderSubmit) {
        state.failNextOrderSubmit = false;
        return route.fulfill({
          status: 429,
          headers: { "Retry-After": "1" },
          json: { code: "rate_limited" },
        });
      }
      const body = request.postDataJSON() as {
        items: Array<{ menu_item_id: string; quantity: number }>;
        guest_name?: string;
        guest_phone?: string;
        guest_email?: string;
        notes?: string;
      };
      const lineItems = body.items.map((entry, idx) => {
        const menuItem = state.menuItems.find(
          (m) => m.id === entry.menu_item_id,
        );
        const unit = menuItem?.price_minor ?? 0;
        return {
          id: `li-${state.seq}-${idx}`,
          menu_item_id: entry.menu_item_id,
          name_en_snapshot: menuItem?.name_en ?? "Item",
          name_ar_snapshot: menuItem?.name_ar ?? "عنصر",
          unit_price_minor_snapshot: unit,
          quantity: entry.quantity,
          line_total_minor: unit * entry.quantity,
          currency: menuItem?.currency ?? "EGP",
          sort_order: idx,
        };
      });
      const total = lineItems.reduce((sum, li) => sum + li.line_total_minor, 0);
      const count = lineItems.reduce((sum, li) => sum + li.quantity, 0);
      const orderNum = `ORD-2026-${String(state.seq).padStart(6, "0")}`;
      const id = `ord00000-0000-4000-8000-${String(state.seq++).padStart(12, "0")}`;
      const created = makeOrder({
        id,
        order_number: orderNum,
        status: "submitted",
        subtotal_minor: total,
        total_minor: total,
        item_count: count,
        guest_name: body.guest_name ?? "",
        guest_phone: body.guest_phone ?? "",
        guest_email: body.guest_email ?? "",
        notes: body.notes ?? "",
        line_items: lineItems,
        version: 1,
      });
      state.orders.unshift(created);
      return route.fulfill({
        status: 201,
        headers: { ETag: '"1"' },
        json: created,
      });
    }
    const orderMatch = pathname.match(
      /^\/v1\/orders\/([^/]+)(?:\/(confirm|prepare|ready|complete|cancel))?$/,
    );
    if (orderMatch) {
      const orderId = decodeURIComponent(orderMatch[1]);
      const action = orderMatch[2];
      const index = state.orders.findIndex((row) => row.id === orderId);
      if (index === -1) {
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
      const order = state.orders[index];
      if (method === "GET" && !action) {
        return route.fulfill({
          headers: { ETag: `"${order.version}"` },
          json: order,
        });
      }
      if (method === "POST" && action) {
        const body = (request.postDataJSON() ?? {}) as { reason?: string };
        state.orderTransitions.push({
          id: orderId,
          action,
          ifMatch: request.headers()["if-match"] ?? null,
          reason: body.reason,
        });
        const statusMap = {
          confirm: "confirmed",
          prepare: "preparing",
          ready: "ready",
          complete: "completed",
          cancel: "cancelled",
        } as const;
        const nextStatus = statusMap[action as keyof typeof statusMap];
        const ts = "2026-12-27T12:45:00Z";
        const updated: OrderRecord = {
          ...order,
          status: nextStatus,
          confirmed_at: action === "confirm" ? ts : order.confirmed_at,
          preparing_at: action === "prepare" ? ts : order.preparing_at,
          ready_at: action === "ready" ? ts : order.ready_at,
          completed_at: action === "complete" ? ts : order.completed_at,
          cancelled_at: action === "cancel" ? ts : order.cancelled_at,
          cancellation_reason:
            action === "cancel"
              ? (body.reason ?? "")
              : order.cancellation_reason,
          version: order.version + 1,
          updated_at: ts,
        };
        state.orders[index] = updated;
        return route.fulfill({
          headers: { ETag: `"${updated.version}"` },
          json: updated,
        });
      }
    }

    // Default safe mocks for other mounted workspace panels
    if (pathname.endsWith("/locations")) {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname.endsWith("/customers")) {
      return route.fulfill({
        json: { results: [], next: null, previous: null },
      });
    }
    if (pathname === "/v1/catalog/profile") {
      return route.fulfill({ status: 404, json: { code: "not_found" } });
    }
    return route.fulfill({
      json: { results: [], items: [], next: null, previous: null },
    });
  });

  return state;
}

async function mockPublicApis(
  page: Page,
  items: PublicMenuItem[],
  options: { signedIn?: boolean; dropFirstOrderResponse?: boolean } = {},
) {
  const state = {
    orderStatus: "submitted" as OrderRecord["status"],
    receivedOrderToken: null as string | null,
    idempotencyKeys: [] as Array<string | null>,
    activeToken: "tok_once_secret_123",
    committedOrder: null as {
      id: string;
      order_number: string;
      total: number;
      item_count: number;
      line_items: OrderRecord["line_items"];
    } | null,
    accountRecoverySubmitted: false,
    recoverCalls: 0,
    dropFirst: Boolean(options.dropFirstOrderResponse),
    tokenSeq: 1,
  };
  const slug = "cairo-roasters";

  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const { pathname } = new URL(request.url());
    const method = request.method();

    if (pathname === "/v1/identity/sessions/csrf") {
      return route.fulfill({ json: { csrf_token: "public-csrf" } });
    }
    if (pathname === `/v1/public/profiles/${slug}` && method === "GET") {
      return route.fulfill({
        json: {
          profile: {
            id: "prof-1",
            slug,
            display_name: { en: "Cairo Roasters", ar: "محمصة القاهرة" },
            headline: { en: "Specialty coffee", ar: "قهوة مختصة" },
            bio: { en: "Fresh roast daily", ar: "تحميص طازج يومياً" },
            status: "published",
            published_at: "2026-12-27T10:00:00Z",
            updated_at: "2026-12-27T10:00:00Z",
          },
          locations: [],
          services: [],
          providers: [],
        },
      });
    }
    if (
      pathname === `/v1/public/profiles/${slug}/appointment_booking` &&
      method === "GET"
    ) {
      return route.fulfill({ status: 404, json: { code: "not_found" } });
    }
    if (pathname === `/v1/public/profiles/${slug}/menu` && method === "GET") {
      return route.fulfill({
        json: { profile_slug: slug, currency: "EGP", items },
      });
    }
    if (pathname === `/v1/public/profiles/${slug}/orders` && method === "GET") {
      if (!options.signedIn) {
        return route.fulfill({
          status: 401,
          json: { code: "authentication_required" },
        });
      }
      return route.fulfill({
        json: {
          results: state.committedOrder
            ? [
                {
                  id: state.committedOrder.id,
                  order_number: state.committedOrder.order_number,
                  status: state.orderStatus,
                },
              ]
            : [],
        },
      });
    }
    if (
      pathname === `/v1/public/profiles/${slug}/orders` &&
      method === "POST"
    ) {
      const key = request.headers()["idempotency-key"] ?? null;
      const isReplay =
        state.committedOrder !== null && state.idempotencyKeys.includes(key);
      state.idempotencyKeys.push(key);
      const body = request.postDataJSON() as {
        items: Array<{ menu_item_id: string; quantity: number }>;
        account_recovery?: boolean;
      };
      if (body.account_recovery) {
        state.accountRecoverySubmitted = true;
      }
      if (!state.committedOrder) {
        const lineItems = body.items.map((entry, idx) => {
          const item = items.find((m) => m.id === entry.menu_item_id)!;
          return {
            id: `pli-${idx}`,
            menu_item_id: item.id,
            name_en_snapshot: item.name_en,
            name_ar_snapshot: item.name_ar,
            unit_price_minor_snapshot: item.price_minor,
            quantity: entry.quantity,
            line_total_minor: item.price_minor * entry.quantity,
            currency: item.currency,
            sort_order: idx,
          };
        });
        const total = lineItems.reduce(
          (sum, li) => sum + li.line_total_minor,
          0,
        );
        state.committedOrder = {
          id: "pub-order-1",
          order_number: "ORD-2026-000099",
          total,
          item_count: lineItems.reduce((sum, li) => sum + li.quantity, 0),
          line_items: lineItems,
        };
      }
      if (state.dropFirst) {
        state.dropFirst = false;
        return route.abort("failed");
      }
      let returnedToken: string | undefined;
      if (!isReplay) {
        returnedToken = state.activeToken;
      } else if (options.signedIn && body.account_recovery) {
        state.tokenSeq += 1;
        state.activeToken = `tok_rotated_${state.tokenSeq}`;
        returnedToken = state.activeToken;
      }
      return route.fulfill({
        status: 201,
        headers: isReplay ? { "Idempotent-Replayed": "true" } : {},
        json: {
          id: state.committedOrder.id,
          order_number: state.committedOrder.order_number,
          status: state.orderStatus,
          currency: "EGP",
          subtotal_minor: state.committedOrder.total,
          total_minor: state.committedOrder.total,
          item_count: state.committedOrder.item_count,
          line_items: state.committedOrder.line_items,
          submitted_at: "2026-12-27T12:15:00Z",
          updated_at: "2026-12-27T12:15:00Z",
          ...(returnedToken ? { public_status_token: returnedToken } : {}),
        },
      });
    }
    if (
      pathname === `/v1/public/profiles/${slug}/orders/pub-order-1/recover` &&
      method === "POST"
    ) {
      if (!options.signedIn || !state.committedOrder) {
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
      state.recoverCalls += 1;
      state.tokenSeq += 1;
      state.activeToken = `tok_rotated_${state.tokenSeq}`;
      return route.fulfill({
        status: 200,
        json: {
          id: state.committedOrder.id,
          order_number: state.committedOrder.order_number,
          status: state.orderStatus,
          currency: "EGP",
          subtotal_minor: state.committedOrder.total,
          total_minor: state.committedOrder.total,
          item_count: state.committedOrder.item_count,
          line_items: state.committedOrder.line_items,
          submitted_at: "2026-12-27T12:15:00Z",
          updated_at: "2026-12-27T12:15:00Z",
          public_status_token: state.activeToken,
        },
      });
    }
    if (
      pathname === `/v1/public/profiles/${slug}/orders/pub-order-1` &&
      method === "GET"
    ) {
      const token = request.headers()["x-order-token"] ?? null;
      state.receivedOrderToken = token;
      if (token !== state.activeToken) {
        return route.fulfill({ status: 404, json: { code: "not_found" } });
      }
      return route.fulfill({
        json: {
          id: "pub-order-1",
          order_number: "ORD-2026-000099",
          status: state.orderStatus,
          currency: "EGP",
          subtotal_minor: 13000,
          total_minor: 13000,
          item_count: 2,
          line_items: [
            {
              id: "pli-0",
              menu_item_id: items[0].id,
              name_en_snapshot: items[0].name_en,
              name_ar_snapshot: items[0].name_ar,
              unit_price_minor_snapshot: items[0].price_minor,
              quantity: 2,
              line_total_minor: 13000,
              currency: "EGP",
              sort_order: 0,
            },
          ],
          submitted_at: "2026-12-27T12:15:00Z",
          confirmed_at: "2026-12-27T12:16:00Z",
          preparing_at: "2026-12-27T12:18:00Z",
          ready_at: null,
          completed_at: null,
          cancelled_at: null,
          updated_at: "2026-12-27T12:18:00Z",
        },
      });
    }
    return route.fulfill({ status: 404, json: { code: "not_found" } });
  });

  return state;
}

test("menu item lifecycle: create, edit, publish, toggle availability, unpublish, archive (EN desktop)", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const state = await mockWorkspaceApis(page, { menuItems: [] });
  await page.goto("/account/workspace");

  const menuSection = page.locator("section.workspace-menu");
  await expect(menuSection).toBeVisible();

  await menuSection.getByLabel("Name (English)").fill("Cortado");
  await menuSection.getByLabel("Name (Arabic)").fill("كورتادو");
  await menuSection.getByLabel("Price").fill("55.50");
  await menuSection.getByRole("button", { name: "Create draft item" }).click();

  await expect(menuSection.getByText("Cortado")).toBeVisible();
  await expect(menuSection.getByText("55.50 EGP")).toBeVisible();
  await expect(
    menuSection.locator('.menu-badge[data-status="draft"]'),
  ).toBeVisible();

  // Edit
  await menuSection.getByRole("button", { name: "Edit" }).click();
  await expect(
    menuSection.getByRole("heading", { name: "Edit menu item" }),
  ).toBeVisible();
  await menuSection.getByLabel("Price").fill("60.00");
  await menuSection.getByRole("button", { name: "Save changes" }).click();
  await expect(menuSection.getByText("60.00 EGP")).toBeVisible();

  // Publish
  await menuSection.getByRole("button", { name: "Publish" }).click();
  await expect(
    menuSection.locator('.menu-badge[data-status="published"]'),
  ).toBeVisible();

  // Toggle availability
  await menuSection.getByRole("button", { name: "Mark unavailable" }).click();
  await expect(
    menuSection.locator('.menu-badge[data-available="false"]'),
  ).toBeVisible();

  // Unpublish
  await menuSection.getByRole("button", { name: "Unpublish" }).click();
  await expect(
    menuSection.locator('.menu-badge[data-status="draft"]'),
  ).toBeVisible();

  // Archive via dialog
  await menuSection.getByRole("button", { name: "Archive" }).click();
  const dialog = menuSection.locator("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Confirm archive" }).click();
  await expect(
    menuSection.locator('.menu-badge[data-status="archived"]'),
  ).toBeVisible();
  await expect(menuSection.getByRole("button", { name: "Edit" })).toHaveCount(
    0,
  );

  // If-Match was sent on mutations and lifecycle POSTs send no body
  expect(state.menuIfMatches.length).toBeGreaterThanOrEqual(4);
  expect(state.menuTransitionBodies.length).toBe(3);
  for (const call of state.menuTransitionBodies) {
    expect(call.body).toBeNull();
    expect(call.contentType).toBeNull();
  }
});

test("order submission reuses Idempotency-Key on retry and processes full lifecycle + cancel dialog", async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const item = makeMenuItem();
  const existing = makeOrder({
    id: "ord-cancel-me",
    order_number: "ORD-2026-000010",
    status: "submitted",
  });
  const state = await mockWorkspaceApis(page, {
    menuItems: [item],
    orders: [existing],
  });
  state.failNextOrderSubmit = true;

  await page.goto("/account/workspace");
  const ordersSection = page.locator("section.workspace-orders");
  await expect(ordersSection).toBeVisible();

  // Build order
  await ordersSection.getByLabel("Quantity").fill("2");
  await ordersSection.getByRole("button", { name: "Add to order" }).click();
  await ordersSection.getByLabel("Customer / guest name").fill("Omar Hassan");
  await ordersSection.getByRole("button", { name: "Submit order" }).click();

  // Rate-limited first attempt -> Retry preserves Idempotency-Key
  const retryBtn = ordersSection.getByRole("button", {
    name: "Retry same request",
  });
  await expect(retryBtn).toBeVisible();
  await expect(retryBtn).toBeEnabled();
  await retryBtn.click();

  // Snapshot detail visible with new order
  const detail = ordersSection.locator("article.orders-panel");
  await expect(detail.getByText("130.00 EGP").first()).toBeVisible();

  expect(state.orderSubmitKeys.length).toBe(2);
  expect(state.orderSubmitKeys[0]).toBeTruthy();
  expect(state.orderSubmitKeys[0]).toBe(state.orderSubmitKeys[1]);

  // Walk through full lifecycle: submitted -> confirmed -> preparing -> ready -> completed
  await detail.getByRole("button", { name: "Confirm order" }).click();
  await expect(
    detail.locator('.orders-badge[data-status="confirmed"]'),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Start preparing" }).click();
  await expect(
    detail.locator('.orders-badge[data-status="preparing"]'),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Mark ready" }).click();
  await expect(
    detail.locator('.orders-badge[data-status="ready"]'),
  ).toBeVisible();
  await detail.getByRole("button", { name: "Complete order" }).click();
  await expect(
    detail.locator('.orders-badge[data-status="completed"]'),
  ).toBeVisible();

  // Cancel existing order via <dialog>
  const cancelCard = ordersSection
    .locator("li.orders-card")
    .filter({ hasText: "ORD-2026-000010" });
  await cancelCard.getByRole("button", { name: "Cancel order" }).click();
  const dialog = ordersSection.locator("dialog");
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Cancellation reason").fill("Guest changed mind");
  await dialog.getByRole("button", { name: "Confirm cancellation" }).click();
  await expect(cancelCard.getByText("Cancelled")).toBeVisible();
  expect(
    state.orderTransitions.some(
      (t) => t.action === "cancel" && t.reason === "Guest changed mind",
    ),
  ).toBe(true);
});

test("public menu browse, order submit, one-time token status check without storage (EN & AR 320px)", async ({
  page,
}) => {
  const pubItems: PublicMenuItem[] = [
    {
      id: "mi-pub-1",
      name_en: "Flat White",
      name_ar: "فلات وايت",
      description_en: "Rich espresso",
      description_ar: "إسبريسو غني",
      category_en: "Coffee",
      category_ar: "قهوة",
      display_order: 1,
      price_minor: 6500,
      currency: "EGP",
      is_available: true,
      location_id: null,
    },
    {
      id: "mi-pub-2",
      name_en: "Matcha Latte",
      name_ar: "ماتشا لاتيه",
      description_en: "",
      description_ar: "",
      category_en: "Tea",
      category_ar: "شاي",
      display_order: 2,
      price_minor: 8000,
      currency: "EGP",
      is_available: false,
      location_id: null,
    },
  ];
  const state = await mockPublicApis(page, pubItems);

  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/p/cairo-roasters");

  const section = page.locator("section.public-menu-order");
  await expect(section).toBeVisible();
  await expect(section.getByText("Flat White")).toBeVisible();
  await expect(section.getByText("Matcha Latte")).toBeVisible();

  // Check no horizontal overflow on 320px EN
  const overflowEn = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  );
  expect(overflowEn).toBe(false);

  // Add item twice, submit order
  await section.getByRole("button", { name: "Add to order" }).click();
  await section.getByRole("button", { name: "Increase quantity" }).click();
  await expect(
    section.locator(".billing-total-row").getByText("130.00 EGP"),
  ).toBeVisible();

  await section.getByLabel("Full name").fill("Nadia Ali");
  await section.getByLabel("Phone number").fill("+201222222222");
  await section.getByRole("button", { name: "Place order" }).click();

  await expect(section.getByText("ORD-2026-000099")).toBeVisible();
  await expect(section.getByText("tok_once_secret_123")).toBeVisible();

  // Token must NEVER be saved to localStorage or sessionStorage
  const stored = await page.evaluate(() => ({
    local: JSON.stringify(localStorage),
    session: JSON.stringify(sessionStorage),
  }));
  expect(stored.local).not.toContain("tok_once_secret_123");
  expect(stored.session).not.toContain("tok_once_secret_123");

  // Advance status and refresh with X-Order-Token
  state.orderStatus = "preparing";
  await section.getByRole("button", { name: "Refresh order status" }).click();
  await expect(section.getByText("Preparing")).toBeVisible();
  expect(state.receivedOrderToken).toBe("tok_once_secret_123");

  // Switch to Arabic RTL and check zero overflow at 320px
  await page.getByRole("button", { name: "العربية" }).click();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(section.getByText("قيد التحضير")).toBeVisible();
  const overflowAr = await page.evaluate(
    () => document.documentElement.scrollWidth > window.innerWidth + 1,
  );
  expect(overflowAr).toBe(false);
});

test("entitlement-disabled notice (AR RTL)", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await mockWorkspaceApis(page, { ordersEntitled: false });
  await page.goto("/account/workspace");
  await page.getByRole("button", { name: "العربية" }).click();

  await expect(
    page
      .locator("section.workspace-menu")
      .getByText("وحدة الطلبات والقائمة غير مفعلة"),
  ).toBeVisible();
  await expect(
    page
      .locator("section.workspace-orders")
      .getByText("وحدة الطلبات والقائمة غير مفعلة"),
  ).toBeVisible();
});

test("authority-loss concealment on orders reload", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  const state = await mockWorkspaceApis(page, {
    ordersEntitled: true,
    orders: [makeOrder({ order_number: "ORD-SECRET-1" })],
  });
  state.denyOrdersAfterFirst = true;
  await page.goto("/account/workspace");
  const ordersSection = page.locator("section.workspace-orders");
  await expect(ordersSection.getByText("ORD-SECRET-1")).toBeVisible();

  await ordersSection.getByRole("button", { name: "Reload orders" }).click();
  await expect(page.getByText("ORD-SECRET-1")).toHaveCount(0);
});

test("verified account recovers status after lost order HTTP response and rotates token", async ({
  page,
}) => {
  const pubItems: PublicMenuItem[] = [
    {
      id: "mi-pub-1",
      name_en: "Flat White",
      name_ar: "فلات وايت",
      description_en: "Rich espresso",
      description_ar: "إسبريسو غني",
      category_en: "Coffee",
      category_ar: "قهوة",
      display_order: 1,
      price_minor: 6500,
      currency: "EGP",
      is_available: true,
      location_id: null,
    },
  ];
  const state = await mockPublicApis(page, pubItems, {
    signedIn: true,
    dropFirstOrderResponse: true,
  });

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/p/cairo-roasters");

  const section = page.locator("section.public-menu-order");
  await expect(
    section.getByText("Signed in with a verified Modora account."),
  ).toBeVisible();

  await section.getByRole("button", { name: "Add to order" }).click();
  await section.getByLabel("Full name").fill("Nadia Ali");
  await section.getByLabel("Phone number").fill("+201222222222");
  await section.getByRole("button", { name: "Place order" }).click();

  // First response was dropped after commit -> retry button keeps same Idempotency-Key
  await expect(
    section.getByRole("button", { name: "Retry same order" }),
  ).toBeVisible();
  await section.getByRole("button", { name: "Retry same order" }).click();

  await expect(section.getByText("ORD-2026-000099")).toBeVisible();
  await expect(section.getByText("tok_rotated_2")).toBeVisible();
  expect(state.accountRecoverySubmitted).toBe(true);
  expect(state.idempotencyKeys.length).toBe(2);
  expect(state.idempotencyKeys[0]).toBe(state.idempotencyKeys[1]);

  // Refresh status works with rotated token
  state.orderStatus = "ready";
  await section.getByRole("button", { name: "Refresh order status" }).click();
  await expect(section.getByText("Ready")).toBeVisible();
  expect(state.receivedOrderToken).toBe("tok_rotated_2");

  // Explicit recovery from lookup panel issues a freshly rotated token
  await section
    .getByRole("button", { name: "Check an existing order" })
    .click();
  await section.getByRole("button", { name: "Issue new status token" }).click();
  await expect(section.getByText("tok_rotated_3")).toBeVisible();
  expect(state.recoverCalls).toBe(1);
});
