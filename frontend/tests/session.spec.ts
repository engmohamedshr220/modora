import { expect, test, type Page } from "@playwright/test";

const base = "/v1/identity/sessions";
const status = {
  account: { email: "person@example.com" },
  idle_expires_at: "2099-01-01T00:15:00Z",
  absolute_expires_at: "2099-01-01T08:00:00Z",
  server_time: "2099-01-01T00:00:00Z",
};

async function fixture(page: Page) {
  const calls: string[] = [];
  let signedIn = false;
  let failure = 0;
  await page.route("**/v1/identity/sessions**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const method = route.request().method();
    calls.push(method + " " + path);
    if (path === base + "/csrf") {
      await route.fulfill({ json: { csrf_token: "synthetic" } });
    } else if (path === base + "/current") {
      await route.fulfill({
        status: failure || (signedIn ? 200 : 401),
        json:
          failure === 503
            ? { code: "service_unavailable" }
            : failure || !signedIn
              ? { code: "authentication_required" }
              : status,
      });
    } else if (path === base && method === "POST") {
      if (failure) {
        await route.fulfill({
          status: failure,
          json: { code: "invalid_credentials" },
        });
      } else {
        signedIn = true;
        await route.fulfill({ status: 201, json: { status: "signed_in" } });
      }
    } else if (path.endsWith("/activity")) {
      await route.fulfill({ json: status });
    } else if (path.endsWith("/revoke") || path.endsWith("/revoke-all")) {
      if (failure) {
        await route.fulfill({
          status: failure,
          json: { code: "service_unavailable" },
        });
      } else {
        signedIn = false;
        await route.fulfill({ status: 204 });
      }
    } else {
      await route.abort();
    }
  });
  return {
    calls,
    signIn: () => {
      signedIn = true;
    },
    fail: (code: number) => {
      failure = code;
    },
    expire: () => {
      signedIn = false;
    },
  };
}

for (const locale of ["en", "ar"] as const) {
  for (const width of [320, 1280]) {
    test(`sign in ${locale} at ${width}px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 800 });
      await fixture(page);
      await page.goto("/sign-in");
      await page
        .getByRole("button", { name: locale === "en" ? "English" : "العربية" })
        .click();
      await expect(page.locator("html")).toHaveAttribute(
        "dir",
        locale === "en" ? "ltr" : "rtl",
      );
      await page
        .getByLabel(locale === "en" ? "Email address" : "البريد الإلكتروني")
        .fill("person@example.com");
      const password = page.getByLabel(
        locale === "en" ? "Password" : "كلمة المرور",
        { exact: true },
      );
      await password.fill("synthetic password");
      await password.press("Enter");
      await expect(page).toHaveURL(/\/account$/);
      await expect(page.getByText("person@example.com")).toBeVisible();
      await page.reload();
      await expect(page.getByText("person@example.com")).toBeVisible();
      expect(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
      ).toBeTruthy();
      expect(
        await page.evaluate(() =>
          JSON.stringify({ ...localStorage, ...sessionStorage }),
        ),
      ).not.toContain("synthetic password");
    });
  }
}

test("account gate hides private data and recovers", async ({ page }) => {
  const state = await fixture(page);
  await page.goto("/account");
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByText("person@example.com")).toHaveCount(0);
  state.signIn();
  state.fail(503);
  await page.goto("/account");
  await expect(page.getByRole("button", { name: "Retry" })).toBeVisible();
  await expect(page.getByText("person@example.com")).toHaveCount(0);
  state.fail(0);
  await page.getByRole("button", { name: "Retry" }).click();
  await expect(page.getByText("person@example.com")).toBeVisible();
});

test("invalid credentials are localized", async ({ page }) => {
  const state = await fixture(page);
  state.fail(401);
  await page.goto("/sign-in");
  await page.getByRole("button", { name: "العربية" }).click();
  await page.getByLabel("البريد الإلكتروني").fill("person@example.com");
  await page.getByLabel("كلمة المرور", { exact: true }).fill("wrong");
  await page.getByLabel("كلمة المرور", { exact: true }).press("Enter");
  await expect(page.getByRole("alert")).toContainText(
    "البريد الإلكتروني أو كلمة المرور غير صحيحة",
  );
  await expect(page.getByLabel("البريد الإلكتروني")).toHaveValue(
    "person@example.com",
  );
});

test("activity is explicit and restored tabs revalidate", async ({ page }) => {
  await page.clock.install();
  const state = await fixture(page);
  state.signIn();
  await page.goto("/account");
  await expect(page.getByText("person@example.com")).toBeVisible();
  await page.getByRole("button", { name: "Stay signed in" }).click();
  await expect
    .poll(() => state.calls.filter((call) => call.endsWith("/activity")).length)
    .toBe(1);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "hidden",
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page.getByText("person@example.com")).toHaveCount(0);
  state.expire();
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      value: "visible",
    });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(state.calls.filter((call) => call.endsWith("/activity"))).toHaveLength(
    1,
  );
});

test("deadline causes a passive recheck", async ({ page }) => {
  await page.clock.install();
  const state = await fixture(page);
  state.signIn();
  await page.goto("/account");
  await expect(page.getByText("person@example.com")).toBeVisible();
  state.expire();
  await page.clock.fastForward(15 * 60 * 1000 + 1000);
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(state.calls.some((call) => call.endsWith("/activity"))).toBeFalsy();
});

test("sign out here clears private content", async ({ page }) => {
  const state = await fixture(page);
  state.signIn();
  await page.goto("/account");
  await expect(page.getByText("person@example.com")).toBeVisible();
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  await expect(page.getByText("person@example.com")).toHaveCount(0);
  expect(state.calls.filter((call) => call.endsWith("/revoke"))).toHaveLength(
    1,
  );
});

test("sign out everywhere requires confirmation and supports failure", async ({
  page,
}) => {
  const state = await fixture(page);
  state.signIn();
  await page.goto("/account");
  await expect(page.getByText("person@example.com")).toBeVisible();
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await page.getByRole("button", { name: "Cancel" }).click();
  expect(state.calls.some((call) => call.endsWith("/revoke-all"))).toBeFalsy();
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  state.fail(503);
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page.getByRole("alert")).toBeVisible();
  await expect(page.getByText("person@example.com")).toBeVisible();
  state.fail(0);
  await page.getByRole("button", { name: "Sign out everywhere" }).click();
  await page.getByRole("button", { name: "Confirm" }).click();
  await expect(page).toHaveURL(/\/sign-in$/);
  expect(
    state.calls.filter((call) => call.endsWith("/revoke-all")),
  ).toHaveLength(2);
});
