import { expect, test } from "@playwright/test";

const MOCK_OFFERINGS = {
  offerings: [
    {
      slug: "solo_appointments",
      status: "available",
      waitlist_enabled: false,
      name_en: "Solo Appointments",
      name_ar: "مواعيد المستقلين",
      description_en: "Scheduling and public booking page.",
      description_ar: "جدولة المواعيد وصفحة الحجز العامة.",
      phase: "P5",
    },
    {
      slug: "team_scheduling",
      status: "coming_soon",
      waitlist_enabled: true,
      name_en: "Teams & Locations",
      name_ar: "الفرق والفروع",
      description_en: "Invite staff and manage branches.",
      description_ar: "دعوة الموظفين وإدارة الفروع.",
      phase: "P6",
    },
  ],
};

test.describe("P5.04 Landing page and opt-in waitlist", () => {
  test("EN/LTR desktop shows available + coming soon and validates consent", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
    await page.route("**/v1/public/offerings", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_OFFERINGS),
      }),
    );
    await page.route("**/v1/public/waitlist", (route) =>
      route.fulfill({
        status: 201,
        contentType: "application/json",
        body: JSON.stringify({
          status: "registered",
          offering_slug: "team_scheduling",
          locale: "en",
          already_registered: false,
        }),
      }),
    );

    await page.goto("/");
    await expect(page.getByText("Solo Appointments")).toBeVisible();
    await expect(page.getByText("Available", { exact: true })).toBeVisible();
    await expect(page.getByText("Coming Soon", { exact: true })).toBeVisible();

    await page.getByLabel("Email address").fill("clinic@example.com");
    await page.getByRole("button", { name: "Join waitlist" }).click();
    await expect(page.getByRole("alert")).toContainText("consent");

    await page.getByLabel(/I agree to receive occasional updates/).check();
    await page.getByRole("button", { name: "Join waitlist" }).click();
    await expect(page.getByRole("status")).toContainText("on the waitlist");

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);
  });

  test("AR/RTL mobile 320px has no horizontal overflow and surfaces errors", async ({
    page,
  }) => {
    await page.setViewportSize({ width: 320, height: 700 });
    await page.route("**/v1/public/offerings", (route) =>
      route.fulfill({
        status: 200,
        contentType: "application/json",
        body: JSON.stringify(MOCK_OFFERINGS),
      }),
    );
    await page.route("**/v1/public/waitlist", (route) =>
      route.fulfill({
        status: 429,
        contentType: "application/problem+json",
        body: JSON.stringify({
          code: "rate_limit_exceeded",
          detail: "Too many requests.",
        }),
      }),
    );

    await page.goto("/");
    await page.getByRole("button", { name: "العربية" }).click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth,
    );
    expect(overflow).toBe(false);

    await page.getByLabel("البريد الإلكتروني").fill("clinic@example.com");
    await page.getByLabel(/أوافق على تلقي تحديثات/).check();
    await page.getByRole("button", { name: "انضم للقائمة" }).click();
    await expect(page.getByRole("alert")).toBeVisible();
  });
});
