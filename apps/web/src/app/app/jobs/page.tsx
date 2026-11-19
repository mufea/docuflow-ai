"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Docs, Jobs, type DocumentRecord, type JobRecord } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { Button, buttonVariants } from "@/components/ui/button";
import { jobSubtitle } from "@/lib/job-summary";
import { labelForOperation } from "@/lib/tool-visuals";

const JOBS_PAGE_SIZE = 20;
const REMOVABLE_JOB_STATUSES = new Set(["completed", "failed", "cancelled"]);

export default function JobsPage() {
  const [jobs, setJobs] = useState<JobRecord[]>([]);
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [jobsPage, setJobsPage] = useState(1);
  const [jobsTotal, setJobsTotal] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [removeError, setRemoveError] = useState<string | null>(null);
  const [removingJobId, setRemovingJobId] = useState<string | null>(null);

  useEffect(() => {
    Docs.list()
      .then(setDocs)
      .catch((err) => setError(err instanceof Error ? err.message : "Unable to load jobs"));
  }, []);

  useEffect(() => {
    let cancelled = false;
    Jobs.list(jobsPage, JOBS_PAGE_SIZE)
      .then((result) => {
        if (cancelled) return;
        setJobs(result.items);
        setJobsTotal(result.total);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Unable to load jobs");
      });
    return () => {
      cancelled = true;
    };
  }, [jobsPage]);

  async function removeJob(job: JobRecord) {
    const confirmed = window.confirm(
      "Remove this job history and all generated files? This action cannot be undone.",
    );
    if (!confirmed) return;

    setRemoveError(null);
    setRemovingJobId(job.id);
    try {
      await Jobs.remove(job.id);
      setJobs((current) => current.filter((item) => item.id !== job.id));
      setJobsTotal((current) => Math.max(0, current - 1));
      if (jobs.length === 1 && jobsPage > 1) {
        setJobsPage((current) => current - 1);
      }
    } catch (err) {
      setRemoveError(err instanceof Error ? err.message : "Unable to remove job");
    } finally {
      setRemovingJobId(null);
    }
  }

  if (error) return <p className="text-destructive">{error}</p>;

  return (
    <div>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">Job history</h1>
          <p className="text-sm text-muted-foreground">Every processing run stays here with its status and download.</p>
        </div>
        <Link className={buttonVariants()} href="/app/workspace">
          New job
        </Link>
      </div>
      {removeError && <p className="mt-4 text-sm text-destructive">{removeError}</p>}
      <ul className="mt-4 divide-y rounded-3xl bg-card ring-1 ring-foreground/10">
        {jobs.map((job) => (
          <li key={job.id} className="grid gap-2 px-4 py-3 md:grid-cols-[1fr_auto_auto] md:items-center">
            <div className="min-w-0">
              <p className="font-medium">{labelForOperation(job.operation)}</p>
              <p className="truncate text-sm text-muted-foreground">{jobSubtitle(job, docs)}</p>
            </div>
            <StatusBadge status={job.status} />
            <div className="flex items-center gap-2">
              <Link className="text-sm text-primary hover:underline" href={`/app/jobs/${job.id}`}>
                Details
              </Link>
              {REMOVABLE_JOB_STATUSES.has(job.status) && (
                <Button
                  type="button"
                  variant="destructive"
                  size="xs"
                  disabled={removingJobId === job.id}
                  onClick={() => removeJob(job)}
                >
                  {removingJobId === job.id ? "Removing…" : "Remove"}
                </Button>
              )}
            </div>
          </li>
        ))}
        {jobs.length === 0 && (
          <li className="px-4 py-10 text-center text-muted-foreground">
            No processing jobs yet.{" "}
            <Link className="text-primary hover:underline" href="/tools">
              Choose a tool
            </Link>
          </li>
        )}
      </ul>
      {jobsTotal > 0 && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Showing {(jobsPage - 1) * JOBS_PAGE_SIZE + 1}–{Math.min(jobsPage * JOBS_PAGE_SIZE, jobsTotal)} of {jobsTotal}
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
    </div>
  );
}
