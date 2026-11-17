"use client";

import { useEffect, useState } from "react";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";
import { Admin } from "@/lib/api";

export default function AdminPage() {
  const [overview, setOverview] = useState<Record<string, unknown> | null>(null);
  const [users, setUsers] = useState<Array<Record<string, unknown>>>([]);
  const [jobs, setJobs] = useState<Array<Record<string, unknown>>>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([Admin.overview(), Admin.users(), Admin.jobs()])
      .then(([o, u, j]) => {
        setOverview(o);
        setUsers(u);
        setJobs(j);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Admin access required"));
  }, []);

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
          <ul className="mt-2 divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
            {jobs.map((job) => (
              <li key={String(job.id)} className="px-4 py-3 text-sm">
                {String(job.operation)} · {String(job.status)} · {String(job.error_code || "ok")}
              </li>
            ))}
          </ul>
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
