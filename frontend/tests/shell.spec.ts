import { expect, test, type Page } from "@playwright/test";

test.use({ locale: "en-US" });

async function expectShell(page: Page, locale: "en" | "ar") {
  const english = locale === "en";
  const heading = english
    ? "Run your business operations with clarity and confidence"
    : "أدر عمليات عملك بوضوح وثقة";
  const groupName = english ? "Language" : "اللغة";
  await expect(page.locator("html")).toHaveAttribute("lang", locale);
  await expect(page.locator("html")).toHaveAttribute(
    "dir",
    english ? "ltr" : "rtl",
  );
  await expect(page).toHaveTitle(
    english ? "Modora | Home" : "Modora | الرئيسية",
  );
  await expect(
    page.getByRole("main").getByRole("heading", { level: 1 }),
  ).toHaveText(heading);
  const group = page.getByRole("group", { name: groupName });
  await expect(group.getByRole("button", { name: "English" })).toHaveAttribute(
    "aria-pressed",
    String(english),
  );
  await expect(group.getByRole("button", { name: "العربية" })).toHaveAttribute(
    "aria-pressed",
    String(!english),
  );
}

for (const width of [320, 1280]) {
  test(`keyboard switching and layout at ${width}px`, async ({
    page,
    baseURL,
  }) => {
    await page.setViewportSize({ width, height: 800 });
    const requests: string[] = [];
    const navigations: string[] = [];
    page.on("request", (request) => requests.push(request.url()));
    page.on("framenavigated", (frame) => {
      if (frame === page.mainFrame()) navigations.push(frame.url());
    });
    await page.goto("/");
    await expectShell(page, "en");
    const english = page.getByRole("button", { name: "English" });
    const arabic = page.getByRole("button", { name: "العربية" });

    async function checkLayout(rtl: boolean) {
      const sizes = await page.evaluate(() => ({
        viewport: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth,
        elements: [
          ...document.querySelectorAll("header, main, h1, button"),
        ].map((element) => {
          const rect = element.getBoundingClientRect();
          return {
            left: rect.left,
            right: rect.right,
            width: rect.width,
            height: rect.height,
          };
        }),
      }));
      expect(sizes.scroll).toBeLessThanOrEqual(sizes.viewport);
      for (const rect of sizes.elements) {
        expect(rect.left).toBeGreaterThanOrEqual(0);
        expect(rect.right).toBeLessThanOrEqual(width);
        expect(rect.width).toBeGreaterThan(0);
        expect(rect.height).toBeGreaterThan(0);
      }
      if (width === 1280) {
        const brand = await page
          .getByText("Modora", { exact: true })
          .boundingBox();
        const controls = await page.getByRole("group").boundingBox();
        expect(brand).not.toBeNull();
        expect(controls).not.toBeNull();
        if (rtl)
          expect(brand!.x).toBeGreaterThan(controls!.x + controls!.width);
        else expect(brand!.x + brand!.width).toBeLessThan(controls!.x);
      }
    }

    await checkLayout(false);
    await page.keyboard.press("Tab");
    await expect(english).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(arabic).toBeFocused();
    await page.keyboard.press("Enter");
    await expectShell(page, "ar");
    await expect(arabic).toBeFocused();
    await checkLayout(true);
    await page.keyboard.press("Shift+Tab");
    await expect(english).toBeFocused();
    await page.keyboard.press("Space");
    await expectShell(page, "en");
    await expect(english).toBeFocused();
    await page.keyboard.press("Shift+Tab");
    await expect(english).not.toBeFocused();
    await expect(page).toHaveURL(`${baseURL}/`);
    expect(navigations).toHaveLength(1);
    expect(requests.length).toBeGreaterThan(0);
    expect(
      requests.every((url) => new URL(url).origin === new URL(baseURL!).origin),
    ).toBe(true);
  });
}
