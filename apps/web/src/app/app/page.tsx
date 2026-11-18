"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, FileStack, FolderOpen, ListTodo, PenLine } from "lucide-react";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { buttonVariants } from "@/components/ui/button";
import { StatusBadge } from "@/components/status-badge";
import { Docs, Jobs, type DocumentRecord, type JobRecord } from "@/lib/api";
import { jobSubtitle } from "@/lib/job-summary";
import { labelForOperation } from "@/lib/tool-visuals";

export default function DashboardPage() {
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([Jobs.list(1, 8), Docs.list()])
      .then(([jobPage, docRows]) => {
        setJobs(jobPage.items);
        setJobsTotal(jobPage.total);
        setDocs(docRows);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load dashboard"));
  }, []);

  if (error) return <p className="text-destructive">{error}</p>;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">Your workshop</h1>
          <p className="text-muted-foreground">Edit a PDF in the browser, or run a workspace job, then download the finished file.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link className={buttonVariants({ size: "lg" })} href="/app/editor">
            Open visual editor
            <PenLine />
          </Link>
          <Link className={buttonVariants({ size: "lg", variant: "secondary" })} href="/app/workspace">
            Open workspace
            <ArrowRight />
          </Link>
        </div>
      </div>
      <div className="grid gap-4 md:grid-cols-3">
        <StatCard icon={ListTodo} value={jobsTotal} label="Jobs in history" href="/app/jobs" />
        <StatCard icon={FileStack} value={docs.length} label="Files still retained" href="/app/workspace" />
        <Card className="bg-primary text-primary-foreground">
          <CardHeader>
            <CardTitle className="text-primary-foreground">Process a document</CardTitle>
            <CardDescription className="text-primary-foreground/75">
              Drop a PDF, image, or Word file and run a real job.
            </CardDescription>
            <Link className="mt-2 inline-flex items-center gap-1 text-sm font-medium" href="/tools">
              Browse tools <ArrowRight className="size-4" />
            </Link>
          </CardHeader>
        </Card>
      </div>
      <section className="rounded-3xl bg-card p-2 ring-1 ring-foreground/10 sm:p-3">
        <div className="flex items-center justify-between px-3 py-2">
          <h2 className="font-heading text-xl">Latest jobs</h2>
          <Link className="text-sm text-primary hover:underline" href="/app/jobs">
            View all
          </Link>
        </div>
        <ul>
          {jobs.map((job) => (
            <li key={job.id} className="flex items-center justify-between gap-3 rounded-2xl px-3 py-3 text-sm hover:bg-muted/60">
              <div className="min-w-0">
                <p className="truncate font-medium">{labelForOperation(job.operation)}</p>
                <p className="truncate text-xs text-muted-foreground">{jobSubtitle(job, docs)}</p>
              </div>
              <div className="flex shrink-0 items-center gap-3">
                <StatusBadge status={job.status} />
                <Link className="text-primary hover:underline" href={`/app/jobs/${job.id}`}>
                  View
                </Link>
              </div>
            </li>
          ))}
          {jobs.length === 0 && (
            <li className="px-4 py-10 text-center">
              <FolderOpen className="mx-auto size-8 text-primary" />
              <p className="mt-3 font-medium">No jobs yet</p>
              <p className="mt-1 text-sm text-muted-foreground">Merge your first PDFs or ask a document a question.</p>
              <Link className={`${buttonVariants({ className: "mt-4" })}`} href="/app/workspace">
                Start a job
              </Link>
            </li>
          )}
        </ul>
      </section>
    </div>
  );
}

function StatCard({
  icon: Icon,
  value,
  label,
  href,
}: {
  icon: typeof ListTodo;
  value: number;
  label: string;
  href: string;
}) {
  return (
    <Link href={href} className="block">
      <Card className="h-full transition hover:-translate-y-0.5 hover:ring-primary/25">
        <CardHeader>
          <span className="flex size-10 items-center justify-center rounded-2xl bg-primary/10 text-primary">
            <Icon className="size-4" />
          </span>
          <CardTitle className="font-heading text-3xl">{value}</CardTitle>
          <CardDescription>{label}</CardDescription>
        </CardHeader>
      </Card>
    </Link>
  );
}
