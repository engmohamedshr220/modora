import { expect, test, type Page } from "@playwright/test";
const workspace = {
  id: "c954be4e-e891-4345-9191-b4084a057bb3",
  name: "Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Europe/Berlin",
  created_at: "2026-12-23T10:00:00Z",
  updated_at: "2026-12-23T10:00:00Z",
};
const offering = {
  service_id: "c954be4e-e891-4345-9191-b4084a057bb4",
  provider_id: "c954be4e-e891-4345-9191-b4084a057bb5",
  location_id: "c954be4e-e891-4345-9191-b4084a057bb6",
  service_name: { en: "Consultation", ar: "استشارة" },
  provider_name: { en: "Ahmed", ar: "أحمد" },
  location_name: { en: "Clinic", ar: "العيادة" },
  time_zone: "Europe/Berlin",
};
async function fixture(page: Page) {
  const state = {
    queries: 0,
    fail: false,
    empty: false,
    pages: [] as string[],
  };
  await page.route("**/v1/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/v1/identity/sessions/current")
      return route.fulfill({
        json: {
          account: { email: "person@example.com" },
          idle_expires_at: "2099-01-01T00:15:00Z",
          absolute_expires_at: "2099-01-01T08:00:00Z",
          server_time: "2099-01-01T00:00:00Z",
        },
      });
    if (url.pathname === "/v1/workspaces/owned")
      return route.fulfill({ json: { workspace } });
    if (url.pathname === "/v1/workspaces/current")
      return route.fulfill({ json: workspace, headers: { ETag: '"v1"' } });
    if (url.pathname === "/v1/appointment_offerings") {
      state.pages.push(url.searchParams.get("cursor") ?? "");
      return route.fulfill({
        json: {
          results: [offering],
          next: url.search
            ? null
            : url.origin + "/v1/appointment_offerings?cursor=next",
          previous: url.search
            ? url.origin + "/v1/appointment_offerings?cursor=previous"
            : null,
        },
      });
    }
    if (url.pathname === "/v1/appointment_availability") {
      state.queries++;
      expect(route.request().headers()["modora-workspace"]).toBe(workspace.id);
      expect(url.searchParams.get("service_id")).toBe(offering.service_id);
      if (state.fail)
        return route.fulfill({
          status: 503,
          json: { code: "service_unavailable" },
        });
      return route.fulfill({
        json: {
          ...offering,
          date: url.searchParams.get("date"),
          duration_minutes: 15,
          slots: state.empty
            ? []
            : [
                {
                  starts_at: "2030-10-27T00:00:00Z",
                  ends_at: "2030-10-27T00:15:00Z",
                  local_starts_at: "2030-10-27T02:00:00+02:00",
                  local_ends_at: "2030-10-27T02:15:00+02:00",
                },
                {
                  starts_at: "2030-10-27T01:00:00Z",
                  ends_at: "2030-10-27T01:15:00Z",
                  local_starts_at: "2030-10-27T02:00:00+01:00",
                  local_ends_at: "2030-10-27T02:15:00+01:00",
                },
              ],
        },
      });
    }
    if (url.pathname === "/v1/capacity_bookings") {
      return route.fulfill({
        status: 403,
        json: { code: "entitlement_required" },
      });
    }
    return route.fulfill({ json: { results: [], next: null, previous: null } });
  });
  return state;
}
test("distinguishes repeated clock times and recovers from query errors", async ({
  page,
}) => {
  const state = await fixture(page);
  await page.goto("/account/workspace");
  await page.getByText("Appointment availability", { exact: true }).click();
  const card = page.locator(".workspace-appointment-availability");
  const select = card.getByRole("combobox", { name: "Appointment offering" });
  await select.selectOption({ index: 1 });
  await card.getByLabel("Local date").fill("2030-10-27");
  const check = card.getByRole("button", { name: "Check availability" });
  await check.click();
  const slots = card.getByRole("list", { name: "Available appointments" });
  await expect(slots.getByRole("listitem")).toHaveCount(2);
  await expect(slots).toContainText("+02:00");
  await expect(slots).toContainText("+01:00");
  state.fail = true;
  await check.click();
  await expect(card.getByRole("alert")).toContainText("unavailable");
  await expect(slots).toHaveCount(0);
  state.fail = false;
  state.empty = true;
  await check.click();
  await expect(
    card.getByText("No available appointments for this date."),
  ).toBeVisible();
  await card.getByRole("button", { name: "Next offerings" }).click();
  await expect(select).toHaveValue("");
  await expect(
    card.getByRole("button", { name: "Previous offerings" }),
  ).toBeVisible();
  expect(state.pages).toEqual(["", "next"]);
});
test("looks up availability in Arabic at phone width", async ({ page }) => {
  await fixture(page);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await page.goto("/account/workspace");
  await page.getByText("توافر المواعيد", { exact: true }).click();
  const card = page.locator(".workspace-appointment-availability");
  await card
    .getByRole("combobox", { name: "عرض المواعيد" })
    .selectOption({ index: 1 });
  await card.getByLabel("التاريخ المحلي").fill("2030-10-27");
  await card.getByRole("button", { name: "التحقق من التوافر" }).click();
  await expect(card.getByRole("listitem")).toHaveCount(2);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

const firstCustomer = "c954be4e-e891-4345-9191-b4084a057bb7";
const laterCustomer = "c954be4e-e891-4345-9191-b4084a057bb8";
const recordedId = "c954be4e-e891-4345-9191-b4084a057bb9";

async function setupCustomerChoices(page: Page) {
  const pages: string[] = [];
  await page.route(/\/v1\/customers(?:\?.*)?$/, async (route) => {
    const url = new URL(route.request().url());
    if (url.searchParams.get("is_active") !== "true") return route.fallback();
    expect(route.request().headers()["modora-workspace"]).toBe(workspace.id);
    expect(url.searchParams.get("limit")).toBe("25");
    const cursor = url.searchParams.get("cursor") ?? "";
    pages.push(cursor);
    return route.fulfill({
      json: {
        results: [
          {
            id: cursor ? laterCustomer : firstCustomer,
            workspace_id: workspace.id,
            full_name: cursor ? "عميل آخر" : "Appointment Customer",
            email: null,
            phone: null,
            preferred_locale: null,
            notes: "",
            is_active: true,
            version: 1,
            created_at: workspace.created_at,
            updated_at: workspace.updated_at,
          },
        ],
        next: cursor
          ? null
          : url.origin + "/v1/customers?cursor=next&is_active=true",
        previous: cursor
          ? url.origin + "/v1/customers?cursor=previous&is_active=true"
          : null,
      },
    });
  });
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic" } }),
  );
  return pages;
}

async function openBooking(page: Page, locale: "en" | "ar") {
  await page.addInitScript(
    (language) => localStorage.setItem("modora.locale", language),
    locale,
  );
  await page.goto("/account/workspace");
  await page
    .getByText(
      locale === "en" ? "Appointment availability" : "توافر المواعيد",
      { exact: true },
    )
    .click();
  const card = page.locator(".workspace-appointment-availability");
  await card
    .getByRole("combobox", {
      name: locale === "en" ? "Appointment offering" : "عرض المواعيد",
    })
    .selectOption({ index: 1 });
  await card
    .getByLabel(locale === "en" ? "Local date" : "التاريخ المحلي")
    .fill("2030-10-27");
  await card
    .getByRole("button", {
      name: locale === "en" ? "Check availability" : "التحقق من التوافر",
    })
    .click();
  await card.getByTestId("appointment-slot-1").click();
  return card;
}

test("retries the same reservation after a lost response and fences a double click", async ({
  page,
}) => {
  const state = await fixture(page);
  await setupCustomerChoices(page);
  const keys: string[] = [];
  await page.route("**/v1/appointments", async (route) => {
    const request = route.request();
    const headers = request.headers();
    const body = request.postDataJSON();
    expect(request.method()).toBe("POST");
    expect(headers["modora-workspace"]).toBe(workspace.id);
    expect(headers["x-csrftoken"]).toBe("synthetic");
    expect(body).toEqual({
      service_id: offering.service_id,
      provider_id: offering.provider_id,
      location_id: offering.location_id,
      customer_id: firstCustomer,
      starts_at: "2030-10-27T01:00:00Z",
    });
    keys.push(headers["idempotency-key"]);
    if (keys.length === 1) return route.abort("failed");
    state.empty = true;
    return route.fulfill({
      status: 201,
      headers: { ETag: '"v1"', "Idempotent-Replayed": "true" },
      json: {
        ...body,
        id: recordedId,
        ends_at: "2030-10-27T01:15:00Z",
        time_zone: offering.time_zone,
        status: "confirmed",
        version: 1,
        source: "dashboard",
      },
    });
  });
  const card = await openBooking(page, "en");
  const submit = card.getByTestId("appointment-submit");
  await expect(submit).toBeDisabled();
  await card.getByTestId("appointment-customer").selectOption(firstCustomer);
  await submit.evaluate((button: HTMLButtonElement) => {
    button.click();
    button.click();
  });
  await expect(card.getByRole("alert")).toContainText("Retry the same booking");
  expect(keys).toHaveLength(1);
  await submit.click();
  await expect(card.getByTestId("appointment-confirmation")).toContainText(
    recordedId,
  );
  await expect(
    card.getByText("No available appointments for this date."),
  ).toBeVisible();
  expect(keys).toHaveLength(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  expect(state.queries).toBe(2);
});

test("renders Arabic at phone width and refreshes a slot conflict after paging customers", async ({
  page,
}) => {
  const state = await fixture(page);
  const pages = await setupCustomerChoices(page);
  await page.setViewportSize({ width: 320, height: 800 });
  await page.route("**/v1/appointments", async (route) => {
    expect(route.request().postDataJSON()).toMatchObject({
      customer_id: laterCustomer,
      starts_at: "2030-10-27T01:00:00Z",
    });
    state.empty = true;
    return route.fulfill({ status: 409, json: { code: "booking_conflict" } });
  });
  const card = await openBooking(page, "ar");
  await card.getByTestId("appointment-customer").selectOption(firstCustomer);
  await card.getByRole("button", { name: "العملاء التاليون" }).click();
  const customer = card.getByTestId("appointment-customer");
  await expect(customer).toHaveValue("");
  await customer.selectOption(laterCustomer);
  await card.getByTestId("appointment-submit").click();
  await expect(card.getByTestId("appointment-conflict")).toContainText(
    "اختر وقتًا آخر",
  );
  await expect(customer).toHaveCount(0);
  await expect(card.getByTestId("appointment-confirmation")).toHaveCount(0);
  await expect.poll(() => state.queries).toBe(2);
  expect(pages).toEqual(["", "next"]);
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    320,
  );
});

test("clears customer details after a concealed workspace denial", async ({
  page,
}) => {
  await fixture(page);
  await setupCustomerChoices(page);
  let revoked = false;
  let deniedScopeChecks = 0;
  await page.route("**/v1/workspaces/current", (route) => {
    if (!revoked) return route.fallback();
    deniedScopeChecks++;
    return route.fulfill({ status: 404, json: { code: "not_found" } });
  });
  await page.route("**/v1/appointments", (route) => {
    revoked = true;
    return route.fulfill({ status: 404, json: { code: "not_found" } });
  });
  const card = await openBooking(page, "en");
  await card.getByTestId("appointment-customer").selectOption(firstCustomer);
  await expect(
    card.getByText("Appointment Customer", { exact: true }),
  ).toBeAttached();
  await card.getByTestId("appointment-submit").click();
  await expect(card).toHaveCount(0);
  await expect(
    page.getByText("Appointment Customer", { exact: true }),
  ).toHaveCount(0);
  await expect.poll(() => deniedScopeChecks).toBe(2);
});
