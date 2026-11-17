"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Docs, Jobs, type JobRecord } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { StatusBadge } from "@/components/status-badge";
import { labelForOperation } from "@/lib/tool-visuals";

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const [job, setJob] = useState<JobRecord | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let timer: number;
    async function load() {
      try {
        const current = await Jobs.get(params.id);
        setJob(current);
        if (!["completed", "failed", "cancelled"].includes(current.status)) {
          timer = window.setTimeout(load, 800);
        }
      } catch (err) {
        setError(err instanceof Error ? err.message : "Job not found");
      }
    }
    load();
    return () => window.clearTimeout(timer);
  }, [params.id]);

  if (error) return <p className="text-destructive">{error}</p>;
  if (!job) return <p className="text-muted-foreground">Loading job…</p>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">{labelForOperation(job.operation)}</h1>
          <p className="mt-1 text-sm text-muted-foreground">{job.id}</p>
        </div>
        <StatusBadge status={job.status} />
      </div>
      <div className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
        <Progress value={job.progress} />
        {job.error_message && <p className="mt-3 text-destructive">{job.error_message}</p>}
        {job.status === "queued" && (
          <Button
            className="mt-4"
            variant="outline"
            onClick={async () => {
              setJob(await Jobs.cancel(job.id));
            }}
          >
            Cancel
          </Button>
        )}
        <div className="mt-4 space-y-2">
          {job.result_document_ids.map((id) => (
            <a
              key={id}
              className="flex h-10 items-center justify-center rounded-xl bg-primary text-sm font-medium text-primary-foreground hover:bg-primary/90"
              href={Docs.downloadUrl(id)}
            >
              Download result
            </a>
          ))}
        </div>
      </div>
      {typeof job.result_payload.text === "string" && (
        <pre className="max-h-96 overflow-auto whitespace-pre-wrap rounded-3xl bg-card p-4 text-sm ring-1 ring-foreground/10">
          {job.result_payload.text}
        </pre>
      )}
    </div>
  );
}
