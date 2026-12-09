"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  type AdminUser,
  type AdminUserStatus,
  adminUserCells,
  blockConfirmation,
  deleteConfirmation,
  deleteConfirmationMatches,
  pageWindow,
  statusLabel,
  unblockConfirmation,
  userActionState,
  usersListState,
  validateAdminUserEdit,
} from "@/lib/admin-users";
import { Admin, Auth, type AdminPlan } from "@/lib/api";

const PAGE_SIZE = 20;

const STATUS_LABELS: Record<StatusFilter, string> = {
  all: "All statuses",
  active: "Active",
  blocked: "Blocked",
  deleted: "Deleted",
};

type StatusFilter = "all" | AdminUserStatus;
type PendingAction = { kind: "block" | "unblock" | "delete"; user: AdminUser };

export function UserManagement() {
  const [searchInput, setSearchInput] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<StatusFilter>("all");
  const [plan, setPlan] = useState("all");
  const [plans, setPlans] = useState<AdminPlan[]>([]);
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [items, setItems] = useState<AdminUser[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actorId, setActorId] = useState<string | null>(null);
  const [view, setView] = useState<AdminUser | null>(null);
  const [edit, setEdit] = useState<AdminUser | null>(null);
  const [editName, setEditName] = useState("");
  const [editEmail, setEditEmail] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [confirmEmail, setConfirmEmail] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      const next = searchInput.trim();
      if (next === search) return;
      setSearch(next);
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [search, searchInput]);

  useEffect(() => {
    Auth.me()
      .then((user) => setActorId(user.id))
      .catch(() => setActorId(null));
    Admin.plans()
      .then((rows) => setPlans(rows))
      .catch(() => setPlans([]));
  }, []);

  useEffect(() => {
    let active = true;
    Admin.users({
      q: search,
      status: status === "all" ? undefined : status,
      plan: plan === "all" ? undefined : plan,
      page,
      pageSize: PAGE_SIZE,
    })
      .then((result) => {
        if (!active) return;
        setItems(result.items);
        setTotal(result.total);
        setError(null);
        setLoading(false);
      })
      .catch((err: unknown) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Unable to load users");
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [search, status, plan, page, refresh]);

  const listState = usersListState({ loading, error, count: items.length });
  const range = pageWindow(page, PAGE_SIZE, total);

  function reload() {
    setRefresh((value) => value + 1);
  }

  function openEdit(user: AdminUser) {
    setEdit(user);
    setEditName(user.name);
    setEditEmail(user.email);
    setFormError(null);
  }

  async function openView(user: AdminUser) {
    setView(user);
    try {
      setView(await Admin.user(user.id));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Unable to load this user");
    }
  }

  async function saveEdit() {
    if (!edit) return;
    const message = validateAdminUserEdit({ name: editName, email: editEmail });
    if (message) {
      setFormError(message);
      return;
    }
    setBusy(true);
    setFormError(null);
    try {
      await Admin.updateUser(edit.id, { name: editName.trim(), email: editEmail.trim().toLowerCase() });
      toast.success("User updated");
      setEdit(null);
      reload();
    } catch (err) {
      const text = err instanceof Error ? err.message : "Unable to update user";
      setFormError(text);
      toast.error(text);
    } finally {
      setBusy(false);
    }
  }

  async function runPending() {
    if (!pending) return;
    if (pending.kind === "delete" && !deleteConfirmationMatches(pending.user.email, confirmEmail)) {
      toast.error("Type the user's email to confirm deletion");
      return;
    }
    setBusy(true);
    try {
      if (pending.kind === "block") await Admin.blockUser(pending.user.id);
      else if (pending.kind === "unblock") await Admin.unblockUser(pending.user.id);
      else await Admin.deleteUser(pending.user.id);
      toast.success(
        pending.kind === "block" ? "User blocked" : pending.kind === "unblock" ? "User unblocked" : "User deleted",
      );
      setPending(null);
      setConfirmEmail("");
      reload();
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Unable to update this user");
    } finally {
      setBusy(false);
    }
  }

  function openPending(kind: PendingAction["kind"], user: AdminUser) {
    setConfirmEmail("");
    setPending({ kind, user });
  }

  const pendingCopy =
    pending?.kind === "block"
      ? blockConfirmation(pending.user)
      : pending?.kind === "unblock"
        ? unblockConfirmation(pending.user)
        : pending
          ? deleteConfirmation(pending.user)
          : null;
  const deleteReady = pending?.kind !== "delete" || deleteConfirmationMatches(pending.user.email, confirmEmail);

  return (
    <section className="mt-10" aria-busy={loading}>
      <div>
        <h2 className="font-heading text-xl">User management</h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Search accounts, update name and email, and block, unblock, or delete access. Blocking signs the person out.
          Deleting keeps billing history and follows the existing file retention workflow.
        </p>
      </div>

      <form
        className="mt-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,0.8fr)_minmax(0,0.8fr)]"
        onSubmit={(event) => {
          event.preventDefault();
          setSearch(searchInput.trim());
          setPage(1);
        }}
      >
        <div className="space-y-1.5 sm:col-span-2 lg:col-span-1">
          <Label htmlFor="user-search">Search by name or email</Label>
          <Input
            id="user-search"
            value={searchInput}
            placeholder="ada@example.com"
            onChange={(event) => setSearchInput(event.target.value)}
          />
        </div>
        <div className="space-y-1.5">
          <Label id="user-status-label">Status</Label>
          <Select
            value={status}
            onValueChange={(value) => {
              if (value === "all" || value === "active" || value === "blocked" || value === "deleted") {
                setStatus(value);
                setPage(1);
              }
            }}
          >
            <SelectTrigger className="w-full" aria-labelledby="user-status-label">
              <SelectValue placeholder="All statuses">
                {(value) => STATUS_LABELS[(value as StatusFilter | null) ?? "all"]}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              <SelectItem value="active">Active</SelectItem>
              <SelectItem value="blocked">Blocked</SelectItem>
              <SelectItem value="deleted">Deleted</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1.5">
          <Label id="user-plan-label">Plan</Label>
          <Select
            value={plan}
            onValueChange={(value) => {
              if (!value) return;
              setPlan(value);
              setPage(1);
            }}
          >
            <SelectTrigger className="w-full" aria-labelledby="user-plan-label">
              <SelectValue placeholder="All plans">
                {(value) => {
                  if (!value || value === "all") return "All plans";
                  return plans.find((item) => item.slug === value)?.name ?? String(value);
                }}
              </SelectValue>
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All plans</SelectItem>
              {plans.map((item) => (
                <SelectItem key={item.slug} value={item.slug}>
                  {item.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </form>

      {error && listState.kind === "ready" && <p className="mt-4 text-sm text-destructive">{error}</p>}

      {listState.kind === "loading" && <Skeleton className="mt-4 h-40 w-full rounded-3xl" />}
      {listState.kind === "error" && (
        <div className="mt-4 rounded-3xl bg-card p-6 ring-1 ring-foreground/10">
          <p className="text-sm text-destructive">{listState.message}</p>
          <Button type="button" className="mt-3" variant="outline" onClick={reload}>
            Try again
          </Button>
        </div>
      )}
      {listState.kind === "empty" && (
        <p className="mt-4 rounded-3xl bg-card px-4 py-8 text-sm text-muted-foreground ring-1 ring-foreground/10">
          {listState.message}
        </p>
      )}

      {listState.kind === "ready" && (
        <>
          <ul className="mt-4 space-y-3 md:hidden">
            {items.map((user) => (
              <li key={user.id} className="space-y-3 rounded-3xl bg-card p-4 ring-1 ring-foreground/10">
                {adminUserCells(user).map((cell) => (
                  <p key={cell.key} className="text-sm break-all">
                    <span className="text-muted-foreground">{cell.label}. </span>
                    {cell.key === "status" ? <StatusBadge status={user.status} /> : cell.value}
                  </p>
                ))}
                <UserActions
                  user={user}
                  actorId={actorId}
                  onView={openView}
                  onEdit={openEdit}
                  onPending={openPending}
                />
              </li>
            ))}
          </ul>
          <div className="mt-4 hidden overflow-x-auto rounded-3xl bg-card ring-1 ring-foreground/10 md:block">
            <table className="w-full min-w-[68rem] text-sm">
              <thead>
                <tr className="text-left text-muted-foreground">
                  {adminUserCells(items[0] ?? emptyUser).map((cell) => (
                    <th key={cell.key} className="px-3 py-3 font-medium">
                      {cell.label}
                    </th>
                  ))}
                  <th className="px-3 py-3 font-medium">Actions</th>
                </tr>
              </thead>
              <tbody>
                {items.map((user) => (
                  <tr key={user.id} className="border-t border-foreground/10 align-top">
                    {adminUserCells(user).map((cell) => (
                      <td key={cell.key} className="px-3 py-3 break-all">
                        {cell.key === "status" ? <StatusBadge status={user.status} /> : cell.value}
                      </td>
                    ))}
                    <td className="px-3 py-3">
                      <UserActions
                        user={user}
                        actorId={actorId}
                        onView={openView}
                        onEdit={openEdit}
                        onPending={openPending}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              Showing {range.from}–{range.to} of {total}
            </p>
            <div className="flex gap-2">
              <Button type="button" variant="outline" size="sm" disabled={!range.hasPrevious} onClick={() => setPage((value) => value - 1)}>
                Previous
              </Button>
              <Button type="button" variant="outline" size="sm" disabled={!range.hasNext} onClick={() => setPage((value) => value + 1)}>
                Next
              </Button>
            </div>
          </div>
        </>
      )}

      <Dialog open={view !== null} onOpenChange={(open) => !open && setView(null)}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>User details</DialogTitle>
            <DialogDescription>Account profile and current status. Secrets are not shown.</DialogDescription>
          </DialogHeader>
          {view && (
            <dl className="grid gap-2 text-sm">
              {adminUserCells(view).map((cell) => (
                <div key={cell.key} className="grid gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
                  <dt className="text-muted-foreground">{cell.label}</dt>
                  <dd className="break-all">{cell.value}</dd>
                </div>
              ))}
              <div className="grid gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
                <dt className="text-muted-foreground">Email verified</dt>
                <dd>{view.email_verified ? "Yes" : "No"}</dd>
              </div>
              <div className="grid gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
                <dt className="text-muted-foreground">Reserved credits</dt>
                <dd>{view.credits_reserved ?? "—"}</dd>
              </div>
              <div className="grid gap-1 sm:grid-cols-[8rem_minmax(0,1fr)]">
                <dt className="text-muted-foreground">Available credits</dt>
                <dd>{view.credits_available ?? "—"}</dd>
              </div>
            </dl>
          )}
        </DialogContent>
      </Dialog>

      <Dialog open={edit !== null} onOpenChange={(open) => !open && setEdit(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Edit user</DialogTitle>
            <DialogDescription>
              Name and email can be changed. A new email must be unique and is marked unverified until the person confirms
              it. Role, plan, and credits stay unchanged.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3">
            <div className="space-y-1.5">
              <Label htmlFor="edit-user-name">Name</Label>
              <Input id="edit-user-name" value={editName} onChange={(event) => setEditName(event.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="edit-user-email">Email</Label>
              <Input
                id="edit-user-email"
                type="email"
                value={editEmail}
                onChange={(event) => setEditEmail(event.target.value)}
              />
            </div>
            {formError && <p className="text-sm text-destructive">{formError}</p>}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => setEdit(null)} disabled={busy}>
              Cancel
            </Button>
            <Button type="button" onClick={saveEdit} disabled={busy}>
              {busy ? "Saving…" : "Save changes"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={pending !== null}
        onOpenChange={(open) => {
          if (!open) {
            setPending(null);
            setConfirmEmail("");
          }
        }}
      >
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>{pendingCopy?.title}</DialogTitle>
            <DialogDescription>{pendingCopy?.body}</DialogDescription>
          </DialogHeader>
          {pending?.kind === "delete" && (
            <div className="space-y-1.5">
              <Label htmlFor="confirm-delete-email">Email confirmation</Label>
              <Input
                id="confirm-delete-email"
                value={confirmEmail}
                autoComplete="off"
                placeholder={pending.user.email}
                onChange={(event) => setConfirmEmail(event.target.value)}
              />
            </div>
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                setPending(null);
                setConfirmEmail("");
              }}
              disabled={busy}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant={pending?.kind === "delete" ? "destructive" : "default"}
              onClick={runPending}
              disabled={busy || !deleteReady}
            >
              {busy ? "Working…" : pendingCopy?.confirm}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}

const emptyUser: AdminUser = {
  id: "",
  email: "",
  name: "",
  role: "",
  plan_slug: "",
  is_active: true,
  status: "active",
  email_verified: false,
  created_at: null,
  deleted_at: null,
  credits_balance: null,
  credits_reserved: null,
  credits_available: null,
};

function StatusBadge({ status }: { status: AdminUserStatus }) {
  const variant = status === "blocked" ? "destructive" : status === "deleted" ? "secondary" : "default";
  return <Badge variant={variant}>{statusLabel(status)}</Badge>;
}

function UserActions({
  user,
  actorId,
  onView,
  onEdit,
  onPending,
}: {
  user: AdminUser;
  actorId: string | null;
  onView: (user: AdminUser) => void;
  onEdit: (user: AdminUser) => void;
  onPending: (kind: PendingAction["kind"], user: AdminUser) => void;
}) {
  const actions = userActionState(user, actorId);
  return (
    <div className="flex flex-wrap gap-1.5">
      <Button type="button" size="sm" variant="outline" onClick={() => onView(user)}>
        View
      </Button>
      <Button type="button" size="sm" variant="outline" disabled={!actions.canEdit} onClick={() => onEdit(user)}>
        Edit
      </Button>
      {actions.canBlock && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={actions.blockDisabled}
          title={actions.blockDisabled ? "You cannot block your own account" : undefined}
          onClick={() => onPending("block", user)}
        >
          Block
        </Button>
      )}
      {actions.canUnblock && (
        <Button type="button" size="sm" variant="outline" onClick={() => onPending("unblock", user)}>
          Unblock
        </Button>
      )}
      <Button
        type="button"
        size="sm"
        variant="destructive"
        disabled={!actions.canDelete || actions.deleteDisabled}
        title={actions.deleteDisabled ? "You cannot delete your own account" : undefined}
        onClick={() => onPending("delete", user)}
      >
        Delete
      </Button>
    </div>
  );
}
