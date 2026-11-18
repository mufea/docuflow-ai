"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Docs, Jobs, type DocumentRecord, type JobRecord } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { JobResultPanel } from "@/components/job-result-panel";
import { jobSubtitle } from "@/lib/job-summary";
import { labelForOperation } from "@/lib/tool-visuals";

export default function JobDetailPage() {
  const params = useParams<{ id: string }>();
  const [job, setJob] = useState<JobRecord | null>(null);
  const [docs, setDocs] = useState<DocumentRecord[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Docs.list()
      .then(setDocs)
      .catch(() => setDocs([]));
  }, []);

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
          <p className="mt-1 text-sm text-muted-foreground">{jobSubtitle(job, docs)}</p>
        </div>
        {job.status === "queued" && (
          <Button
            variant="outline"
            onClick={async () => {
              setJob(await Jobs.cancel(job.id));
            }}
          >
            Cancel
          </Button>
        )}
      </div>
      <JobResultPanel job={job} />
    </div>
  );
}
