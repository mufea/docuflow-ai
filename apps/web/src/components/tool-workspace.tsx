"use client";

import { useMemo, useState } from "react";
import Link from "next/link";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { FileDrop } from "@/components/file-drop";
import { JobResultPanel } from "@/components/job-result-panel";
import { ToolOptionFields } from "@/components/tool-option-fields";
import { Auth, Docs, Jobs, type JobRecord } from "@/lib/api";
import { DEFAULT_JOB_FORM, acceptForInputs, buildJobParams, hintForInputs, minimumFilesFor, type JobFormState } from "@/lib/job-params";
import { creditsFor, type ToolDefinition } from "@/lib/tools";

type Props = {
  tool: ToolDefinition;
  available?: boolean;
  unavailableReason?: string;
  credits?: number;
};

export function ToolWorkspace({ tool, available = true, unavailableReason, credits }: Props) {
  const [runCount, setRunCount] = useState(0);
  const [files, setFiles] = useState<File[]>([]);
  const [form, setForm] = useState<JobFormState>(DEFAULT_JOB_FORM);
  const [busy, setBusy] = useState(false);
  const [job, setJob] = useState<JobRecord | null>(null);
  const multiple = tool.inputs.endsWith("+");
  const hint = useMemo(() => hintForInputs(tool.inputs), [tool.inputs]);
  const cost = credits ?? creditsFor(tool.slug);

  async function run() {
    setBusy(true);
    setJob(null);
    try {
      await Auth.me();
      if (files.length < minimumFilesFor(tool.slug, tool.inputs)) {
        throw new Error(tool.slug === "merge" ? "Choose at least two PDF files." : "Choose at least one file.");
      }
      const uploaded = [];
      for (const file of files) {
        uploaded.push(await Docs.upload(file));
      }
      const params = buildJobParams(tool.slug, form);
      const nextRun = runCount + 1;
      setRunCount(nextRun);
      const created = await Jobs.create({
        operation: tool.slug,
        document_ids: uploaded.map((item) => item.id),
        params,
        idempotency_key: `${tool.slug}-${uploaded.map((item) => item.id).join("-")}-${nextRun}`,
      });
      setJob(created);
      await poll(created.id);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Processing failed");
    } finally {
      setBusy(false);
    }
  }

  async function poll(id: string) {
    for (let attempt = 0; attempt < 180; attempt += 1) {
      const current = await Jobs.get(id);
      setJob(current);
      if (["completed", "failed", "cancelled"].includes(current.status)) {
        if (current.status === "completed") toast.success("Your file is ready to download");
        if (current.status === "failed") toast.error(current.error_message || "Job failed");
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    toast.error("The job is still queued. Redeploy the API or start the worker, then open job history to retry.");
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.2fr_0.8fr]">
      <div className="space-y-4">
        {!available && (
          <Alert>
            <AlertTitle>Unavailable on this server</AlertTitle>
            <AlertDescription>{unavailableReason || "The required engine is not installed."}</AlertDescription>
          </Alert>
        )}
        <FileDrop accept={acceptForInputs(tool.inputs)} multiple={multiple} files={files} onChange={setFiles} hint={hint} />
        <ToolOptionFields tool={tool} form={form} onChange={(patch) => setForm((current) => ({ ...current, ...patch }))} />
        <div className="flex flex-wrap items-center gap-3">
          <Button size="lg" onClick={run} disabled={busy || !available}>
            {busy ? "Working…" : `Run ${tool.name}`}
          </Button>
          <span className="rounded-full bg-primary/10 px-3 py-1 text-sm font-medium text-primary">
            {cost} credit{cost === 1 ? "" : "s"}
          </span>
          <Link className="text-sm text-primary hover:underline" href={`/app/workspace?tool=${tool.slug}`}>
            Open in workspace
          </Link>
        </div>
      </div>
      <JobResultPanel job={job} busy={busy} />
    </div>
  );
}
