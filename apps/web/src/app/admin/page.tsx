"use client";

import { useEffect, useState } from "react";
import { toast } from "sonner";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Admin, type AdminJob, type CreditPackage, type CreditTopup, type PaymentSettings } from "@/lib/api";
import { formatAdminJobStamp } from "@/lib/job-summary";
import { formatTopupAmount } from "@/lib/money";

const JOBS_PAGE_SIZE = 20;

const emptySettings: PaymentSettings = {
  bank_name: "",
  account_name: "",
  account_number: "",
  branch: "",
  instructions: "",
  paypal_email: "",
  paypal_me_link: "",
  packages: [],
  paypal_api_configured: false,
};

export default function AdminPage() {
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [users, setUsers] = useState<Array<Record<string, unknown>>>([]);
  const [jobs, setJobs] = useState<AdminJob[]>([]);
  const [jobsPage, setJobsPage] = useState(1);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [topups, setTopups] = useState<CreditTopup[]>([]);
  const [settings, setSettings] = useState<PaymentSettings>(emptySettings);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [reviewBusy, setReviewBusy] = useState<string | null>(null);

  function applyJobsPage(result: { items: AdminJob[]; total: number; page: number }) {
    setJobs(result.items);
    setJobsTotal(result.total);
    setJobsPage(result.page);
  }

  function load() {
    return Promise.all([
      Admin.overview(),
      Admin.users(),
      Admin.jobs(jobsPage, JOBS_PAGE_SIZE),
      Admin.paymentSettings(),
      Admin.topups(),
    ]).then(([o, u, j, s, t]) => {
      setOverview(o);
      setUsers(u);
      applyJobsPage(j);
      setSettings(s);
      setTopups(Array.isArray(t) ? t : []);
    });
  }

  useEffect(() => {
    Promise.all([Admin.overview(), Admin.users(), Admin.paymentSettings(), Admin.topups()])
      .then(([o, u, s, t]) => {
        setOverview(o);
        setUsers(u);
        setSettings(s);
        setTopups(Array.isArray(t) ? t : []);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Admin access required"));
  }, []);

  useEffect(() => {
    Admin.jobs(jobsPage, JOBS_PAGE_SIZE)
      .then(applyJobsPage)
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load jobs"));
  }, [jobsPage]);

  async function saveSettings() {
    setSaving(true);
    setError(null);
    try {
      const saved = await Admin.savePaymentSettings({
        bank_name: settings.bank_name,
        account_name: settings.account_name,
        account_number: settings.account_number,
        branch: settings.branch,
        instructions: settings.instructions,
        paypal_email: settings.paypal_email,
        paypal_me_link: settings.paypal_me_link,
        packages: settings.packages,
      });
      setSettings(saved);
      toast.success("Payment settings saved");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to save payment settings");
    } finally {
      setSaving(false);
    }
  }

  async function review(id: string, action: "confirm" | "reject") {
    setReviewBusy(`${action}:${id}`);
    try {
      if (action === "confirm") await Admin.confirmTopup(id, "admin confirm");
      else await Admin.rejectTopup(id, "admin reject");
      await load();
      toast.success(action === "confirm" ? "Credits granted" : "Top-up rejected");
    } catch (err) {
      toast.error(err instanceof Error ? err.message : "Unable to review top-up");
    } finally {
      setReviewBusy(null);
    }
  }

  function updateSetting<K extends keyof PaymentSettings>(key: K, value: PaymentSettings[K]) {
    setSettings((current) => ({ ...current, [key]: value }));
  }

  function updatePackage(index: number, patch: Partial<CreditPackage>) {
    setSettings((current) => ({
      ...current,
      packages: current.packages.map((pkg, i) => (i === index ? { ...pkg, ...patch } : pkg)),
    }));
  }

  function addPackage() {
    setSettings((current) => ({
      ...current,
      packages: [
        ...current.packages,
        {
          id: `pack-${current.packages.length + 1}`,
          name: "New pack",
          credits: 100,
          usd_cents: 999,
          idr: 159000,
        },
      ],
    }));
  }

  function removePackage(index: number) {
    setSettings((current) => ({
      ...current,
      packages: current.packages.filter((_, i) => i !== index),
    }));
  }

  const openTopups = topups.filter((row) => row.status === "pending" || row.status === "submitted");

  return (
    <>
      <SiteHeader />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-10">
        <h1 className="font-heading text-3xl tracking-tight">Admin</h1>
        {error && <p className="mt-4 text-destructive">{error}</p>}
        {overview && (
          <div className="mt-6 grid gap-3 sm:grid-cols-3">
            <Stat label="Users" value={String(overview.users)} />
            <Stat label="Jobs" value={String(overview.jobs)} />
            <Stat label="Failed" value={String(overview.failed_jobs)} />
          </div>
        )}

        <section className="mt-10 space-y-4">
          <div>
            <h2 className="font-heading text-xl">Payment settings</h2>
            <p className="text-sm text-muted-foreground">
              Bank details are shown to signed-in users as IDR transfer instructions. Credit pack USD prices are charged
              through PayPal checkout from server keys.
            </p>
          </div>
          <div className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
            <fieldset className="grid max-w-xl gap-3">
              <legend className="font-medium">Bank transfer (IDR)</legend>
              <Field label="Bank name" value={settings.bank_name} onChange={(value) => updateSetting("bank_name", value)} />
              <Field
                label="Account name"
                value={settings.account_name}
                onChange={(value) => updateSetting("account_name", value)}
              />
              <Field
                label="Account number"
                value={settings.account_number}
                onChange={(value) => updateSetting("account_number", value)}
              />
              <Field label="Branch" value={settings.branch} onChange={(value) => updateSetting("branch", value)} />
              <div className="space-y-1.5">
                <Label htmlFor="bank-instructions">Transfer instructions</Label>
                <Textarea
                  id="bank-instructions"
                  value={settings.instructions}
                  onChange={(event) => updateSetting("instructions", event.target.value)}
                  placeholder="Transfer the exact IDR amount and put the DF reference in the news field."
                />
              </div>
            </fieldset>
          </div>

          <div className="space-y-3 rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
            <div className="flex items-center justify-between gap-3">
              <h3 className="font-heading text-lg">Credit packages</h3>
              <Button type="button" variant="outline" size="sm" onClick={addPackage}>
                Add package
              </Button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[40rem] text-sm">
                <thead>
                  <tr className="text-left text-muted-foreground">
                    <th className="pb-2">Id</th>
                    <th>Name</th>
                    <th>Credits</th>
                    <th>USD cents</th>
                    <th>IDR</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {settings.packages.map((pkg, index) => (
                    <tr key={`${pkg.id}-${index}`}>
                      <td className="pr-2 py-1">
                        <Input value={pkg.id} onChange={(event) => updatePackage(index, { id: event.target.value })} />
                      </td>
                      <td className="pr-2">
                        <Input value={pkg.name} onChange={(event) => updatePackage(index, { name: event.target.value })} />
                      </td>
                      <td className="pr-2">
                        <Input
                          type="number"
                          value={pkg.credits}
                          onChange={(event) => updatePackage(index, { credits: Number(event.target.value) })}
                        />
                      </td>
                      <td className="pr-2">
                        <Input
                          type="number"
                          value={pkg.usd_cents}
                          onChange={(event) => updatePackage(index, { usd_cents: Number(event.target.value) })}
                        />
                      </td>
                      <td className="pr-2">
                        <Input
                          type="number"
                          value={pkg.idr}
                          onChange={(event) => updatePackage(index, { idr: Number(event.target.value) })}
                        />
                      </td>
                      <td>
                        <Button type="button" variant="ghost" size="sm" onClick={() => removePackage(index)}>
                          Remove
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Button disabled={saving} onClick={saveSettings}>
              {saving ? "Saving…" : "Save payment settings"}
            </Button>
          </div>
        </section>

        <section className="mt-10">
          <h2 className="font-heading text-xl">Credit top-ups</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Confirm a bank transfer to grant credits. PayPal checkout captures grant themselves.
          </p>
          <ul className="mt-3 divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
            {topups.map((row) => {
              const open = row.status === "pending" || row.status === "submitted";
              return (
                <li key={row.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
                  <div>
                    <p className="font-medium">
                      {row.user_email} · {row.package_name} · {row.credits} credits
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {row.method === "paypal" ? "PayPal USD" : "Bank IDR"} · {formatTopupAmount(row.currency, row.amount_minor)} ·{" "}
                      {row.reference}
                      {row.payer_note ? ` · ${row.payer_note}` : ""}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge variant={open ? "secondary" : row.status === "paid" ? "default" : "destructive"}>{row.status}</Badge>
                    {open && (
                      <>
                        <Button
                          size="sm"
                          disabled={reviewBusy !== null}
                          onClick={() => review(row.id, "confirm")}
                        >
                          Confirm
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={reviewBusy !== null}
                          onClick={() => review(row.id, "reject")}
                        >
                          Reject
                        </Button>
                      </>
                    )}
                  </div>
                </li>
              );
            })}
            {topups.length === 0 && <li className="px-4 py-8 text-sm text-muted-foreground">No top-up orders yet.</li>}
          </ul>
          {openTopups.length > 0 && (
            <p className="mt-2 text-sm text-muted-foreground">{openTopups.length} waiting for review.</p>
          )}
        </section>

        <section className="mt-8">
          <h2 className="font-heading text-xl">Users</h2>
          <ul className="mt-2 divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
            {users.map((user) => (
              <li key={String(user.id)} className="px-4 py-3 text-sm">
                {String(user.email)} · {String(user.plan_slug)} · {String(user.role)}
              </li>
            ))}
          </ul>
        </section>
        <section className="mt-8">
          <h2 className="font-heading text-xl">Jobs</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Recent conversion jobs from every account. Use this list to see who ran each operation, when it ran, and
            whether it failed. This is an operations log, not your personal job history.
          </p>
          <ul className="mt-3 divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
            {jobs.map((job) => {
              const stamp = formatAdminJobStamp(job.created_at);
              return (
                <li key={job.id} className="px-4 py-3 text-sm">
                  <p className="font-medium">
                    {job.operation} · {job.status} · {job.error_code || "ok"}
                  </p>
                  <p className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    <span>User {job.user_email || "Unknown user"}</span>
                    <span>Date {stamp.date}</span>
                    <span>Time {stamp.time}</span>
                  </p>
                </li>
              );
            })}
            {jobs.length === 0 && <li className="px-4 py-8 text-sm text-muted-foreground">No jobs yet.</li>}
          </ul>
          {jobsTotal > 0 && (
            <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
              <p className="text-sm text-muted-foreground">
                Showing {(jobsPage - 1) * JOBS_PAGE_SIZE + 1}–{Math.min(jobsPage * JOBS_PAGE_SIZE, jobsTotal)} of{" "}
                {jobsTotal}
              </p>
              <div className="flex gap-2">
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={jobsPage <= 1}
                  onClick={() => setJobsPage((page) => Math.max(1, page - 1))}
                >
                  Previous
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  disabled={jobsPage * JOBS_PAGE_SIZE >= jobsTotal}
                  onClick={() => setJobsPage((page) => page + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          )}
        </section>
      </main>
      <SiteFooter />
    </>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
      <p className="text-sm text-muted-foreground">{label}</p>
      <p className="font-heading text-3xl">{value}</p>
    </div>
  );
}

function Field({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  const id = label.toLowerCase().replace(/\s+/g, "-");
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Input id={id} value={value} onChange={(event) => onChange(event.target.value)} />
    </div>
  );
}
