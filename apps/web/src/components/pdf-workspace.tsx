"use client";

import { useEffect, useMemo, useState } from "react";
import { toast } from "sonner";
import Link from "next/link";
import { FileText, PenLine, Play, Trash2 } from "lucide-react";
import { FileDrop } from "@/components/file-drop";
import { JobResultPanel } from "@/components/job-result-panel";
import { ToolOptionFields } from "@/components/tool-option-fields";
import { Button } from "@/components/ui/button";
import { Auth, Docs, Jobs, type DocumentRecord, type JobRecord } from "@/lib/api";
import { formatByteSize } from "@/lib/download";
import { DEFAULT_JOB_FORM, acceptForInputs, buildJobParams, hintForInputs, minimumFilesFor, type JobFormState } from "@/lib/job-params";
import { TOOLS, creditsFor, documentMatchesTool, toolBySlug, type ToolDefinition } from "@/lib/tools";
import { ToolIcon } from "@/lib/tool-visuals";
import { cn } from "cn";

const GROUPS: ToolDefinition["group"][] = ["edit", "convert", "ai"];

type Props = {
  initialTool?: string;
};

export function PdfWorkspace({ initialTool = "merge" }: Props) {
  const [toolSlug, setToolSlug] = useState(toolBySlug(initialTool)?.slug ?? "merge");
  const tool = toolBySlug(toolSlug) ?? TOOLS[0];
  const [library, setLibrary] = useState<DocumentRecord[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [uploads, setUploads] = useState<File[]>([]);
  const [form, setForm] = useState<JobFormState>(DEFAULT_JOB_FORM);
  const [busy, setBusy] = useState(false);
  const [runCount, setRunCount] = useState(0);
  const [job, setJob] = useState<JobRecord | null>(null);
  const [credits, setCredits] = useState<number | null>(null);

  const compatibleLibrary = useMemo(
    () => library.filter((doc) => documentMatchesTool(doc.kind, doc.content_type, tool.inputs)),
    [library, tool],
  );
  const validSelectedIds = useMemo(
    () => selectedIds.filter((id) => compatibleLibrary.some((doc) => doc.id === id)),
    [selectedIds, compatibleLibrary],
  );

  useEffect(() => {
    Auth.me()
      .then((user) => setCredits(user.credits_available))
      .catch(() => setCredits(null));
    refreshLibrary();
  }, []);

  async function refreshLibrary() {
    try {
      setLibrary(await Docs.list());
    } catch {
      setLibrary([]);
    }
  }

  function toggleDocument(id: string) {
    setSelectedIds((current) => {
      if (current.includes(id)) return current.filter((item) => item !== id);
      if (!tool.inputs.endsWith("+")) return [id];
      return [...current, id];
    });
  }

  async function run() {
    setBusy(true);
    setJob(null);
    try {
      await Auth.me();
      const needed = minimumFilesFor(tool.slug, tool.inputs);
      const uploaded: DocumentRecord[] = [];
      for (const file of uploads) {
        uploaded.push(await Docs.upload(file));
      }
      const documentIds = [...validSelectedIds, ...uploaded.map((item) => item.id)];
      if (documentIds.length < needed) {
        throw new Error(
          tool.slug === "merge"
            ? "Merge needs at least two PDFs. Select files from your library or upload them."
            : "Choose at least one matching file.",
        );
      }
      if (tool.slug === "unlock" && !form.password) {
        throw new Error("Enter the current password to unlock this PDF.");
      }
      if (tool.slug === "protect" && !form.newPassword) {
        throw new Error("Enter a new password to protect this PDF.");
      }
      const params = buildJobParams(tool.slug, form);
      const nextRun = runCount + 1;
      setRunCount(nextRun);
      const created = await Jobs.create({
        operation: tool.slug,
        document_ids: documentIds,
        params,
        idempotency_key: `${tool.slug}-${documentIds.join("-")}-${nextRun}`,
      });
      setJob(created);
      setUploads([]);
      await refreshLibrary();
      await poll(created.id);
      const me = await Auth.me().catch(() => null);
      if (me) {
        setCredits(me.credits_available);
        window.dispatchEvent(new Event("docuflow:credits"));
      }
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
        await refreshLibrary();
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, 500));
    }
    toast.error("The job is still queued. Open job history to retry after the API is ready.");
  }

  function useResults(documents: DocumentRecord[]) {
    const pdfs = documents.filter((doc) => documentMatchesTool(doc.kind, doc.content_type, "pdf"));
    const next = pdfs.length ? pdfs : documents;
    setLibrary((current) => {
      const byId = new Map(current.map((item) => [item.id, item]));
      for (const doc of next) byId.set(doc.id, doc);
      return Array.from(byId.values());
    });
    setSelectedIds(next.map((doc) => doc.id));
    setUploads([]);
    if (next[0] && !documentMatchesTool(next[0].kind, next[0].content_type, tool.inputs)) {
      setToolSlug("compress");
    }
    toast.success("Result loaded. Choose the next edit, then process again.");
  }

  const selectedCount = validSelectedIds.length + uploads.length;
  const cost = creditsFor(tool.slug);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="font-heading text-3xl tracking-tight">PDF workspace</h1>
          <p className="text-muted-foreground">
            Upload or pick a file, choose an edit, and download the finished document. Open the visual editor to mark up a PDF in the browser.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            className="inline-flex h-10 items-center gap-2 rounded-lg bg-secondary px-3 text-sm font-medium text-secondary-foreground hover:bg-muted"
            href={validSelectedIds[0] ? `/app/editor?doc=${validSelectedIds[0]}` : "/app/editor"}
          >
            <PenLine className="size-4" />
            Visual editor
          </Link>
          {typeof credits === "number" && (
            <p className="rounded-full bg-primary/10 px-3 py-1 text-sm font-medium text-primary">{credits} credits available</p>
          )}
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1.15fr_0.85fr]">
        <div className="space-y-5">
          <section className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
            <div className="mb-3 flex items-center justify-between gap-3">
              <h2 className="font-heading text-lg">1. Files</h2>
              <span className="text-xs text-muted-foreground">{selectedCount} selected</span>
            </div>
            {compatibleLibrary.length > 0 && (
              <ul className="mb-4 grid gap-2">
                {compatibleLibrary.map((doc) => {
                  const active = selectedIds.includes(doc.id);
                  return (
                    <li key={doc.id}>
                      <button
                        type="button"
                        onClick={() => toggleDocument(doc.id)}
                        className={cn(
                          "flex w-full items-center justify-between gap-3 rounded-2xl border px-3 py-2 text-left text-sm transition",
                          active ? "border-primary bg-primary/10" : "border-transparent bg-muted/60 hover:bg-muted",
                        )}
                      >
                        <span className="flex min-w-0 items-center gap-2">
                          <FileText className="size-4 shrink-0 text-primary" />
                          <span className="truncate">
                            {doc.original_filename}
                            {doc.page_count ? ` · ${doc.page_count} pages` : ""}
                          </span>
                        </span>
                        <span className="shrink-0 text-xs text-muted-foreground">{formatByteSize(doc.byte_size)}</span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
            <FileDrop
              accept={acceptForInputs(tool.inputs)}
              multiple={tool.inputs.endsWith("+")}
              files={uploads}
              onChange={setUploads}
              hint={hintForInputs(tool.inputs)}
            />
            {validSelectedIds.length > 0 && (
              <Button type="button" variant="ghost" className="mt-2" onClick={() => setSelectedIds([])}>
                <Trash2 />
                Clear library selection
              </Button>
            )}
          </section>

          <section className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
            <h2 className="font-heading text-lg">2. Edit action</h2>
            {GROUPS.map((group) => (
              <div key={group} className="mt-4">
                <p className="mb-2 text-xs font-medium uppercase tracking-[0.16em] text-muted-foreground">
                  {group === "edit" ? "Edit" : group === "convert" ? "Convert" : "AI and OCR"}
                </p>
                <div className="flex flex-wrap gap-2">
                  {TOOLS.filter((item) => item.group === group).map((item) => {
                    const active = item.slug === tool.slug;
                    return (
                      <button
                        key={item.slug}
                        type="button"
                        onClick={() => {
                          setToolSlug(item.slug);
                          if (item.slug !== tool.slug) {
                            setUploads([]);
                            if (!item.inputs.endsWith("+")) {
                              setSelectedIds((current) => current.slice(0, 1));
                            }
                          }
                        }}
                        className={cn(
                          "inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-sm transition",
                          active ? "bg-primary text-primary-foreground" : "bg-muted hover:bg-muted/80",
                        )}
                      >
                        <ToolIcon slug={item.slug} className="size-3.5" />
                        {item.name}
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}
            <p className="mt-4 text-sm text-muted-foreground">{tool.description}</p>
          </section>

          <section className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
            <h2 className="font-heading text-lg">3. Options</h2>
            <p className="mt-1 text-sm text-muted-foreground">Only the fields this action needs. Skip this step for merge, convert, or compress defaults.</p>
            <div className="mt-4">
              <ToolOptionFields tool={tool} form={form} onChange={(patch) => setForm((current) => ({ ...current, ...patch }))} />
            </div>
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Button size="lg" onClick={run} disabled={busy}>
                {busy ? "Working…" : "Process and prepare download"}
                {!busy && <Play />}
              </Button>
              <span className="rounded-full bg-primary/10 px-3 py-1 text-sm font-medium text-primary">
                {cost} credit{cost === 1 ? "" : "s"}
              </span>
            </div>
          </section>
        </div>

        <JobResultPanel job={job} busy={busy} onUseResults={useResults} />
      </div>
    </div>
  );
}
