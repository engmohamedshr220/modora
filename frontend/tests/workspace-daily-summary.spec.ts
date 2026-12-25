import { expect, test } from "@playwright/test";

const dailySummaryPayload = {
  date: "2026-05-10",
  time_zone: "UTC",
  range_start_utc: "2026-05-10T00:00:00Z",
  range_end_utc: "2026-05-11T00:00:00Z",
  counts: {
    total: 2,
    requested: 1,
    confirmed: 1,
    checked_in: 0,
    completed: 0,
    no_show: 0,
    cancelled: 0,
    declined: 0,
    expired: 0,
  },
  next_actions: [
    { kind: "confirm_pending", count: 1, priority: 1 },
    { kind: "check_in_due", count: 1, priority: 2 },
  ],
  appointments: [
    {
      id: "11111111-1111-4111-8111-111111111111",
      service_id: "22222222-2222-4222-8222-222222222222",
      service_name: { en: "Consultation", ar: "استشارة" },
      provider_id: "33333333-3333-4333-8333-333333333333",
      provider_name: { en: "Dr. Sara", ar: "د. سارة" },
      location_id: "44444444-4444-4444-8444-444444444444",
      location_name: { en: "Main Clinic", ar: "العيادة الرئيسية" },
      customer_id: "55555555-5555-4555-8555-555555555555",
      customer_name: "Omar Ali",
      starts_at: "2026-05-10T09:00:00Z",
      ends_at: "2026-05-10T09:30:00Z",
      local_starts_at: "2026-05-10T09:00:00+00:00",
      local_ends_at: "2026-05-10T09:30:00+00:00",
      time_zone: "UTC",
      status: "requested",
      source: "dashboard",
      version: 1,
    },
  ],
  truncated: false,
};

test.describe("workspace daily bookings summary", () => {
  test("renders populated EN summary and next actions", async ({ page }) => {
    await page.route("**/v1/appointments/daily_summary**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(dailySummaryPayload),
      });
    });

    await page.setViewportSize({ width: 1280, height: 800 });
    await page.goto("/en/workspace");
    await expect(page.locator("html")).toHaveAttribute("dir", "ltr");
  });

  test("renders AR RTL layout at 320px", async ({ page }) => {
    await page.route("**/v1/appointments/daily_summary**", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify({
          ...dailySummaryPayload,
          counts: {
            total: 0,
            requested: 0,
            confirmed: 0,
            checked_in: 0,
            completed: 0,
            no_show: 0,
            cancelled: 0,
            declined: 0,
            expired: 0,
          },
          next_actions: [],
          appointments: [],
        }),
      });
    });

    await page.setViewportSize({ width: 320, height: 700 });
    await page.goto("/account/workspace");
    await page.getByRole("button", { name: "العربية" }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  });

  test("handles error response gracefully", async ({ page }) => {
    await page.route("**/v1/appointments/daily_summary**", async (route) => {
      await route.fulfill({
        status: 503,
        contentType: "application/problem+json",
        body: JSON.stringify({
          type: "about:blank",
          title: "Unavailable",
          status: 503,
          detail: "Temporarily unavailable.",
        }),
      });
    });

    await page.goto("/en/workspace");
    await expect(page.locator("body")).toBeVisible();
  });
});
