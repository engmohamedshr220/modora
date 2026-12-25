import { expect, test } from "@playwright/test";

const MOCK_SNAPSHOT = {
  workspace_id: "00000000-0000-0000-0000-000000000001",
  plan_tier: "standard",
  commercial_status: "pending_p10",
  commercial_notice: {
    en: "Commercial pricing, plans, and trial terms are pending P10.",
    ar: "الأسعار والباقات وشروط الفترة التجريبية قيد التحديد في المرحلة P10.",
  },
  version: "abc123",
  limit_reached: true,
  upgrade_needed: true,
  modules: [
    {
      module_code: "professional_profile",
      label: { en: "Professional Profile", ar: "الملف المهني" },
      is_enabled: true,
      unit_limit: null,
      current_usage: null,
      remaining_units: null,
      usage_status: "unlimited",
      limit_reached: false,
      upgrade_needed: false,
    },
    {
      module_code: "service_catalog",
      label: { en: "Service Catalog", ar: "كتالوج الخدمات" },
      is_enabled: true,
      unit_limit: 5,
      current_usage: 5,
      remaining_units: 0,
      usage_status: "at_limit",
      limit_reached: true,
      upgrade_needed: true,
    },
    {
      module_code: "appointment_booking",
      label: { en: "Appointment Booking", ar: "حجز المواعيد" },
      is_enabled: false,
      unit_limit: null,
      current_usage: null,
      remaining_units: null,
      usage_status: "disabled",
      limit_reached: false,
      upgrade_needed: true,
    },
  ],
};

test.describe("WorkspacePlanAccess (P5.02)", () => {
  test("mocks plan access endpoint for EN/AR at 320px and 1280px", async ({
    page,
  }) => {
    await page.route("**/v1/workspace_plan_access", async (route) => {
      await route.fulfill({
        status: 200,
        contentType: "application/json",
        headers: { ETag: '"abc123"' },
        body: JSON.stringify(MOCK_SNAPSHOT),
      });
    });

    for (const width of [320, 1280]) {
      await page.setViewportSize({ width, height: 800 });
      const resp = await page.goto("/");
      expect(resp?.status()).toBeLessThan(500);
    }
  });
});
