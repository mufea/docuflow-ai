export type AdminUserStatus = "active" | "blocked" | "deleted";

export type AdminUser = {
  id: string;
  email: string;
  name: string;
  role: string;
  plan_slug: string;
  is_active: boolean;
  status: AdminUserStatus;
  email_verified: boolean;
  created_at: string | null;
  deleted_at: string | null;
  credits_balance: number | null;
  credits_reserved: number | null;
  credits_available: number | null;
};

export type AdminUsersPage = {
  items: AdminUser[];
  total: number;
  page: number;
  page_size: number;
};

export type AdminUserQuery = {
  q?: string;
  status?: AdminUserStatus | "";
  plan?: string;
  page?: number;
  pageSize?: number;
};

export type UsersListState = {
  kind: "loading" | "error" | "empty" | "ready";
  message: string | null;
};

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function buildAdminUsersQuery(query: AdminUserQuery): string {
  const params = new URLSearchParams();
  const q = query.q?.trim();
  if (q) params.set("q", q);
  if (query.status) params.set("status", query.status);
  const plan = query.plan?.trim();
  if (plan) params.set("plan", plan);
  const page = query.page && query.page > 0 ? query.page : 1;
  const pageSize = query.pageSize && query.pageSize > 0 ? query.pageSize : 20;
  params.set("page", String(page));
  params.set("page_size", String(pageSize));
  return `/v1/admin/users?${params.toString()}`;
}

export function validateAdminUserEdit(input: { name: string; email: string }): string | null {
  const name = input.name.trim();
  const email = input.email.trim().toLowerCase();
  if (name.length < 2 || name.length > 120) return "Name must be between 2 and 120 characters.";
  if (email.length > 320 || !EMAIL_RE.test(email)) return "Enter a valid email address.";
  return null;
}

export function statusLabel(status: AdminUserStatus): string {
  if (status === "blocked") return "Blocked";
  if (status === "deleted") return "Deleted";
  return "Active";
}

export function formatCredits(value: number | null): string {
  if (value === null || Number.isNaN(value)) return "—";
  return String(value);
}

export function formatRegistrationDate(iso: string | null): string {
  if (!iso) return "Unknown";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Unknown";
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeZone: "UTC" }).format(date);
}

export function adminUserCells(user: AdminUser): Array<{ key: string; label: string; value: string }> {
  return [
    { key: "id", label: "User ID", value: user.id },
    { key: "name", label: "Name", value: user.name },
    { key: "email", label: "Email", value: user.email },
    { key: "registered", label: "Registered", value: formatRegistrationDate(user.created_at) },
    { key: "role", label: "Role", value: user.role },
    { key: "plan", label: "Plan", value: user.plan_slug },
    { key: "credits", label: "Credits", value: formatCredits(user.credits_balance) },
    { key: "status", label: "Status", value: statusLabel(user.status) },
  ];
}

export function usersListState(input: {
  loading: boolean;
  error: string | null;
  count: number;
}): UsersListState {
  if (input.loading && input.count === 0 && !input.error) {
    return { kind: "loading", message: "Loading users…" };
  }
  if (input.error && input.count === 0) {
    return { kind: "error", message: input.error };
  }
  if (!input.loading && input.count === 0 && !input.error) {
    return { kind: "empty", message: "No users match these filters." };
  }
  return { kind: "ready", message: input.error };
}

export function pageWindow(page: number, pageSize: number, total: number) {
  if (total <= 0) return { from: 0, to: 0, hasPrevious: false, hasNext: false };
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return {
    from,
    to,
    hasPrevious: page > 1,
    hasNext: page * pageSize < total,
  };
}

export function blockConfirmation(user: { email: string }) {
  return {
    title: `Block ${user.email}?`,
    body: "Blocking signs this person out on every device and stops them from signing in. Their documents, credits, and payment history stay on the account.",
    confirm: "Block user",
  };
}

export function unblockConfirmation(user: { email: string }) {
  return {
    title: `Unblock ${user.email}?`,
    body: "Unblocking lets this person sign in again. Previous sessions stay revoked, so they must enter their password.",
    confirm: "Unblock user",
  };
}

export function deleteConfirmation(user: { email: string }) {
  return {
    title: `Delete ${user.email}?`,
    body: "Deleting disables the account and signs them out. Stored files follow the existing retention workflow. Credit and payment history stay. This cannot be undone from the dashboard. Type the email address to confirm.",
    confirm: "Delete user",
  };
}

export function deleteConfirmationMatches(email: string, typed: string): boolean {
  return typed.trim().toLowerCase() === email.trim().toLowerCase();
}

export function userActionState(user: AdminUser, actorId: string | null) {
  const self = actorId !== null && actorId === user.id;
  const deleted = user.status === "deleted";
  return {
    self,
    canView: true,
    canEdit: !deleted,
    canBlock: !deleted && user.status === "active",
    blockDisabled: self,
    canUnblock: !deleted && user.status === "blocked",
    canDelete: !deleted,
    deleteDisabled: self,
  };
}
