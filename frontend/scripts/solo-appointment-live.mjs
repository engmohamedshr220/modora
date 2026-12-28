import { spawn } from "node:child_process";
import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { createInterface } from "node:readline";
import { setTimeout as delay } from "node:timers/promises";

const events = [
  "onboarding.confirmed",
  "profile.published",
  "appointment.created",
  "appointment.confirmed",
  "appointment.declined",
  "appointment.checked_in",
  "appointment.completed",
];

const receiverCode = `
from base64 import b64encode
from http.server import BaseHTTPRequestHandler, HTTPServer
import json

class Receiver(BaseHTTPRequestHandler):
    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        print(json.dumps({
            "body": b64encode(raw).decode(),
            "eventId": self.headers.get("Modora-Event-Id"),
            "signature": self.headers.get("Modora-Signature"),
        }), flush=True)
        self.send_response(204)
        self.end_headers()

    def log_message(self, *args):
        pass

with HTTPServer(("127.0.0.1", 0), Receiver) as server:
    print(json.dumps({"port": server.server_port}), flush=True)
    server.serve_forever()
`;

function check(condition, message) {
  if (!condition)
    throw Object.assign(new Error(message), { code: "SOLO_CHECK" });
}

async function json(response, expected, action) {
  if (response.status() !== expected) {
    const problem = await response.json().catch(() => ({}));
    const code = /^[a-z_]+$/.test(problem.code)
      ? " (" + problem.code + ")"
      : "";
    check(false, action + " returned " + response.status() + code);
  }
  return response.json();
}

async function until(description, probe) {
  for (const end = Date.now() + 25000; Date.now() < end;) {
    const result = await probe();
    if (result) return result;
    await delay(250);
  }
  check(false, "Timed out waiting for " + description);
}

function startReceiver(compose) {
  const process = spawn(
    compose[0],
    [
      ...compose.slice(1),
      "exec",
      "-T",
      "worker",
      "python",
      "-u",
      "-c",
      receiverCode,
    ],
    { stdio: ["ignore", "pipe", "ignore"] },
  );
  const receipts = [];
  let port;
  let failed = false;
  process.on("error", () => {
    failed = true;
  });
  process.on("exit", () => {
    failed = true;
  });
  const lines = createInterface({ input: process.stdout });
  lines.on("line", (line) => {
    try {
      const item = JSON.parse(line);
      if (item.port) port = item.port;
      else receipts.push(item);
    } catch {
      failed = true;
    }
  });
  return {
    receipts,
    port: () => {
      check(!failed, "The disposable webhook receiver stopped");
      return port;
    },
    close() {
      lines.close();
      process.kill();
    },
  };
}

function matches(path, method) {
  return (response) =>
    new URL(response.url()).pathname === path &&
    response.request().method() === method;
}

async function guestBooking(
  browser,
  origin,
  slug,
  date,
  locale,
  guestName,
  guestEmail,
) {
  const context = await browser.newContext({
    viewport: { width: locale === "ar" ? 320 : 1280, height: 800 },
  });
  try {
    const page = await context.newPage();
    await page.addInitScript(
      (language) => localStorage.setItem("modora.locale", language),
      locale,
    );
    await page.goto(origin + "/p/" + slug);
    check(
      (await page.locator("html").getAttribute("dir")) ===
        (locale === "ar" ? "rtl" : "ltr"),
      "Guest locale mismatch",
    );
    const offering = page.getByTestId("public-booking-offering");
    await offering.locator("option").nth(1).waitFor({ state: "attached" });
    await offering.selectOption({ index: 1 });
    await page.getByTestId("public-booking-date").fill(date);
    const availability = page.waitForResponse(
      matches(
        "/v1/public/profiles/" + slug + "/appointment_availability",
        "GET",
      ),
    );
    await page.getByTestId("public-booking-check").click();
    const { slots } = await json(
      await availability,
      200,
      "public availability",
    );
    check(slots.length > 0, "No bookable slot");
    await page.getByTestId("public-booking-slot-0").click();
    const guest = page.getByTestId("public-booking-guest");
    if (await guest.isVisible()) await guest.click();
    await page.getByTestId("public-booking-name").fill(guestName);
    await page.getByTestId("public-booking-email").fill(guestEmail);
    const creation = page.waitForResponse(
      matches("/v1/public/profiles/" + slug + "/appointments", "POST"),
    );
    await page.getByTestId("public-booking-submit").click();
    const booking = await json(await creation, 201, "public guest booking");
    check(
      booking.status === "requested" &&
        booking.starts_at === slots[0].starts_at &&
        booking.approval_expires_at,
      "Guest booking receipt mismatch",
    );
    await page
      .getByTestId("public-booking-receipt")
      .getByText(booking.id, { exact: true })
      .waitFor();
    check(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
      "Guest booking overflows the viewport",
    );
    return booking;
  } finally {
    await context.close();
  }
}

export async function soloAppointmentWalkthrough(
  browser,
  origin,
  email,
  password,
  compose,
  command,
) {
  const context = await browser.newContext();
  const receiver = startReceiver(compose);
  const guestEmail = "p5-guest@example.invalid";
  const guestName = "Synthetic solo guest";
  const declinedEmail = "p5-decline@example.invalid";
  const declinedName = "Second synthetic guest";
  const privateContactData = [
    email,
    guestEmail,
    guestName,
    declinedEmail,
    declinedName,
  ];
  const slug = "solo-" + randomUUID().slice(0, 8);
  let stage = "owner sign-in";
  try {
    const page = await context.newPage();
    await page.goto(origin + "/sign-in");
    await page.getByRole("button", { name: "English", exact: true }).click();
    await page.getByLabel("Email address").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByRole("button", { name: "Sign in", exact: true }).click();
    await page.getByRole("link", { name: "Workspace", exact: true }).click();

    stage = "workspace creation";
    const creation = page.waitForResponse(matches("/v1/workspaces", "POST"));
    await page.getByLabel("Workspace name").fill("Synthetic Solo Clinic");
    await page.getByRole("button", { name: "Create workspace" }).click();
    const { id: workspace } = await json(
      await creation,
      201,
      "workspace creation",
    );
    const { csrf_token: csrf } = await json(
      await page.request.get(origin + "/v1/identity/sessions/csrf"),
      200,
      "session CSRF",
    );
    const session = (path, method = "GET", data, headers = {}) =>
      page.request.fetch(origin + path, {
        method,
        data,
        headers: {
          Origin: origin,
          "Modora-Workspace": workspace,
          "X-CSRFToken": csrf,
          ...(method === "GET" ? {} : { "Idempotency-Key": randomUUID() }),
          ...headers,
        },
      });

    stage = "webhook registration";
    const port = await until("webhook receiver", receiver.port);
    const endpoint = await json(
      await session("/v1/webhook_endpoints", "POST", {
        label: "Disposable solo receiver",
        url: "http://127.0.0.1:" + port + "/appointments",
        event_types: events,
      }),
      201,
      "webhook registration",
    );
    check(endpoint.signing_secret, "Webhook secret missing");

    stage = "onboarding draft and confirmation";
    const onboarding = page.getByRole("region", {
      name: "Workspace onboarding",
    });
    await onboarding
      .getByRole("checkbox", { name: "Professional Profile" })
      .check();
    await onboarding.getByRole("checkbox", { name: "Service Catalog" }).check();
    await onboarding
      .getByLabel("Onboarding notes (optional)")
      .fill("Synthetic clinic setup");
    await onboarding
      .getByRole("button", { name: "Review", exact: true })
      .click();
    await onboarding
      .getByRole("button", { name: "Save draft", exact: true })
      .click();
    await onboarding
      .getByText("Onboarding draft saved.", { exact: true })
      .waitFor();
    await page.reload();
    check(
      await onboarding
        .getByRole("checkbox", { name: "Service Catalog" })
        .isChecked(),
      "Saved draft did not resume",
    );
    const confirmation = page.waitForResponse(
      matches("/v1/onboarding/confirm", "POST"),
    );
    await onboarding
      .getByRole("button", { name: "Confirm onboarding" })
      .click();
    const confirmed = await json(
      await confirmation,
      200,
      "onboarding confirmation",
    );
    check(confirmed.status === "confirmed", "Onboarding did not confirm");

    stage = "clinic setup";
    command(
      "exec",
      "-T",
      "web",
      "python",
      "manage.py",
      "grant_appointment_booking",
      workspace,
    );
    const create = async (path, payload) =>
      json(await session(path, "POST", payload), 201, path);
    const replace = async (path, payload) => {
      const snapshot = await session(path);
      await json(snapshot, 200, path);
      return json(
        await session(path, "PATCH", payload, {
          "If-Match": snapshot.headers().etag,
        }),
        200,
        path,
      );
    };
    const location = await create("/v1/locations", {
      name: { en: "Solo clinic", ar: "العيادة" },
      kind: "virtual",
      time_zone: "UTC",
    });
    const service = await create("/v1/services", {
      name: { en: "Consultation", ar: "استشارة" },
      duration_minutes: 30,
      currency: "EGP",
    });
    const provider = await create("/v1/providers", {
      display_name: { en: "Clinic owner", ar: "صاحب العيادة" },
      link_current_member: true,
    });
    const offering = {
      location_id: location.id,
      service_id: service.id,
      provider_id: provider.id,
    };
    await create("/v1/provider_assignments", offering);
    const tomorrow = new Date(Date.now() + 86400000);
    const date = tomorrow.toISOString().slice(0, 10);
    await replace("/v1/schedules/" + provider.id + "/" + location.id, {
      weekly_hours: [
        {
          weekday: tomorrow.getUTCDay() || 7,
          start_minute: 540,
          end_minute: 720,
        },
      ],
    });
    await replace("/v1/customer_identity_policy", {
      allow_guest_booking: true,
    });
    await replace("/v1/booking_policy", {
      buffer_before_minutes: 0,
      buffer_after_minutes: 0,
      public_booking_enabled: true,
      approval_required: true,
      approval_timeout_minutes: 45,
      public_change_cutoff_minutes: 30,
    });
    await json(
      await session("/v1/profile", "PATCH", {
        slug,
        display_name: { en: "Synthetic Solo Clinic", ar: "العيادة التجريبية" },
      }),
      200,
      "profile draft",
    );

    stage = "profile publishing";
    await page.reload();
    const publication = page.waitForResponse(
      matches("/v1/profile/publish", "POST"),
    );
    await page
      .getByRole("button", { name: "Publish profile", exact: true })
      .click();
    await json(await publication, 200, "publishing");
    await page.locator('a[href="/p/' + slug + '"]').waitFor();

    stage = "public guest bookings";
    const accepted = await guestBooking(
      browser,
      origin,
      slug,
      date,
      "ar",
      guestName,
      guestEmail,
    );
    const declined = await guestBooking(
      browser,
      origin,
      slug,
      date,
      "en",
      declinedName,
      declinedEmail,
    );
    check(
      accepted.starts_at !== declined.starts_at,
      "The requested slot remained available",
    );

    stage = "operator daily bookings and outcomes";
    const daily = "/v1/appointments/daily_summary?date=" + date;
    const summary = await json(
      await session(daily),
      200,
      "daily bookings before decision",
    );
    check(
      summary.counts.requested === 2 &&
        summary.next_actions.some(
          (action) => action.kind === "confirm_pending",
        ),
      "Requests missing from daily actions",
    );
    await page.reload();
    const dailyPanel = page.getByRole("region", {
      name: "Daily bookings & next actions",
    });
    await dailyPanel.getByLabel("Date", { exact: true }).fill(date);
    await dailyPanel
      .getByText("Confirm pending requests", { exact: true })
      .waitFor();
    const transition = async (id, action, testId, state) => {
      const response = page.waitForResponse(
        matches("/v1/appointments/" + id + "/" + action, "POST"),
      );
      await page.getByTestId("appointment-" + testId + "-" + id).click();
      const appointment = await json(await response, 200, action);
      check(
        appointment.id === id && appointment.status === state,
        "Unexpected appointment state after " + action,
      );
    };
    await transition(accepted.id, "confirm", "confirm", "confirmed");
    await transition(declined.id, "decline", "decline", "declined");

    const calendar = page.getByTestId("appointment-calendar-details");
    await calendar.locator("summary").click();
    await calendar.getByTestId("calendar-from").fill(date);
    tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
    await calendar
      .getByTestId("calendar-to")
      .fill(tomorrow.toISOString().slice(0, 10));
    await calendar.getByTestId("calendar-load").click();
    await transition(accepted.id, "check_in", "check-in", "checked_in");
    await transition(accepted.id, "complete", "complete", "completed");

    stage = "external API reconciliation";
    const credential = await json(
      await session("/v1/api_credentials", "POST", {
        label: "Disposable external verifier",
        scopes: ["appointments:read", "workspace_metrics:read"],
      }),
      201,
      "credential issuance",
    );
    const external = async (path) => {
      const response = await fetch(origin + path, {
        headers: { Authorization: "Bearer " + credential.secret },
      });
      check(
        response.status === 200,
        path + " external read returned " + response.status,
      );
      return response.json();
    };
    const completed = await external("/v1/appointments/" + accepted.id);
    const rejected = await external("/v1/appointments/" + declined.id);
    const metrics = await external("/v1/workspace_metrics");
    const finalSummary = await external(daily);
    check(
      completed.status === "completed" &&
        rejected.status === "declined" &&
        finalSummary.counts.completed === 1 &&
        finalSummary.counts.declined === 1,
      "External appointment state disagrees with the dashboard",
    );
    check(
      metrics.workspace_id === workspace &&
        [
          "onboarding_confirmed",
          "profile_published",
          "first_appointment_created",
          "first_appointment_completed",
        ].every((milestone) => metrics.funnel_completed[milestone]) &&
        metrics.counts.total_appointments === 2 &&
        metrics.counts.completed_appointments === 1,
      "Funnel metrics are incomplete",
    );
    check(
      [...privateContactData, accepted.id, declined.id].every(
        (value) => !JSON.stringify(metrics).includes(value),
      ),
      "Metrics contain private booking data",
    );

    stage = "signed receipt reconciliation";
    const expected = [
      "onboarding.confirmed",
      "profile.published",
      "appointment.created:" + accepted.id,
      "appointment.created:" + declined.id,
      "appointment.confirmed:" + accepted.id,
      "appointment.declined:" + declined.id,
      "appointment.checked_in:" + accepted.id,
      "appointment.completed:" + accepted.id,
    ].sort();
    const deliveries = await until(
      "successful webhook deliveries",
      async () => {
        const body = await json(
          await session(
            "/v1/webhook_deliveries?endpoint_id=" +
              endpoint.id +
              "&status=succeeded",
          ),
          200,
          "delivery history",
        );
        return body.results.length >= expected.length ? body.results : null;
      },
    );
    const verifyReceipt = ({ body, eventId, signature }) => {
      const raw = Buffer.from(body, "base64");
      const envelope = JSON.parse(raw);
      const parsed = /^t=(\d+),v1=([a-f0-9]{64})$/.exec(signature ?? "");
      check(
        parsed && Math.abs(Date.now() / 1000 - Number(parsed[1])) < 120,
        "Invalid signature envelope",
      );
      const digest = createHmac("sha256", endpoint.signing_secret)
        .update(parsed[1] + ".")
        .update(raw)
        .digest();
      check(
        timingSafeEqual(digest, Buffer.from(parsed[2], "hex")),
        "Invalid delivery HMAC",
      );
      check(
        envelope.id === eventId &&
          envelope.workspace_id === workspace &&
          deliveries.some(
            (delivery) =>
              delivery.event_id === eventId &&
              delivery.event_type === envelope.type,
          ),
        "Receipt does not match the tenant delivery history",
      );
      check(
        privateContactData.every((value) => !raw.includes(value)),
        "Webhook leaked private guest data",
      );
      return envelope.type.startsWith("appointment.")
        ? envelope.type + ":" + envelope.data.id
        : envelope.type;
    };
    const receivedTransitions = receiver.receipts.map(verifyReceipt).sort();
    check(
      new Set(receiver.receipts.map((receipt) => receipt.eventId)).size ===
        expected.length &&
        JSON.stringify(receivedTransitions) === JSON.stringify(expected),
      "Missing, unexpected, or duplicate lifecycle receipt",
    );
    const completedDelivery = deliveries.find(
      (delivery) => delivery.event_type === "appointment.completed",
    );
    check(completedDelivery, "Completion delivery missing");
    const original = receiver.receipts.find(
      (receipt) => receipt.eventId === completedDelivery.event_id,
    );
    const replayPath =
      "/v1/webhook_deliveries/" + completedDelivery.id + "/replay";
    const replayHeader = { "Idempotency-Key": randomUUID() };
    await json(
      await session(replayPath, "POST", {}, replayHeader),
      202,
      "delivery replay",
    );
    const repeated = await session(replayPath, "POST", {}, replayHeader);
    await json(repeated, 202, "delivery replay retry");
    check(
      repeated.headers()["idempotent-replayed"] === "true",
      "Replay retry was not idempotent",
    );
    const replay = await until(
      "replayed completion receipt",
      () => receiver.receipts[expected.length],
    );
    verifyReceipt(replay);
    check(
      replay.eventId === original.eventId && replay.body === original.body,
      "Redelivery changed the deduplication ID or event body",
    );
    await until("persisted replay attempt", async () => {
      const detail = await json(
        await session("/v1/webhook_deliveries/" + completedDelivery.id),
        200,
        "delivery replay history",
      );
      return detail.status === "succeeded" && detail.attempt_count === 2;
    });
    check(
      receiver.receipts.length === expected.length + 1,
      "Replay retry dispatched an extra receipt",
    );
    await page.goto(origin + "/account");
    await page.getByRole("button", { name: "Sign out", exact: true }).click();
    await page.waitForURL("**/sign-in");
    console.log(
      "P5.07 passed: one registered owner and workspace, two public requests (AR and EN), one completed and one declined, external API and funnel metrics reconciled, eight signed events and one idempotent redelivery verified.",
    );
  } catch (error) {
    check(
      false,
      stage + (error.code === "SOLO_CHECK" ? " — " + error.message : ""),
    );
  } finally {
    await context.close();
    receiver.close();
  }
}
