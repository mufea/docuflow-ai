import { buildAdminUsersQuery, type AdminUser, type AdminUserQuery, type AdminUsersPage } from "./admin-users";
import { readApiPayload } from "./api-payload";

export type User = {
  id: string;
  email: string;
  name: string;
  role: string;
  plan_slug: string;
  email_verified: boolean;
  credits_available: number;
  credits_balance: number;
  credits_reserved: number;
};

export type DocumentRecord = {
  id: string;
  original_filename: string;
  content_type: string;
  kind: string;
  byte_size: number;
  page_count: number | null;
  origin: string;
  expires_at: string;
  created_at: string | null;
};

export type JobRecord = {
  id: string;
  operation: string;
  status: string;
  progress: number;
  params: Record<string, unknown>;
  input_document_ids: string[];
  result_document_ids: string[];
  result_payload: Record<string, unknown>;
  error_code: string | null;
  error_message: string | null;
  credits_reserved: number;
  created_at: string | null;
  completed_at: string | null;
};

function csrfToken() {
  if (typeof document === "undefined") return "";
  const match = document.cookie.split("; ").find((row) => row.startsWith("df_csrf="));
  return match ? decodeURIComponent(match.split("=")[1] ?? "") : "";
}

async function parse(response: Response) {
  const text = await response.text();
  return readApiPayload(text, response.headers.get("content-type") || "", response.status);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has("Content-Type") && init.body) {
    headers.set("Content-Type", "application/json");
  }
  const csrf = csrfToken();
  if (csrf && !headers.has("X-CSRF-Token")) {
    headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(path, { ...init, headers, credentials: "include" });
  return parse(response) as Promise<T>;
}

export const Auth = {
  me: () => api<User>("/v1/auth/me"),
  register: (body: {
    email: string;
    password: string;
    name: string;
    "cf-turnstile-response"?: string;
  }) => api<User>("/v1/auth/register", { method: "POST", body: JSON.stringify(body) }),
  login: (body: { email: string; password: string; "cf-turnstile-response"?: string }) =>
    api<User>("/v1/auth/login", { method: "POST", body: JSON.stringify(body) }),
  logout: () => api<{ ok: boolean }>("/v1/auth/logout", { method: "POST" }),
  forgot: (email: string) =>
    api<{ ok: boolean }>("/v1/auth/forgot-password", { method: "POST", body: JSON.stringify({ email }) }),
  reset: (token: string, password: string) =>
    api<{ ok: boolean }>("/v1/auth/reset-password", { method: "POST", body: JSON.stringify({ token, password }) }),
  verify: (token: string) =>
    api<{ ok: boolean }>("/v1/auth/verify-email", { method: "POST", body: JSON.stringify({ token }) }),
  updateName: (name: string) =>
    api<User>("/v1/auth/me", { method: "PATCH", body: JSON.stringify({ name }) }),
  deleteAccount: () => api<{ ok: boolean }>("/v1/auth/me", { method: "DELETE" }),
};

export const Docs = {
  list: () => api<DocumentRecord[]>("/v1/documents"),
  get: (id: string) => api<DocumentRecord>(`/v1/documents/${id}`),
  upload: async (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return api<DocumentRecord>("/v1/documents", { method: "POST", body });
  },
  remove: (id: string) => api<{ ok: boolean }>(`/v1/documents/${id}`, { method: "DELETE" }),
  downloadUrl: (id: string, proxy = false) => `/v1/documents/${id}/download${proxy ? "?proxy=true" : ""}`,
};

export type JobsPage = {
  items: JobRecord[];
  total: number;
  page: number;
  page_size: number;
};

export const Jobs = {
  list: (page = 1, pageSize = 20) =>
    api<JobsPage>(`/v1/jobs?page=${page}&page_size=${pageSize}`),
  get: (id: string) => api<JobRecord>(`/v1/jobs/${id}`),
  create: (body: {
    operation: string;
    document_ids: string[];
    params?: Record<string, unknown>;
    idempotency_key?: string;
  }) => api<JobRecord>("/v1/jobs", { method: "POST", body: JSON.stringify(body) }),
  cancel: (id: string) => api<JobRecord>(`/v1/jobs/${id}/cancel`, { method: "POST" }),
  remove: (id: string) => api<{ ok: boolean }>(`/v1/jobs/${id}`, { method: "DELETE" }),
};

export type CreditPackage = {
  id: string;
  name: string;
  credits: number;
  usd_cents: number;
  idr: number;
};

export type TopupCatalog = {
  packages: CreditPackage[];
  paypal: {
    available: boolean;
    currency: string;
    mode: "checkout" | "manual" | "unavailable";
    email: string;
    me_link: string;
  };
  bank_transfer: {
    available: boolean;
    currency: string;
    bank_name: string;
    account_name: string;
    account_number: string;
    branch: string;
    instructions: string;
  };
};

export type CreditTopup = {
  id: string;
  package_id: string;
  package_name: string;
  credits: number;
  method: string;
  currency: string;
  amount_minor: number;
  reference: string;
  status: string;
  payer_note: string | null;
  paypal_order_id: string | null;
  payment: Record<string, unknown>;
  review_note: string | null;
  created_at: string | null;
  paid_at: string | null;
  user_id?: string;
  user_email?: string;
  user_name?: string;
};

export type PaymentSettings = {
  bank_name: string;
  account_name: string;
  account_number: string;
  branch: string;
  instructions: string;
  paypal_email: string;
  paypal_me_link: string;
  packages: CreditPackage[];
  paypal_api_configured: boolean;
};

export type LedgerEntry = {
  id: string;
  amount: number;
  entry_type: string;
  description: string;
  job_id: string | null;
  created_at: string | null;
};

export type LedgerPage = {
  items: LedgerEntry[];
  total: number;
  page: number;
  page_size: number;
};

export const Billing = {
  plans: () => api<Array<Record<string, unknown>>>("/v1/billing/plans"),
  usage: () => api<Record<string, unknown>>("/v1/billing/usage"),
  ledger: (page = 1, pageSize = 20) =>
    api<LedgerPage>(`/v1/billing/ledger?page=${page}&page_size=${pageSize}`),
  catalog: () => api<TopupCatalog>("/v1/billing/topups/catalog"),
  topups: () => api<CreditTopup[]>("/v1/billing/topups"),
  createTopup: (body: { package_id: string; method: "paypal" | "bank_transfer" }) =>
    api<CreditTopup>("/v1/billing/topups", { method: "POST", body: JSON.stringify(body) }),
  submitTopup: (id: string, payer_note: string) =>
    api<CreditTopup>(`/v1/billing/topups/${id}/submit`, {
      method: "POST",
      body: JSON.stringify({ payer_note }),
    }),
  captureTopup: (id: string, paypal_order_id?: string | null) =>
    api<CreditTopup>(`/v1/billing/topups/${id}/capture`, {
      method: "POST",
      body: JSON.stringify({ paypal_order_id: paypal_order_id || null }),
    }),
  cancelTopup: (id: string) => api<CreditTopup>(`/v1/billing/topups/${id}/cancel`, { method: "POST" }),
};

export const Meta = {
  tools: () => api<Record<string, unknown>>("/v1/meta/tools"),
};

export type AdminJob = {
  id: string;
  user_id: string;
  user_email: string | null;
  operation: string;
  status: string;
  error_code: string | null;
  created_at: string | null;
};

export type AdminJobsPage = {
  items: AdminJob[];
  total: number;
  page: number;
  page_size: number;
};

export type AdminPlan = {
  slug: string;
  name: string;
  monthly_credits: number;
  max_file_bytes: number;
  max_pages: number;
};

export const Admin = {
  overview: () => api<Record<string, unknown>>("/v1/admin/overview"),
  users: (query: AdminUserQuery = {}) => api<AdminUsersPage>(buildAdminUsersQuery(query)),
  jobs: (page = 1, pageSize = 20) =>
    api<AdminJobsPage>(`/v1/admin/jobs?page=${page}&page_size=${pageSize}`),
  paymentSettings: () => api<PaymentSettings>("/v1/admin/payment-settings"),
  savePaymentSettings: (body: Omit<PaymentSettings, "paypal_api_configured">) =>
    api<PaymentSettings>("/v1/admin/payment-settings", { method: "PATCH", body: JSON.stringify(body) }),
  topups: (status?: string) =>
    api<CreditTopup[]>(status ? `/v1/admin/topups?status=${encodeURIComponent(status)}` : "/v1/admin/topups"),
  confirmTopup: (id: string, note = "") =>
    api<CreditTopup>(`/v1/admin/topups/${id}/confirm`, { method: "POST", body: JSON.stringify({ note }) }),
  rejectTopup: (id: string, note = "") =>
    api<CreditTopup>(`/v1/admin/topups/${id}/reject`, { method: "POST", body: JSON.stringify({ note }) }),
  plans: () => api<AdminPlan[]>("/v1/admin/plans"),
  user: (id: string) => api<AdminUser>(`/v1/admin/users/${encodeURIComponent(id)}`),
  updateUser: (id: string, body: { name?: string; email?: string }) =>
    api<AdminUser>(`/v1/admin/users/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  blockUser: (id: string) => api<AdminUser>(`/v1/admin/users/${encodeURIComponent(id)}/block`, { method: "POST" }),
  unblockUser: (id: string) =>
    api<AdminUser>(`/v1/admin/users/${encodeURIComponent(id)}/unblock`, { method: "POST" }),
  deleteUser: (id: string) => api<AdminUser>(`/v1/admin/users/${encodeURIComponent(id)}`, { method: "DELETE" }),
};
