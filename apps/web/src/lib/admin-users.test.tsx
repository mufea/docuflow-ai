import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  type AdminUser,
  adminUserCells,
  blockConfirmation,
  buildAdminUsersQuery,
  deleteConfirmation,
  deleteConfirmationMatches,
  pageWindow,
  statusLabel,
  unblockConfirmation,
  userActionState,
  usersListState,
  validateAdminUserEdit,
} from "./admin-users";

function sample(partial: Partial<AdminUser> = {}): AdminUser {
  return {
    id: "user-1",
    email: "ada@example.com",
    name: "Ada Lovelace",
    role: "user",
    plan_slug: "free",
    is_active: true,
    status: "active",
    email_verified: true,
    created_at: "2026-03-01T00:00:00.000Z",
    deleted_at: null,
    credits_balance: 40,
    credits_reserved: 0,
    credits_available: 40,
    ...partial,
  };
}

function UserTable({
  users,
  state,
}: {
  users: AdminUser[];
  state: ReturnType<typeof usersListState>;
}) {
  if (state.kind === "loading" || state.kind === "error" || state.kind === "empty") {
    return createElement("p", { role: "status" }, state.message);
  }
  return createElement(
    "table",
    null,
    createElement(
      "tbody",
      null,
      users.map((user) =>
        createElement(
          "tr",
          { key: user.id },
          adminUserCells(user).map((cell) => createElement("td", { key: cell.key }, cell.value)),
        ),
      ),
    ),
  );
}

describe("admin user query", () => {
  it("always sends a page so the client does not load every user", () => {
    const path = buildAdminUsersQuery({ q: " Ada ", status: "blocked", plan: " pro ", page: 2, pageSize: 20 });
    expect(path).toContain("page=2");
    expect(path).toContain("page_size=20");
    expect(path).toContain("q=Ada");
    expect(path).toContain("status=blocked");
    expect(path).toContain("plan=pro");
  });

  it("defaults page and page size", () => {
    expect(buildAdminUsersQuery({})).toBe("/v1/admin/users?page=1&page_size=20");
  });
});

describe("admin user list rendering", () => {
  it("renders identity, registration, role, plan, credits, and status", () => {
    const user = sample();
    const html = renderToStaticMarkup(createElement(UserTable, { users: [user], state: usersListState({ loading: false, error: null, count: 1 }) }));
    expect(html).toContain("user-1");
    expect(html).toContain("Ada Lovelace");
    expect(html).toContain("ada@example.com");
    expect(html).toContain("1 Mar 2026");
    expect(html).toContain("user");
    expect(html).toContain("free");
    expect(html).toContain("40");
    expect(html).toContain("Active");
    expect(html).not.toContain("password");
  });

  it("renders loading, empty, and error states", () => {
    const loading = renderToStaticMarkup(
      createElement(UserTable, { users: [], state: usersListState({ loading: true, error: null, count: 0 }) }),
    );
    expect(loading).toContain("Loading users…");
    const empty = renderToStaticMarkup(
      createElement(UserTable, { users: [], state: usersListState({ loading: false, error: null, count: 0 }) }),
    );
    expect(empty).toContain("No users match these filters.");
    const failed = renderToStaticMarkup(
      createElement(UserTable, {
        users: [],
        state: usersListState({ loading: false, error: "Admin access required", count: 0 }),
      }),
    );
    expect(failed).toContain("Admin access required");
  });

  it("keeps a loaded list in the ready state when a later request fails", () => {
    const state = usersListState({ loading: false, error: "Unable to load users", count: 2 });
    expect(state.kind).toBe("ready");
    expect(state.message).toBe("Unable to load users");
  });
});

describe("admin user search filters and pagination", () => {
  it("describes the visible page window", () => {
    expect(pageWindow(2, 20, 45)).toEqual({ from: 21, to: 40, hasPrevious: true, hasNext: true });
    expect(pageWindow(1, 20, 0)).toEqual({ from: 0, to: 0, hasPrevious: false, hasNext: false });
  });

  it("labels blocked and deleted accounts", () => {
    expect(statusLabel("blocked")).toBe("Blocked");
    expect(statusLabel("deleted")).toBe("Deleted");
  });
});

describe("admin user edit and confirmation", () => {
  it("validates name and email before saving", () => {
    expect(validateAdminUserEdit({ name: "A", email: "ada@example.com" })).toMatch(/Name/);
    expect(validateAdminUserEdit({ name: "Ada", email: "not-an-email" })).toMatch(/email/i);
    expect(validateAdminUserEdit({ name: " Ada ", email: "Ada@Example.com" })).toBeNull();
  });

  it("explains block and unblock consequences", () => {
    const block = blockConfirmation({ email: "ada@example.com" });
    expect(block.title).toContain("ada@example.com");
    expect(block.body).toMatch(/sign/i);
    expect(block.body).toMatch(/credits/i);
    const unblock = unblockConfirmation({ email: "ada@example.com" });
    expect(unblock.body).toMatch(/password/i);
    expect(unblock.body).toMatch(/revoked/i);
  });

  it("requires the email to be typed before delete is confirmed", () => {
    const copy = deleteConfirmation({ email: "ada@example.com" });
    expect(copy.body).toMatch(/Type the email/);
    expect(copy.body).toMatch(/payment history/i);
    expect(deleteConfirmationMatches("Ada@Example.com", "ada@example.com")).toBe(true);
    expect(deleteConfirmationMatches("ada@example.com", "ada")).toBe(false);
  });

  it("hides destructive actions against the signed-in administrator and deleted accounts", () => {
    const self = userActionState(sample({ id: "admin-1", role: "admin" }), "admin-1");
    expect(self.blockDisabled).toBe(true);
    expect(self.deleteDisabled).toBe(true);
    const other = userActionState(sample({ status: "blocked", is_active: false }), "admin-1");
    expect(other.canUnblock).toBe(true);
    expect(other.canBlock).toBe(false);
    const deleted = userActionState(sample({ status: "deleted", is_active: false }), "admin-1");
    expect(deleted.canEdit).toBe(false);
    expect(deleted.canDelete).toBe(false);
    expect(deleted.canBlock).toBe(false);
    expect(deleted.canUnblock).toBe(false);
  });
});
