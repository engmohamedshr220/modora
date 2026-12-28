import { expect, test, type Page } from "@playwright/test";
import type { WeeklyInterval } from "../src/workspaces/scheduleApi";

const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};
const providerId = "c954be4e-e891-4345-9191-b4084a057bb4";
const locationId = "c954be4e-e891-4345-9191-b4084a057bb5";
const serviceId = "c954be4e-e891-4345-9191-b4084a057bb6";
const record = {
  workspace_id: workspace.id,
  is_active: true,
  version: 1,
  created_at: workspace.created_at,
  updated_at: workspace.updated_at,
};

async function mockSchedule(page: Page, entitled = true) {
  const state = { hours: [] as WeeklyInterval[], version: 0, writes: 0 };
  await page.route("**/v1/**", async (route) => {
    const { pathname } = new URL(route.request().url());
    const headers = route.request().headers();
    switch (pathname) {
      case "/v1/identity/sessions/current":
        return route.fulfill({
          json: {
            account: { email: "person@example.com" },
            idle_expires_at: "2099-01-01T00:15:00Z",
            absolute_expires_at: "2099-01-01T08:00:00Z",
            server_time: "2099-01-01T00:00:00Z",
          },
        });
      case "/v1/identity/sessions/csrf":
        return route.fulfill({ json: { csrf_token: "synthetic" } });
      case "/v1/workspaces/owned":
        return route.fulfill({ json: { workspace } });
      case "/v1/workspaces/current":
        return route.fulfill({
          json: workspace,
          headers: {
            ETag: `"workspace-v1:${workspace.id}:${workspace.updated_at}"`,
          },
        });
      case "/v1/api_credentials":
      case "/v1/webhook_endpoints":
      case "/v1/webhook_deliveries":
      case "/v1/appointments":
      case "/v1/workspaces/accessible":
      case "/v1/branches":
      case "/v1/departments":
      case "/v1/resources":
      case "/v1/occurrences":
      case "/v1/capacity_bookings":
      case "/v1/memberships":
      case "/v1/staff_invitations":
      case "/v1/schedule_coordination":
        return route.fulfill({
          json: { results: [], next: null, previous: null },
        });
      case "/v1/providers":
        return route.fulfill({
          json: {
            results: [
              {
                ...record,
                id: providerId,
                display_name: { en: "Ahmed", ar: "أحمد" },
                membership_id: null,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/locations":
        return route.fulfill({
          json: {
            results: [
              {
                ...record,
                id: locationId,
                name: { en: "Maadi", ar: "المعادي" },
                kind: "physical",
                time_zone: "Africa/Cairo",
                address: null,
                meeting_instructions: null,
                is_public: false,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/services":
        return route.fulfill({
          json: {
            results: [
              {
                ...record,
                id: serviceId,
                name: { en: "Consultation", ar: "استشارة" },
                description: {},
                booking_model: "appointment",
                duration_minutes: 30,
                price_amount: "300.00",
                currency: "EGP",
                is_public: false,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case "/v1/provider_assignments":
        return route.fulfill({
          json: {
            results: [
              {
                ...record,
                id: "c954be4e-e891-4345-9191-b4084a057bb7",
                provider_id: providerId,
                location_id: locationId,
                service_id: serviceId,
              },
            ],
            next: null,
            previous: null,
          },
        });
      case `/v1/schedules/${providerId}/${locationId}`:
        expect(headers["modora-workspace"]).toBe(workspace.id);
        if (!entitled)
          return route.fulfill({
            status: 403,
            json: { code: "entitlement_required" },
          });
        if (route.request().method() === "PATCH") {
          expect(headers["x-csrftoken"]).toBe("synthetic");
          state.writes += 1;
          if (headers["if-match"] !== `"v${state.version}"`) {
            return route.fulfill({
              status: 412,
              json: { code: "precondition_failed" },
            });
          }
          state.hours = (
            route.request().postDataJSON() as { weekly_hours: WeeklyInterval[] }
          ).weekly_hours;
          state.version += 1;
        }
        return route.fulfill({
          json: {
            provider_id: providerId,
            location_id: locationId,
            time_zone: "Africa/Cairo",
            version: state.version,
            weekly_hours: state.hours,
          },
          headers: { ETag: `"v${state.version}"` },
        });
      default:
        return route.fulfill({ status: 404, json: { code: "not_found" } });
    }
  });
  return state;
}

async function openSchedule(page: Page, locale: "ar" | "en" = "en") {
  await page.addInitScript(
    (value) => localStorage.setItem("modora.locale", value),
    locale,
  );
  await page.goto("/account/workspace");
  const panel = page.locator(".workspace-schedule");
  await panel.locator("summary").click();
  await panel
    .getByRole("combobox", {
      name: locale === "en" ? "Provider" : "مقدم الخدمة",
      exact: true,
    })
    .selectOption(providerId);
  await panel
    .getByRole("combobox", {
      name: locale === "en" ? "Location" : "الموقع",
      exact: true,
    })
    .selectOption(locationId);
  return panel;
}

test("saves split hours, rejects overlap and handles concurrent edits", async ({
  page,
}) => {
  const state = await mockSchedule(page);
  const panel = await openSchedule(page);
  await expect(panel.getByText("Africa/Cairo")).toBeVisible();
  const monday = panel.getByRole("group", { name: "Monday" });
  await expect(monday.getByText("Closed")).toBeVisible();
  await monday.getByRole("button", { name: "Add hours" }).click();
  await monday.getByLabel("Start time").fill("09:00");
  await monday.getByLabel("End time").fill("12:00");
  await monday.getByRole("button", { name: "Add hours" }).click();
  await monday.getByLabel("Start time").nth(1).fill("11:00");
  await monday.getByLabel("Ends at midnight").nth(1).check();
  const save = panel.getByRole("button", { name: "Save weekly hours" });
  await save.click();
  await expect(panel.getByRole("alert")).toContainText("overlapping hours");
  expect(state.writes).toBe(0);

  await monday.getByLabel("Start time").nth(1).fill("13:00");
  await save.click();
  await expect(panel.getByText("Weekly hours saved.")).toBeVisible();
  expect(state.hours).toEqual([
    { weekday: 1, start_minute: 540, end_minute: 720 },
    { weekday: 1, start_minute: 780, end_minute: 1440 },
  ]);

  state.version += 1;
  state.hours = [{ weekday: 1, start_minute: 600, end_minute: 720 }];
  await save.click();
  await expect(panel.getByRole("alert")).toContainText("changed elsewhere");
  await expect(save).toBeDisabled();
  await panel.getByRole("button", { name: "Reload weekly hours" }).click();
  await expect(monday.getByLabel("Start time")).toHaveValue("10:00");
});

test("edits and closes a day in Arabic at 320 pixels", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 750 });
  const state = await mockSchedule(page);
  state.hours = [{ weekday: 1, start_minute: 540, end_minute: 720 }];
  state.version = 1;
  const panel = await openSchedule(page, "ar");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  const monday = panel.getByRole("group", { name: "الاثنين" });
  await expect(monday.getByLabel("وقت البدء")).toHaveValue("09:00");
  await monday.getByRole("button", { name: /حذف/ }).click();
  await expect(monday.getByText("مغلق")).toBeVisible();
  await panel
    .getByRole("button", { name: "حفظ ساعات العمل الأسبوعية" })
    .click();
  await expect(panel.getByText("تم حفظ ساعات العمل الأسبوعية.")).toBeVisible();
  expect(state.hours).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("shows the missing appointment entitlement inside the editor", async ({
  page,
}) => {
  await mockSchedule(page, false);
  const panel = await openSchedule(page);
  await expect(panel.getByRole("alert")).toHaveText(
    "Appointment scheduling is disabled for this workspace.",
  );
  await expect(
    panel.getByRole("button", { name: "Save weekly hours" }),
  ).toHaveCount(0);
});

test("edits a location holiday without selecting a provider in Arabic", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await mockSchedule(page);
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  let mode = "inherit";
  let version = 0;
  let stale = true;
  await page.route("**/v1/schedule_exceptions/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    expect(url.pathname).toBe(
      `/v1/schedule_exceptions/${locationId}/2030-01-07`,
    );
    expect(url.search).toBe("");
    if (request.method() === "PATCH") {
      if (stale) {
        stale = false;
        version = 1;
        return route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
      }
      expect(request.headers()["if-match"]).toBe('"v1"');
      expect(request.headers()["x-csrftoken"]).toBe("synthetic");
      expect(request.postDataJSON()).toEqual({ mode: "closed", hours: [] });
      mode = "closed";
      version += 1;
    }
    return route.fulfill({
      headers: { ETag: `"v${version}"` },
      json: {
        location_id: locationId,
        provider_id: null,
        local_date: "2030-01-07",
        time_zone: "Africa/Cairo",
        mode,
        hours: [],
        effective_hours: null,
        version,
      },
    });
  });
  await page.goto("/account/workspace");
  const panel = page.locator(".workspace-schedule");
  await panel.locator("summary").click();
  await panel
    .getByRole("combobox", { name: "الموقع", exact: true })
    .selectOption(locationId);
  await panel
    .getByText("الاستراحات والعطلات والاستثناءات", { exact: true })
    .click();
  const dates = panel.getByRole("region", { name: "الاستثناءات حسب التاريخ" });
  await dates.getByLabel("التاريخ المحلي").fill("2030-01-07");
  const rule = dates.getByRole("combobox", { name: "قاعدة التاريخ" });
  const save = dates.getByRole("button", { name: "حفظ قاعدة التاريخ" });
  await rule.selectOption("closed");
  await save.click();
  await expect(dates.getByRole("alert")).toContainText("أعد تحميل");
  await dates
    .getByRole("button", { name: "إعادة تحميل قاعدة التاريخ" })
    .click();
  await rule.selectOption("closed");
  await save.click();
  await expect(dates.getByText("تم حفظ قاعدة التاريخ.")).toBeVisible();
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("edits the appointment policy in Arabic and reloads a stale version", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 760 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockSchedule(page);
  let values = {
    buffer_before_minutes: 0,
    buffer_after_minutes: 0,
    public_booking_enabled: false,
    approval_required: true,
    approval_timeout_minutes: null as number | null,
    public_change_cutoff_minutes: null as number | null,
  };
  let version = 0;
  let writes = 0;
  await page.route("**/v1/booking_policy", async (route) => {
    const request = route.request();
    expect(request.headers()["modora-workspace"]).toBe(workspace.id);
    if (request.method() === "PATCH") {
      expect(request.headers()["x-csrftoken"]).toBe("synthetic");
      writes += 1;
      if (writes === 1) {
        version = 1;
        return route.fulfill({
          status: 412,
          json: { code: "precondition_failed" },
        });
      }
      expect(request.headers()["if-match"]).toBe('"v1"');
      values = request.postDataJSON();
      version += 1;
    }
    return route.fulfill({
      headers: { ETag: `"v${version}"` },
      json: { ...values, version },
    });
  });
  await page.goto("/account/workspace");
  await page.getByText("سياسة حجز المواعيد", { exact: true }).click();
  const policy = page.getByRole("region", { name: "سياسة الحجز لمساحة العمل" });
  const save = policy.getByRole("button", { name: "حفظ سياسة الحجز" });
  const enable = policy.getByLabel("تفعيل الحجز العام");
  const deadline = policy.getByLabel("مهلة الموافقة (بالدقائق)");
  const cutoff = policy.getByLabel("مهلة التغيير للحجز العام (بالدقائق)");
  await enable.check();
  await save.click();
  expect(writes).toBe(0);
  await deadline.fill("90");
  await cutoff.fill("0");
  await save.click();
  await expect(policy.getByRole("alert")).toContainText("أعد تحميلها");
  await policy
    .getByRole("button", { name: "إعادة تحميل إعدادات الحجز" })
    .click();
  await expect(enable).not.toBeChecked();
  await enable.check();
  await deadline.fill("90");
  await cutoff.fill("0");
  await save.click();
  await expect(policy.getByText("تم حفظ إعدادات الحجز.")).toBeVisible();
  expect(values).toMatchObject({
    public_booking_enabled: true,
    approval_timeout_minutes: 90,
    public_change_cutoff_minutes: 0,
  });
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});
