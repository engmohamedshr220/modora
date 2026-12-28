import { expect, test } from "@playwright/test";
import { scheduleMessages } from "../src/i18n/messages";

const email = process.env.MODORA_SCHEDULE_TEST_EMAIL;
const password = process.env.MODORA_SCHEDULE_TEST_PASSWORD;
const providerId = process.env.MODORA_SCHEDULE_TEST_PROVIDER;
const locationId = process.env.MODORA_SCHEDULE_TEST_LOCATION;
const serviceId = process.env.MODORA_SCHEDULE_TEST_SERVICE;

test("saves and reloads weekly hours through the staging API", async ({
  page,
}) => {
  test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");
  if (!email || !password || !providerId || !locationId) {
    throw new Error("Missing disposable schedule fixture");
  }

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");

  const panel = page.locator(".workspace-schedule");
  for (const locale of ["en", "ar"] as const) {
    const copy = scheduleMessages[locale];
    await page
      .getByRole("button", {
        name: locale === "en" ? "English" : "العربية",
        exact: true,
      })
      .click();
    await expect(page.locator("html")).toHaveAttribute(
      "dir",
      locale === "en" ? "ltr" : "rtl",
    );
    const openSchedule = async () => {
      await page.getByText(copy.heading, { exact: true }).click();
      await panel
        .getByRole("combobox", { name: copy.provider, exact: true })
        .selectOption(providerId);
      await panel
        .getByRole("combobox", { name: copy.location, exact: true })
        .selectOption(locationId);
      await expect(
        panel.getByText("Africa/Cairo", { exact: true }),
      ).toBeVisible();
    };
    const save = async () => {
      const saved = page.waitForResponse(
        (response) =>
          response.request().method() === "PATCH" &&
          response.url().includes("/v1/schedules/"),
      );
      await panel.getByRole("button", { name: copy.save, exact: true }).click();
      expect((await saved).status()).toBe(200);
      await expect(panel.getByText(copy.saved)).toBeVisible();
    };

    await openSchedule();
    const monday = panel.getByRole("group", { name: copy.days[0] });
    await expect(monday.getByText(copy.closed)).toBeVisible();
    for (const [index, [start, end]] of [
      ["09:00", "12:00"],
      ["13:00", "17:00"],
    ].entries()) {
      await monday.getByRole("button", { name: copy.add, exact: true }).click();
      await monday
        .getByLabel(copy.start, { exact: true })
        .nth(index)
        .fill(start);
      await monday.getByLabel(copy.end, { exact: true }).nth(index).fill(end);
    }
    await save();

    await page.reload();
    await openSchedule();
    await expect(
      monday.getByLabel(copy.start, { exact: true }).nth(0),
    ).toHaveValue("09:00");
    await expect(
      monday.getByLabel(copy.start, { exact: true }).nth(1),
    ).toHaveValue("13:00");

    const remove = monday.getByRole("button", {
      name: new RegExp(copy.remove),
    });
    await remove.first().click();
    await remove.first().click();
    await expect(monday.getByText(copy.closed)).toBeVisible();
    await save();
    await page.reload();
  }

  await test.step("applies recurring breaks, custom hours and the location holiday", async () => {
    await page.getByRole("button", { name: "English", exact: true }).click();
    await page.getByText("Weekly provider hours", { exact: true }).click();
    await panel
      .getByRole("combobox", { name: "Provider", exact: true })
      .selectOption(providerId);
    await panel
      .getByRole("combobox", { name: "Location", exact: true })
      .selectOption(locationId);
    const monday = panel.getByRole("group", { name: "Monday", exact: true });
    await monday
      .getByRole("button", { name: "Add hours", exact: true })
      .click();
    await monday.getByLabel("Start time", { exact: true }).fill("09:00");
    await monday.getByLabel("End time", { exact: true }).fill("12:00");
    await panel
      .getByRole("button", { name: "Save weekly hours", exact: true })
      .click();
    await expect(panel.getByText("Weekly hours saved.")).toBeVisible();

    await panel
      .getByText("Breaks, holidays and exceptions", { exact: true })
      .click();
    const breaks = panel.getByRole("region", { name: "Recurring breaks" });
    const mondayBreaks = breaks.getByRole("group", {
      name: "Monday",
      exact: true,
    });
    await mondayBreaks
      .getByRole("button", { name: "Add break", exact: true })
      .click();
    await mondayBreaks.getByLabel("Start time", { exact: true }).fill("10:00");
    await mondayBreaks.getByLabel("End time", { exact: true }).fill("10:30");
    const saveBreaks = breaks.getByRole("button", {
      name: "Save recurring breaks",
      exact: true,
    });
    const breakResponse = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().endsWith("/breaks"),
    );
    await saveBreaks.click();
    expect((await breakResponse).status()).toBe(200);
    await expect(breaks.getByText("Recurring breaks saved.")).toBeVisible();

    const rules = panel.getByRole("region", { name: "Date exceptions" });
    await rules.getByLabel("Local date", { exact: true }).fill("2030-01-07");
    const scope = rules.getByRole("combobox", {
      name: "Applies to",
      exact: true,
    });
    const mode = rules.getByRole("combobox", {
      name: "Date rule",
      exact: true,
    });
    const saveDate = rules.getByRole("button", {
      name: "Save date rule",
      exact: true,
    });
    await expect(rules.getByText("09:00–10:00", { exact: true })).toBeVisible();
    await expect(rules.getByText("10:30–12:00", { exact: true })).toBeVisible();
    await mode.selectOption("custom");
    await rules.getByRole("button", { name: "Add hours", exact: true }).click();
    await rules.getByLabel("Start time", { exact: true }).fill("13:00");
    await rules.getByLabel("End time", { exact: true }).fill("15:00");
    await saveDate.click();
    await expect(rules.getByText("13:00–15:00", { exact: true })).toBeVisible();

    await scope.selectOption("location");
    await mode.selectOption("closed");
    await saveDate.click();
    await expect(rules.getByText("Date rule saved.")).toBeVisible();
    await scope.selectOption("provider");
    await expect(rules.getByText("Closed", { exact: true })).toBeVisible();
    await scope.selectOption("location");
    await expect(mode).toHaveValue("closed");
    await mode.selectOption("inherit");
    await saveDate.click();
    await expect(rules.getByText("Date rule saved.")).toBeVisible();
    await scope.selectOption("provider");
    await expect(mode).toHaveValue("custom");
    await expect(rules.getByText("13:00–15:00", { exact: true })).toBeVisible();
    await mode.selectOption("inherit");
    await saveDate.click();
    await expect(rules.getByText("09:00–10:00", { exact: true })).toBeVisible();
    await mondayBreaks.getByRole("button", { name: "Remove Monday" }).click();
    await saveBreaks.click();
    await expect(breaks.getByText("Recurring breaks saved.")).toBeVisible();
    await rules
      .getByRole("button", { name: "Reload date rule", exact: true })
      .click();
    await expect(rules.getByText("09:00–12:00", { exact: true })).toBeVisible();
  });
});

test("saves an approval policy and service buffer override through the staging API", async ({
  page,
}) => {
  test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");
  if (!email || !password || !serviceId)
    throw new Error("Missing disposable policy fixture");

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");

  const policy = page.getByRole("region", { name: "Workspace booking policy" });
  const service = page.getByRole("region", { name: "Service buffers" });
  const open = () =>
    page.getByText("Appointment booking policy", { exact: true }).click();
  const before = (form: typeof policy) =>
    form.getByLabel("Buffer before (minutes)", { exact: true });
  const after = (form: typeof policy) =>
    form.getByLabel("Buffer after (minutes)", { exact: true });
  const selectService = () =>
    service
      .getByRole("combobox", { name: "Appointment service" })
      .selectOption(serviceId);
  const inherited = service.getByRole("checkbox", {
    name: "Use workspace buffers",
  });
  const changes = policy.getByLabel("Public change cutoff (minutes)");
  const deadline = policy.getByLabel("Approval deadline (minutes)");

  await open();
  await expect(policy.getByLabel("Enable public booking")).not.toBeChecked();
  await expect(policy.getByLabel("Require approval")).toBeChecked();
  await before(policy).fill("10");
  await after(policy).fill("15");
  await policy.getByLabel("Enable public booking").check();
  await deadline.fill("90");
  await changes.fill("45");
  const policyWrite = page.waitForResponse(
    (response) =>
      response.request().method() === "PATCH" &&
      response.url().endsWith("/v1/booking_policy"),
  );
  await policy
    .getByRole("button", { name: "Save booking policy", exact: true })
    .click();
  expect((await policyWrite).status()).toBe(200);
  await expect(
    policy.getByRole("button", { name: "Save booking policy", exact: true }),
  ).toBeEnabled();

  await selectService();
  await expect(inherited).toBeChecked();
  await inherited.uncheck();
  await before(service).fill("20");
  await after(service).fill("25");
  const saveBuffer = async () => {
    const write = page.waitForResponse(
      (response) =>
        response.request().method() === "PATCH" &&
        response.url().endsWith(`/v1/appointment_buffers/${serviceId}`),
    );
    await service
      .getByRole("button", { name: "Save service buffers", exact: true })
      .click();
    const response = await write;
    expect(response.status()).toBe(200);
    return response.json();
  };
  expect(await saveBuffer()).toMatchObject({
    effective_buffer_before_minutes: 20,
    effective_buffer_after_minutes: 25,
  });

  await page.reload();
  await open();
  await expect(changes).toHaveValue("45");
  await expect(deadline).toHaveValue("90");
  await selectService();
  await expect(before(service)).toHaveValue("20");
  await expect(after(service)).toHaveValue("25");
  await inherited.check();
  expect(await saveBuffer()).toMatchObject({
    buffer_before_minutes: null,
    buffer_after_minutes: null,
    effective_buffer_before_minutes: 10,
    effective_buffer_after_minutes: 15,
  });
});

test("reads location-time availability and refreshes after a reservation", async ({
  page,
}) => {
  test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");
  const availabilityProvider = process.env.MODORA_AVAILABILITY_TEST_PROVIDER;
  const availabilityLocation = process.env.MODORA_AVAILABILITY_TEST_LOCATION;
  const availabilityDate = process.env.MODORA_AVAILABILITY_TEST_DATE;
  const availabilitySlot = process.env.MODORA_AVAILABILITY_TEST_SLOT;
  const workspaceId = process.env.MODORA_SCHEDULE_TEST_WORKSPACE;
  const customerId = process.env.MODORA_SCHEDULE_TEST_CUSTOMER;
  if (
    !email ||
    !password ||
    !availabilityProvider ||
    !availabilityLocation ||
    !availabilityDate ||
    !availabilitySlot ||
    !workspaceId ||
    !customerId ||
    !serviceId
  )
    throw new Error("Missing disposable availability fixture");
  const slot = JSON.parse(availabilitySlot) as {
    local_starts_at: string;
    starts_at: string;
  };

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");
  const panel = page.locator(".workspace-appointment-availability");
  await panel.getByText("Appointment availability", { exact: true }).click();
  const offering = panel.getByRole("combobox", {
    name: "Appointment offering",
    exact: true,
  });
  const option = offering.getByRole("option", {
    name: /Availability Provider/,
  });
  await expect(option).toBeAttached();
  const value = await option.getAttribute("value");
  if (!value) throw new Error("Missing eligible availability option");
  await offering.selectOption(value);
  await panel.getByLabel("Local date", { exact: true }).fill(availabilityDate);

  const read = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/appointment_availability",
  );
  await panel
    .getByRole("button", { name: "Check availability", exact: true })
    .click();
  const response = await read;
  expect(response.status()).toBe(200);
  expect(await response.json()).toMatchObject({
    provider_id: availabilityProvider,
    date: availabilityDate,
    time_zone: "Africa/Cairo",
    duration_minutes: 30,
    slots: expect.arrayContaining([slot]),
  });
  const slots = panel.getByRole("list", { name: "Available appointments" });
  const expectedTime = slot.local_starts_at.slice(0, 16).replace("T", " ");
  const offset = slot.local_starts_at.slice(-6);
  const slotStart = slots
    .getByText(`${expectedTime} ${offset}`, { exact: true })
    .and(slots.locator("li time:first-of-type"));
  await expect(slotStart).toBeVisible();

  const reservation = await page.evaluate(
    async ({ workspace, payload }) => {
      const csrf = await fetch("/v1/identity/sessions/csrf");
      const proof = (await csrf.json()) as { csrf_token: string };
      const request = {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Modora-Workspace": workspace,
          "X-CSRFToken": proof.csrf_token,
          "Idempotency-Key": crypto.randomUUID(),
        },
        body: JSON.stringify(payload),
      };
      const booked = await fetch("/v1/appointments", request);
      const body = await booked.json();
      const path = booked.headers.get("Location");
      const detail =
        booked.ok && path?.startsWith("/v1/appointments/")
          ? await fetch(path, { headers: { "Modora-Workspace": workspace } })
          : null;
      const replay = booked.ok
        ? await fetch("/v1/appointments", request)
        : null;
      return {
        status: booked.status,
        body,
        detailStatus: detail?.status,
        detail: await detail?.json(),
        replayStatus: replay?.status,
        replayed: replay?.headers.get("Idempotent-Replayed"),
        replay: await replay?.json(),
      };
    },
    {
      workspace: workspaceId,
      payload: {
        service_id: serviceId,
        provider_id: availabilityProvider,
        location_id: availabilityLocation,
        customer_id: customerId,
        starts_at: slot.starts_at,
      },
    },
  );
  expect(reservation.status).toBe(201);
  expect(reservation.body).toMatchObject({
    status: "confirmed",
    source: "dashboard",
    starts_at: slot.starts_at,
  });
  expect(reservation.detailStatus).toBe(200);
  expect(reservation.detail).toEqual(reservation.body);
  expect(reservation.replayStatus).toBe(201);
  expect(reservation.replayed).toBe("true");
  expect(reservation.replay).toEqual(reservation.body);

  const refreshed = page.waitForResponse(
    (reply) => new URL(reply.url()).pathname === "/v1/appointment_availability",
  );
  await panel
    .getByRole("button", { name: "Check availability", exact: true })
    .click();
  expect((await refreshed).status()).toBe(200);
  await expect(slotStart).toHaveCount(0);
});

test("records an appointment from the dashboard and races an API request for another slot", async ({
  page,
}) => {
  test.skip(!process.env.MODORA_STAGING_ORIGIN, "Requires disposable staging");
  const workspace = process.env.MODORA_SCHEDULE_TEST_WORKSPACE;
  const customer = process.env.MODORA_SCHEDULE_TEST_CUSTOMER;
  const provider = process.env.MODORA_AVAILABILITY_TEST_PROVIDER;
  const location = process.env.MODORA_AVAILABILITY_TEST_LOCATION;
  const date = process.env.MODORA_AVAILABILITY_TEST_DATE;
  if (
    !email ||
    !password ||
    !workspace ||
    !customer ||
    !provider ||
    !location ||
    !serviceId ||
    !date
  ) {
    throw new Error("Missing dashboard appointment fixture");
  }

  await page.goto("/sign-in");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(page).toHaveURL(/\/account$/);
  await page.goto("/account/workspace");
  const panel = page.locator(".workspace-appointment-availability");
  await panel.getByText("Appointment availability", { exact: true }).click();
  const offering = panel.getByRole("combobox", {
    name: "Appointment offering",
    exact: true,
  });
  const option = offering.getByRole("option", {
    name: /Availability Provider/,
  });
  await expect(option).toBeAttached();
  const offeringValue = await option.getAttribute("value");
  if (!offeringValue) throw new Error("Missing dashboard offering");
  await offering.selectOption(offeringValue);

  const submit = panel.getByTestId("appointment-submit");
  const availability = panel.getByRole("list", {
    name: "Available appointments",
  });
  const isAvailabilityResponse = (response: { url(): string }) =>
    new URL(response.url()).pathname === "/v1/appointment_availability";

  async function expectRefreshedAvailability(
    response: Awaited<ReturnType<typeof page.waitForResponse>>,
    startsAt: string,
  ) {
    expect(response.status()).toBe(200);
    const body = (await response.json()) as {
      slots: Array<{ starts_at: string }>;
    };
    expect(body.slots.map((slot) => slot.starts_at)).not.toContain(startsAt);
    if (body.slots.length) await expect(availability).toBeVisible();
    else
      await expect(
        panel.getByText("No available appointments for this date."),
      ).toBeVisible();
    await expect(slotRow(startsAt)).toHaveCount(0);
  }

  function slotRow(startsAt: string) {
    return availability.getByRole("listitem").filter({
      has: page.locator(`time:first-of-type[datetime="${startsAt}"]`),
    });
  }

  async function expectDetail(appointment: { id: string }) {
    if (!workspace) throw new Error("Missing workspace ID");
    const details = await page.evaluate(
      async ({ path, workspaceId }) => {
        const response = await fetch(path, {
          headers: { "Modora-Workspace": workspaceId },
        });
        return { status: response.status, body: await response.json() };
      },
      { path: `/v1/appointments/${appointment.id}`, workspaceId: workspace },
    );
    expect(details.status).toBe(200);
    expect(details.body).toEqual(appointment);
  }

  async function prepare(weekOffset: number) {
    const futureDay = new Date(`${date}T00:00:00Z`);
    futureDay.setUTCDate(futureDay.getUTCDate() + weekOffset * 7);
    await panel
      .getByLabel("Local date", { exact: true })
      .fill(futureDay.toISOString().slice(0, 10));
    const response = page.waitForResponse(isAvailabilityResponse);
    await panel
      .getByRole("button", { name: "Check availability", exact: true })
      .click();
    const lookup = (await (await response).json()) as {
      slots: Array<{ starts_at: string; local_starts_at: string }>;
    };
    const slot = lookup.slots.find((item) =>
      item.local_starts_at.includes("T10:00:"),
    );
    if (!slot) throw new Error("Missing 10:00 dashboard slot");
    await slotRow(slot.starts_at).getByRole("button").click();
    await panel.getByTestId("appointment-customer").selectOption(customer!);
    return slot;
  }

  const firstSlot = await prepare(1);
  const created = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/appointments" &&
      response.request().method() === "POST",
  );
  const refreshedAfterCreate = page.waitForResponse(isAvailabilityResponse);
  await submit.click();
  const result = await created;
  expect(result.status()).toBe(201);
  const createdBody = (await result.json()) as {
    id: string;
    source: string;
    status: string;
    starts_at: string;
  };
  expect(createdBody).toMatchObject({
    status: "confirmed",
    source: "dashboard",
    starts_at: firstSlot.starts_at,
  });
  await expect(panel.getByTestId("appointment-confirmation")).toBeVisible();
  await expectRefreshedAvailability(
    await refreshedAfterCreate,
    firstSlot.starts_at,
  );
  await expectDetail(createdBody);

  const competingSlot = await prepare(2);
  const raceKey = await page.evaluate(() => crypto.randomUUID());
  const uiResponse = page.waitForResponse(
    (response) =>
      new URL(response.url()).pathname === "/v1/appointments" &&
      response.request().method() === "POST" &&
      response.request().headers()["idempotency-key"] !== raceKey,
  );
  const refreshedAfterRace = page.waitForResponse(isAvailabilityResponse);
  const rival = page.evaluate(
    async ({ workspace, raceKey, intent }) => {
      const csrf = await fetch("/v1/identity/sessions/csrf");
      const proof = (await csrf.json()) as { csrf_token: string };
      const response = await fetch("/v1/appointments", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Modora-Workspace": workspace,
          "X-CSRFToken": proof.csrf_token,
          "Idempotency-Key": raceKey,
        },
        body: JSON.stringify(intent),
      });
      return { status: response.status, body: await response.json() };
    },
    {
      workspace,
      raceKey,
      intent: {
        service_id: serviceId,
        provider_id: provider,
        location_id: location,
        customer_id: customer,
        starts_at: competingSlot.starts_at,
      },
    },
  );
  const [throughForm, throughApi] = await Promise.all([
    uiResponse,
    rival,
    submit.click(),
  ]);
  expect([throughForm.status(), throughApi.status].sort()).toEqual([201, 409]);
  const formBody = await throughForm.json();
  if (throughForm.status() === 409) {
    expect(formBody).toMatchObject({ code: "booking_conflict" });
    await expect(panel.getByTestId("appointment-conflict")).toBeVisible();
  } else {
    expect(throughApi.body).toMatchObject({ code: "booking_conflict" });
    await expect(panel.getByTestId("appointment-confirmation")).toBeVisible();
  }
  await expectRefreshedAvailability(
    await refreshedAfterRace,
    competingSlot.starts_at,
  );
  const winner = throughForm.status() === 201 ? formBody : throughApi.body;
  expect(winner).toMatchObject({ starts_at: competingSlot.starts_at });
  await expectDetail(winner);

  const calendar = page.getByTestId("appointment-calendar-details");
  await calendar.locator("summary").click();
  const bookingDate = createdBody.starts_at.slice(0, 10);
  await calendar.getByTestId("calendar-from").fill(bookingDate);
  const nextDay = new Date(`${bookingDate}T00:00:00Z`);
  nextDay.setUTCDate(nextDay.getUTCDate() + 1);
  await calendar
    .getByTestId("calendar-to")
    .fill(nextDay.toISOString().slice(0, 10));
  await calendar.getByRole("button", { name: "Load calendar" }).click();
  const booking = calendar.getByTestId(`calendar-item-${createdBody.id}`);
  await booking.getByRole("button", { name: "Check in", exact: true }).click();
  await booking.getByRole("button", { name: "Complete", exact: true }).click();
  await expect(booking.getByText(/^Completed/)).toBeVisible();

  const releaseData = await page.evaluate(
    async ({ workspaceId, date }) => {
      async function read(path: string) {
        const response = await fetch(path, {
          headers: { "Modora-Workspace": workspaceId },
        });
        if (!response.ok)
          throw new Error(`${path} returned ${response.status}`);
        return response.json();
      }
      const [metrics, summary, plan, audit, offerings] = await Promise.all([
        read("/v1/workspace_metrics"),
        read(`/v1/appointments/daily_summary?date=${date}`),
        read("/v1/workspace_plan_access"),
        read("/v1/workspace_audit_entries"),
        read("/v1/public/offerings"),
      ]);
      const waitlist = await fetch("/v1/public/waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: "stage-waitlist@example.invalid",
          offering_slug: "capacity",
          locale: "en",
          consent: true,
        }),
      });
      return {
        metrics,
        summary,
        plan,
        audit,
        offerings,
        waitlist: waitlist.status,
      };
    },
    { workspaceId: workspace, date: firstSlot.local_starts_at.slice(0, 10) },
  );
  expect(releaseData.summary.appointments).toContainEqual(
    expect.objectContaining({ id: createdBody.id, status: "completed" }),
  );
  expect(releaseData.metrics).toMatchObject({
    workspace_id: workspace,
    counts: { completed_appointments: 1 },
    funnel_completed: {
      first_appointment_created: true,
      first_appointment_completed: true,
    },
  });
  expect(JSON.stringify(releaseData.metrics)).not.toContain(createdBody.id);
  expect(releaseData.plan.workspace_id).toBe(workspace);
  expect(Array.isArray(releaseData.audit.results)).toBe(true);
  expect(releaseData.offerings.offerings.length).toBeGreaterThan(0);
  expect(releaseData.waitlist).toBe(201);
});
