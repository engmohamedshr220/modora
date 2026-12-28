import { expect, test, type Page } from "@playwright/test";

const workspaceId = "11111111-1111-4111-8111-111111111111";
const ownerMembershipId = "22222222-2222-4222-8222-222222222221";
const staffMembershipId = "22222222-2222-4222-8222-222222222222";
const inviteOneId = "33333333-3333-4333-8333-333333333331";
const inviteTwoId = "33333333-3333-4333-8333-333333333332";
const validToken = "msi_abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG";

const workspace = {
  id: workspaceId,
  name: "Cairo Clinic",
  default_locale: "en",
  currency: "EGP",
  time_zone: "Africa/Cairo",
  created_at: "2026-12-25T09:00:00Z",
  updated_at: "2026-12-25T10:15:00Z",
};

async function mockOwnerBase(page: Page) {
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/current") ||
      url.includes("/v1/workspaces/accessible") ||
      url.includes("/v1/staff_invitations") ||
      url.includes("/v1/memberships") ||
      url.includes("/v1/workspace_plan_access")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      status: 200,
      json: { next: null, previous: null, results: [] },
    });
  });
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic-csrf" } }),
  );
  await page.route("**/v1/identity/sessions/current", (route) =>
    route.fulfill({
      json: {
        account: { email: "owner@example.test" },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    }),
  );
  await page.route("**/v1/workspaces/owned", (route) =>
    route.fulfill({ json: { workspace } }),
  );
  await page.route("**/v1/workspaces/current", (route) =>
    route.fulfill({
      headers: { ETag: '"v1"' },
      json: workspace,
    }),
  );
  await page.route("**/v1/workspaces/accessible**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [
          {
            workspace,
            membership: {
              id: ownerMembershipId,
              role: "owner",
              status: "active",
              created_at: "2026-12-25T09:00:00Z",
              updated_at: "2026-12-25T09:00:00Z",
            },
          },
        ],
      },
    }),
  );
  await page.route("**/v1/workspace_plan_access", (route) =>
    route.fulfill({ status: 404, json: { code: "not_found" } }),
  );
}

test("owner invites staff, revokes pending invitation, and revokes active member with owner protection (EN LTR)", async ({
  page,
}) => {
  const invitations: Array<Record<string, unknown>> = [
    {
      id: inviteOneId,
      workspace_id: workspaceId,
      email: "pending@example.test",
      role: "provider",
      locale: "en",
      status: "pending",
      delivery_state: "sent",
      delivery_attempt_count: 1,
      sent_at: "2026-12-25T10:00:00Z",
      expires_at: "2027-01-01T10:00:00Z",
      accepted_at: null,
      revoked_at: null,
      membership_id: null,
      created_at: "2026-12-25T10:00:00Z",
      updated_at: "2026-12-25T10:00:00Z",
    },
  ];
  const memberships: Array<Record<string, unknown>> = [
    {
      id: ownerMembershipId,
      workspace_id: workspaceId,
      user_id: "99999999-9999-4999-8999-999999999991",
      user_email: "owner@example.test",
      role: "owner",
      status: "active",
      revoked_at: null,
      created_at: "2026-12-25T09:00:00Z",
      updated_at: "2026-12-25T09:00:00Z",
    },
    {
      id: staffMembershipId,
      workspace_id: workspaceId,
      user_id: "99999999-9999-4999-8999-999999999992",
      user_email: "desk@example.test",
      role: "receptionist",
      status: "active",
      revoked_at: null,
      created_at: "2026-12-25T09:30:00Z",
      updated_at: "2026-12-25T09:30:00Z",
    },
  ];

  await mockOwnerBase(page);
  await page.route("**/v1/staff_invitations**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: invitations },
      });
    }
    if (req.method() === "POST" && url.pathname === "/v1/staff_invitations") {
      const body = req.postDataJSON() as { email: string; role: string };
      expect(req.headers()["idempotency-key"]).toBeTruthy();
      const created = {
        id: inviteTwoId,
        workspace_id: workspaceId,
        email: body.email,
        role: body.role,
        locale: "en",
        status: "pending",
        delivery_state: "pending",
        delivery_attempt_count: 0,
        sent_at: null,
        expires_at: "2027-01-02T10:00:00Z",
        accepted_at: null,
        revoked_at: null,
        membership_id: null,
        created_at: "2026-12-26T10:00:00Z",
        updated_at: "2026-12-26T10:00:00Z",
      };
      invitations.push(created);
      return route.fulfill({
        status: 201,
        headers: { ETag: '"staff-invitation-v1:two"' },
        json: created,
      });
    }
    if (req.method() === "POST" && url.pathname.endsWith("/revoke")) {
      const target = invitations.find((item) =>
        url.pathname.includes(String(item.id)),
      );
      if (target) {
        target.status = "revoked";
        target.delivery_state = "suppressed";
        target.revoked_at = "2026-12-26T11:00:00Z";
      }
      return route.fulfill({ status: 200, json: target });
    }
    return route.fallback();
  });

  await page.route("**/v1/memberships**", (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (req.method() === "GET") {
      return route.fulfill({
        json: { next: null, previous: null, results: memberships },
      });
    }
    if (req.method() === "POST" && url.pathname.endsWith("/revoke")) {
      const target = memberships.find((item) =>
        url.pathname.includes(String(item.id)),
      );
      if (target) {
        target.status = "revoked";
        target.revoked_at = "2026-12-26T12:00:00Z";
      }
      return route.fulfill({ status: 200, json: target });
    }
    return route.fallback();
  });

  await page.goto("/account/workspace");
  const team = page.locator(".workspace-team");
  await expect(
    team.getByRole("heading", { name: "Team", exact: true }),
  ).toBeVisible();

  // Invite a new receptionist
  await team.getByLabel("Email address").fill("newstaff@example.test");
  await team.getByLabel("Role").selectOption("receptionist");
  await team.getByRole("button", { name: "Send invitation" }).click();
  await expect(
    team.getByText("Invitation created. A bilingual email has been queued."),
  ).toBeVisible();
  await expect(team.getByText("newstaff@example.test")).toBeVisible();

  // Revoke pending invitation via confirmation dialog
  await team.getByRole("button", { name: "Revoke invitation" }).first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(team.getByText("Invitation revoked.")).toBeVisible();

  // Owner row has NO revoke button; only receptionist row has "Revoke access"
  await expect(team.getByRole("button", { name: "Revoke access" })).toHaveCount(
    1,
  );
  await team.getByRole("button", { name: "Revoke access" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.getByRole("button", { name: "Confirm revoke" }).click();
  await expect(
    team.getByText("Staff access revoked immediately."),
  ).toBeVisible();
  await expect(team.getByRole("button", { name: "Revoke access" })).toHaveCount(
    0,
  );
});

test("signed-out invitee strips token fragment, signs in via safe next, and accepts invitation", async ({
  page,
}) => {
  let signedIn = false;
  await page.route("**/v1/identity/sessions/csrf", (route) =>
    route.fulfill({ json: { csrf_token: "synthetic-csrf" } }),
  );
  await page.route("**/v1/identity/sessions/current", (route) => {
    if (!signedIn) {
      return route.fulfill({
        status: 401,
        json: { code: "authentication_required" },
      });
    }
    return route.fulfill({
      json: {
        account: { email: "invitee@example.test" },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    });
  });
  await page.route("**/v1/identity/sessions", (route) => {
    if (route.request().method() === "POST") {
      signedIn = true;
      return route.fulfill({
        status: 201,
        json: { account: { email: "invitee@example.test" } },
      });
    }
    return route.fallback();
  });
  await page.route("**/v1/staff_invitations/accept", (route) => {
    const body = route.request().postDataJSON() as { token: string };
    expect(body.token).toBe(validToken);
    expect(route.request().headers()["idempotency-key"]).toBeTruthy();
    return route.fulfill({
      status: 200,
      json: {
        membership: {
          id: staffMembershipId,
          workspace_id: workspaceId,
          user_id: "99999999-9999-4999-8999-999999999992",
          user_email: "invitee@example.test",
          role: "receptionist",
          status: "active",
          revoked_at: null,
          created_at: "2026-12-26T10:00:00Z",
          updated_at: "2026-12-26T10:00:00Z",
        },
        workspace: { id: workspaceId, name: "Cairo Clinic" },
      },
    });
  });

  await page.goto(`/accept-invitation#token=${validToken}`);
  // Hash token must be stripped immediately
  await expect(page).toHaveURL(/\/accept-invitation$/);
  await expect(
    page.getByRole("link", { name: "Sign in to accept" }),
  ).toHaveAttribute("href", "/sign-in?next=%2Faccept-invitation");

  // Follow safe sign-in link
  await page.getByRole("link", { name: "Sign in to accept" }).click();
  await expect(page).toHaveURL(/\/sign-in\?next=%2Faccept-invitation$/);
  await page.getByLabel("Email address").fill("invitee@example.test");
  await page.getByLabel("Password").fill("a very strong passphrase 1234");
  await page.getByRole("button", { name: "Sign in" }).click();

  // Returned to /accept-invitation with token preserved in sessionStorage
  await expect(page).toHaveURL(/\/accept-invitation$/);
  await expect(page.getByLabel("Invitation code")).toHaveValue(validToken);
  await page.getByRole("button", { name: "Accept invitation" }).click();
  await expect(
    page.getByRole("heading", { name: "Invitation accepted" }),
  ).toBeVisible();
  await expect(
    page.getByRole("link", { name: "Open workspace" }),
  ).toHaveAttribute("href", `/account/workspace?workspace=${workspaceId}`);
});

test("Arabic RTL mobile (320px) team management has zero horizontal overflow", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await page.addInitScript(() => localStorage.setItem("modora.locale", "ar"));
  await mockOwnerBase(page);
  await page.route("**/v1/staff_invitations**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [
          {
            id: inviteOneId,
            workspace_id: workspaceId,
            email: "staff.ar@example.test",
            role: "receptionist",
            locale: "ar",
            status: "pending",
            delivery_state: "pending",
            delivery_attempt_count: 0,
            sent_at: null,
            expires_at: "2027-01-01T10:00:00Z",
            accepted_at: null,
            revoked_at: null,
            membership_id: null,
            created_at: "2026-12-25T10:00:00Z",
            updated_at: "2026-12-25T10:00:00Z",
          },
        ],
      },
    }),
  );
  await page.route("**/v1/memberships**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: [
          {
            id: ownerMembershipId,
            workspace_id: workspaceId,
            user_id: "99999999-9999-4999-8999-999999999991",
            user_email: "owner@example.test",
            role: "owner",
            status: "active",
            revoked_at: null,
            created_at: "2026-12-25T09:00:00Z",
            updated_at: "2026-12-25T09:00:00Z",
          },
        ],
      },
    }),
  );

  await page.goto("/account/workspace");
  await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
  await expect(
    page.getByRole("heading", { name: "الفريق", exact: true }),
  ).toBeVisible();
  await expect(page.getByText("staff.ar@example.test")).toBeVisible();
  const overflow = await page.evaluate(
    () =>
      document.documentElement.scrollWidth >
      document.documentElement.clientWidth,
  );
  expect(overflow).toBe(false);
});

test("revoked staff member immediately loses workspace UI on authority loss", async ({
  page,
}) => {
  let revoked = false;
  await page.route("**/v1/**", (route) => {
    const url = route.request().url();
    if (
      url.includes("/v1/identity/sessions/") ||
      url.includes("/v1/workspaces/owned") ||
      url.includes("/v1/workspaces/accessible")
    ) {
      return route.fallback();
    }
    return route.fulfill({
      status: 200,
      json: { next: null, previous: null, results: [] },
    });
  });
  await page.route("**/v1/identity/sessions/current", (route) =>
    route.fulfill({
      json: {
        account: { email: "staff@example.test" },
        idle_expires_at: "2099-01-01T00:15:00Z",
        absolute_expires_at: "2099-01-01T08:00:00Z",
        server_time: "2099-01-01T00:00:00Z",
      },
    }),
  );
  await page.route("**/v1/workspaces/owned", (route) =>
    route.fulfill({ json: { workspace: null } }),
  );
  await page.route("**/v1/workspaces/accessible**", (route) =>
    route.fulfill({
      json: {
        next: null,
        previous: null,
        results: revoked
          ? []
          : [
              {
                workspace,
                membership: {
                  id: staffMembershipId,
                  role: "receptionist",
                  status: "active",
                  created_at: "2026-12-25T09:30:00Z",
                  updated_at: "2026-12-25T09:30:00Z",
                },
              },
            ],
      },
    }),
  );

  await page.goto(`/account/workspace?workspace=${workspaceId}`);
  await expect(
    page.getByText("You are viewing this workspace with staff access."),
  ).toBeVisible();

  // Revoke membership and trigger authority revalidation
  revoked = true;
  await page.evaluate(() =>
    window.dispatchEvent(new Event("workspace-authority-lost")),
  );
  await expect(
    page.getByText(
      "You no longer have access to this workspace. Access has been removed.",
    ),
  ).toBeVisible();
  await expect(
    page.getByText("You are viewing this workspace with staff access."),
  ).toHaveCount(0);
});
