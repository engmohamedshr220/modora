import { expect, test } from "@playwright/test";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-27T10:00:00Z",
  updated_at: "2026-12-27T10:00:00Z",
};
const session = {
  account: { email: "owner@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};
const uid = "11111111-1111-4111-8111-111111111111";

test("room schedule, transfer, waitlist promotion and cancellation", async ({
  page,
}) => {
  let entries: Record<string, unknown>[] = [];
  let transferAttempts = 0;
  let promoteAttempts = 0;
  await page.route("**/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.startsWith("/v1/identity/sessions"))
      return route.fulfill({
        json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
      });
    if (path === "/v1/workspaces/owned")
      return route.fulfill({ json: { workspace } });
    if (path.startsWith("/v1/workspaces/"))
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:2026-12-27T10:00:00Z"`,
        },
      });
    if (path === "/v1/room_coordination")
      return route.fulfill({
        json: {
          location_id: uid,
          location_name: { en: "Main clinic" },
          time_zone: "UTC",
          start_date: "2027-01-12",
          end_date: "2027-01-12",
          rooms: [
            {
              resource_id: uid,
              code: "R1",
              resource_type: "room",
              name: { en: "Room 1" },
              appointments: [],
            },
          ],
          opaque_partner_busy_intervals: [
            {
              occupied_start: "2027-01-12T10:00:00Z",
              occupied_end: "2027-01-12T11:00:00Z",
              reason: "unavailable",
            },
          ],
        },
      });
    if (path.endsWith("/transfer")) {
      transferAttempts += 1;
      return route.fulfill(
        transferAttempts === 1
          ? { status: 409, json: { code: "booking_conflict" } }
          : { json: { id: uid, version: 2 } },
      );
    }
    if (path === "/v1/appointment_waitlist" && request.method() === "GET")
      return route.fulfill({
        json: { results: entries, next: null, previous: null },
      });
    if (path === "/v1/appointment_waitlist" && request.method() === "POST") {
      const input = request.postDataJSON() as Record<string, unknown>;
      const entry = {
        ...input,
        id: `${uid.slice(0, -1)}${entries.length + 1}`,
        status: "waiting",
        version: 1,
      };
      await new Promise((resolve) => setTimeout(resolve, 300));
      entries = [...entries, entry];
      return route.fulfill({ status: 201, json: entry });
    }
    if (
      path.startsWith("/v1/appointment_waitlist/") &&
      request.method() === "POST"
    ) {
      expect(request.headers()["if-match"]).toBe('"v1"');
      const parts = path.split("/");
      const id = parts[3];
      const action = parts[4];
      if (action === "promote" && ++promoteAttempts === 1)
        return route.fulfill({
          status: 409,
          json: { code: "booking_conflict" },
        });
      if (action === "promote" && promoteAttempts === 2)
        return route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
      const entry = entries.find((row) => row.id === id)!;
      entry.status = action === "promote" ? "promoted" : "cancelled";
      entry.version = 2;
      return route.fulfill({
        json:
          action === "promote" ? { entry, appointment: { id: uid } } : entry,
      });
    }
    if (path === "/v1/profile")
      return route.fulfill({ status: 404, json: { code: "not_found" } });
    return route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.goto("/account/workspace");
  await page.getByText("Organization scheduling", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Organization scheduling" });
  await expect(panel).toBeVisible();
  const rooms = panel
    .getByRole("heading", { name: "Room occupancy" })
    .locator("..");
  await rooms.getByLabel("Location ID").fill(uid);
  await rooms.getByLabel("Start date").fill("2027-01-12");
  await rooms.getByLabel("End date").fill("2027-01-12");
  await rooms.getByRole("button", { name: "Show schedule" }).click();
  await expect(rooms.getByText("Unavailable", { exact: false })).toBeVisible();
  const transfer = panel
    .getByRole("heading", { name: "Transfer appointment" })
    .locator("..");
  await transfer.getByLabel("Appointment ID").fill(uid);
  await transfer.getByLabel("Provider ID").fill(uid);
  await transfer.getByLabel("Location ID").fill(uid);
  await transfer.getByLabel("Start time").fill("2027-01-12T10:00");
  await transfer.getByRole("button", { name: "Transfer", exact: true }).click();
  await expect(panel.getByRole("status")).toContainText("no longer available");
  await transfer.getByRole("button", { name: "Transfer", exact: true }).click();
  await expect(panel.getByRole("status")).toContainText("Saved successfully");
  const waitlist = panel
    .getByRole("heading", { name: "Appointment waitlist" })
    .locator("..");
  await waitlist.getByLabel("Customer ID").fill(uid);
  await waitlist.getByLabel("Service ID").fill(uid);
  await waitlist.getByLabel("Location ID").fill(uid);
  await waitlist.getByLabel("Preferred start").fill("2027-01-12T10:00");
  await waitlist.getByLabel("Preferred end").fill("2027-01-12T12:00");
  const pendingCreate = page.waitForResponse(
    (response) =>
      response.url().endsWith("/v1/appointment_waitlist") &&
      response.request().method() === "POST",
  );
  await waitlist.getByRole("button", { name: "Add to waitlist" }).click();
  await page
    .getByText("Organization scheduling", { exact: true })
    .first()
    .click();
  await pendingCreate;
  await page
    .getByText("Organization scheduling", { exact: true })
    .first()
    .click();
  await waitlist.getByRole("button", { name: "Promote" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("Provider ID").fill(uid);
  await dialog.getByLabel("Start time").fill("2027-01-12T10:00");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByRole("alert")).toContainText("no longer available");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(dialog.getByRole("alert")).toContainText("entry changed");
  await dialog.getByRole("button", { name: "Refresh" }).click();
  await waitlist.getByRole("button", { name: "Promote" }).click();
  await expect(dialog.getByLabel("Provider ID")).toHaveValue("");
  await expect(dialog.getByLabel("Start time")).toHaveValue("");
  await dialog.getByLabel("Provider ID").fill(uid);
  await dialog.getByLabel("Start time").fill("2027-01-12T10:00");
  await dialog.getByRole("button", { name: "Confirm" }).click();
  await expect(
    waitlist.getByRole("listitem").filter({ hasText: "Promoted" }),
  ).toBeVisible();
  await waitlist.getByRole("button", { name: "Add to waitlist" }).click();
  await waitlist.getByRole("button", { name: "Cancel entry" }).click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Confirm" })
    .click();
  await expect(
    waitlist.getByRole("listitem").filter({ hasText: "Cancelled" }),
  ).toBeVisible();
});

test("Arabic mobile layout supports room queries and entitlement notice", async ({
  page,
}) => {
  let allowed = false;
  let transfers = 0;
  let entries: Record<string, unknown>[] = [];
  await page.setViewportSize({ width: 320, height: 800 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.route("**/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.startsWith("/v1/identity/sessions"))
      return route.fulfill({
        json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
      });
    if (path === "/v1/workspaces/owned")
      return route.fulfill({ json: { workspace } });
    if (path.startsWith("/v1/workspaces/"))
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:2026-12-27T10:00:00Z"`,
        },
      });
    if (path === "/v1/appointment_waitlist") {
      if (!allowed)
        return route.fulfill({
          status: 403,
          json: { code: "entitlement_required" },
        });
      if (route.request().method() === "GET")
        return route.fulfill({
          json: { results: entries, next: null, previous: null },
        });
      const entry = {
        ...route.request().postDataJSON(),
        id: uid,
        status: "waiting",
        version: 1,
      };
      entries = [entry];
      return route.fulfill({ status: 201, json: entry });
    }
    if (path.endsWith("/transfer")) {
      transfers += 1;
      return route.fulfill(
        transfers === 1
          ? { status: 409, json: { code: "booking_conflict" } }
          : { json: { id: uid, version: 2 } },
      );
    }
    if (path.endsWith("/promote")) {
      expect(route.request().headers()["if-match"]).toBe('"v1"');
      entries = [{ ...entries[0], status: "promoted", version: 2 }];
      return route.fulfill({
        json: { entry: entries[0], appointment: { id: uid } },
      });
    }
    if (path.endsWith("/cancel")) {
      expect(route.request().headers()["if-match"]).toBe('"v1"');
      entries = [{ ...entries[0], status: "cancelled", version: 2 }];
      return route.fulfill({ json: entries[0] });
    }
    if (path === "/v1/room_coordination")
      return route.fulfill({
        json: {
          location_id: uid,
          location_name: { ar: "العيادة الرئيسية" },
          time_zone: "UTC",
          start_date: "2027-01-12",
          end_date: "2027-01-12",
          rooms: [],
          opaque_partner_busy_intervals: [
            {
              occupied_start: "2027-01-12T10:00:00Z",
              occupied_end: "2027-01-12T11:00:00Z",
              reason: "unavailable",
            },
          ],
        },
      });
    if (path === "/v1/profile")
      return route.fulfill({ status: 404, json: { code: "not_found" } });
    return route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.goto("/account/workspace");
  await page.getByText("تنسيق مواعيد المؤسسة", { exact: true }).click();
  const panel = page.getByRole("region", { name: "تنسيق مواعيد المؤسسة" });
  await expect(panel).toBeVisible();
  await expect(panel.getByRole("status")).toContainText("غير مفعلة");
  allowed = true;
  const rooms = panel
    .getByRole("heading", { name: "إشغال الغرف" })
    .locator("..");
  await rooms.getByLabel("معرّف الموقع").fill(uid);
  await rooms.getByLabel("تاريخ البداية").fill("2027-01-12");
  await rooms.getByLabel("تاريخ النهاية").fill("2027-01-12");
  await rooms.getByRole("button", { name: "عرض الجدول" }).click();
  await expect(rooms.getByText("غير متاح", { exact: false })).toBeVisible();
  const transfer = panel
    .getByRole("heading", { name: "نقل الموعد" })
    .locator("..");
  await transfer.getByLabel("معرّف الموعد").fill(uid);
  await transfer.getByLabel("معرّف مقدم الخدمة").fill(uid);
  await transfer.getByLabel("معرّف الموقع").fill(uid);
  await transfer.getByLabel("وقت البداية").fill("2027-01-12T10:00");
  await transfer.getByRole("button", { name: "نقل", exact: true }).click();
  await expect(panel.getByRole("status")).toContainText("لم يعد متاحاً");
  await transfer.getByRole("button", { name: "نقل", exact: true }).click();
  const waitlist = panel
    .getByRole("heading", { name: "قائمة انتظار المواعيد" })
    .locator("..");
  await waitlist.getByLabel("معرّف العميل").fill(uid);
  await waitlist.getByLabel("معرّف الخدمة").fill(uid);
  await waitlist.getByLabel("معرّف الموقع").fill(uid);
  await waitlist.getByLabel("البداية المفضلة").fill("2027-01-12T10:00");
  await waitlist.getByLabel("النهاية المفضلة").fill("2027-01-12T12:00");
  await waitlist.getByRole("button", { name: "إضافة للقائمة" }).click();
  await waitlist.getByRole("button", { name: "حجز موعد" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByLabel("معرّف مقدم الخدمة").fill(uid);
  await dialog.getByLabel("وقت البداية").fill("2027-01-12T10:00");
  await dialog.getByRole("button", { name: "تأكيد" }).click();
  await expect(
    waitlist.getByRole("listitem").filter({ hasText: "تم الحجز" }),
  ).toBeVisible();
  await waitlist.getByRole("button", { name: "إضافة للقائمة" }).click();
  await waitlist.getByRole("button", { name: "إلغاء الطلب" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "تأكيد" }).click();
  await expect(
    waitlist.getByRole("listitem").filter({ hasText: "ملغى" }),
  ).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(panel).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);
});

test("waitlist ignores obsolete pages, follows proxy cursors and conceals denied data", async ({
  page,
}) => {
  let releaseOld: (() => void) | undefined;
  let oldStarted: (() => void) | undefined;
  let releaseRoom: (() => void) | undefined;
  let roomStarted: (() => void) | undefined;
  const startedRoom = new Promise<void>((resolve) => {
    roomStarted = resolve;
  });
  const roomGate = new Promise<void>((resolve) => {
    releaseRoom = resolve;
  });
  const started = new Promise<void>((resolve) => {
    oldStarted = resolve;
  });
  const oldGate = new Promise<void>((resolve) => {
    releaseOld = resolve;
  });
  let denied = false;
  const row = (status: string, customer: string) => ({
    id: uid,
    customer_id: customer,
    service_id: uid,
    location_id: uid,
    preferred_start: "2027-01-12T10:00:00Z",
    preferred_end: "2027-01-12T12:00:00Z",
    priority: "normal",
    status,
    version: 1,
  });
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    const path = url.pathname;
    if (path.startsWith("/v1/identity/sessions"))
      return route.fulfill({
        json: path.endsWith("/csrf") ? { csrf_token: "synthetic" } : session,
      });
    if (path === "/v1/workspaces/owned")
      return route.fulfill({ json: { workspace } });
    if (path.startsWith("/v1/workspaces/"))
      return route.fulfill({
        json: workspace,
        headers: {
          ETag: `"workspace-v1:${workspace.id}:2026-12-27T10:00:00Z"`,
        },
      });
    if (path === "/v1/room_coordination") {
      roomStarted?.();
      await roomGate;
      return route.fulfill({
        json: {
          location_name: { en: "Private room" },
          time_zone: "UTC",
          rooms: [],
          opaque_partner_busy_intervals: [],
        },
      });
    }
    if (path === "/v1/appointment_waitlist") {
      if (denied)
        return route.fulfill({
          status: 403,
          json: { code: "permission_denied" },
        });
      if (url.searchParams.get("status") === "waiting") {
        oldStarted?.();
        await oldGate;
        return route
          .fulfill({
            json: {
              results: [row("waiting", "old-customer")],
              next: null,
              previous: null,
            },
          })
          .catch(() => undefined);
      }
      if (url.searchParams.get("status") === "promoted")
        return route.fulfill({
          json: {
            results: [row("promoted", "new-customer")],
            next: null,
            previous: null,
          },
        });
      if (url.searchParams.get("cursor") === "next-page")
        return route.fulfill({
          json: {
            results: [row("waiting", "second-page")],
            next: null,
            previous: null,
          },
        });
      return route.fulfill({
        json: {
          results: [row("waiting", "first-page")],
          next: "http://internal.invalid/v1/appointment_waitlist?cursor=next-page",
          previous: null,
        },
      });
    }
    if (path === "/v1/profile")
      return route.fulfill({ status: 404, json: { code: "not_found" } });
    return route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  await page.goto("/account/workspace");
  await page.getByText("Organization scheduling", { exact: true }).click();
  const panel = page.getByRole("region", { name: "Organization scheduling" });
  const waitlist = panel
    .getByRole("heading", { name: "Appointment waitlist" })
    .locator("..");
  await expect(
    waitlist.getByText("first-page", { exact: false }),
  ).toBeVisible();
  await waitlist.getByRole("button", { name: "Next", exact: true }).click();
  await expect(
    waitlist.getByText("second-page", { exact: false }),
  ).toBeVisible();
  await waitlist.getByLabel("Status", { exact: false }).selectOption("waiting");
  await started;
  await waitlist
    .getByLabel("Status", { exact: false })
    .selectOption("promoted");
  await expect(
    waitlist.getByText("new-customer", { exact: false }),
  ).toBeVisible();
  releaseOld?.();
  await expect(
    waitlist.getByText("old-customer", { exact: false }),
  ).toHaveCount(0);
  const rooms = panel
    .getByRole("heading", { name: "Room occupancy" })
    .locator("..");
  await rooms.getByLabel("Location ID").fill(uid);
  await rooms.getByRole("button", { name: "Show schedule" }).click();
  await startedRoom;
  denied = true;
  await waitlist.getByRole("button", { name: "Refresh" }).click();
  await expect(
    waitlist.getByText("new-customer", { exact: false }),
  ).toHaveCount(0);
  releaseRoom?.();
  await expect(
    rooms.getByRole("button", { name: "Show schedule" }),
  ).toBeEnabled();
  await expect(rooms.getByText("Private room")).toHaveCount(0);
});
