"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Download, FileDown, Loader2, RotateCcw } from "lucide-react";
import { toast } from "sonner";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { StatusBadge } from "@/components/status-badge";
import { downloadAuthenticatedFile, downloadTextFile, textFromJobPayload } from "@/lib/download";
import { Docs, type DocumentRecord, type JobRecord } from "@/lib/api";
import { labelForOperation } from "@/lib/tool-visuals";

type Props = {
  job: JobRecord | null;
  busy?: boolean;
  onUseResults?: (documents: DocumentRecord[]) => void;
};

export function JobResultPanel({ job, busy, onUseResults }: Props) {
  const [fetched, setFetched] = useState<{ key: string; rows: DocumentRecord[] }>({ key: "", rows: [] });
  const [downloading, setDownloading] = useState<string | null>(null);
  const resultKey = (job?.result_document_ids ?? []).join(",");
  const results = fetched.key === resultKey ? fetched.rows : [];

  useEffect(() => {
    if (!resultKey) return;
    const ids = resultKey.split(",");
    let cancelled = false;
    Promise.all(ids.map((id) => Docs.get(id)))
      .then((rows) => {
        if (!cancelled) setFetched({ key: resultKey, rows });
      })
      .catch(() => {
        if (!cancelled) {
          setFetched({
            key: resultKey,
            rows: ids.map((id) => ({
              id,
              original_filename: "result",
              content_type: "application/octet-stream",
              kind: "unknown",
              byte_size: 0,
              page_count: null,
              origin: "job",
              expires_at: "",
              created_at: null,
            })),
          });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [resultKey]);

  const payloadText = job ? textFromJobPayload(job.result_payload) : null;
  const completed = job?.status === "completed";

  async function downloadOne(doc: DocumentRecord) {
    setDownloading(doc.id);
    try {
      await downloadAuthenticatedFile(Docs.downloadUrl(doc.id), doc.original_filename || "result");
      toast.success(`Download started for ${doc.original_filename || "result"}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Download failed");
    } finally {
      setDownloading(null);
    }
  }

  async function downloadAll() {
    for (const doc of results) {
      await downloadOne(doc);
    }
    if (payloadText) {
      downloadTextFile(textFilename(job), payloadText, payloadText.trim().startsWith("{") ? "application/json" : "text/plain;charset=utf-8");
    }
  }

  return (
    <aside className="space-y-4 rounded-3xl bg-card p-5 shadow-sm ring-1 ring-foreground/10">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h2 className="font-heading text-lg">Result</h2>
          {job && <p className="text-xs text-muted-foreground">{labelForOperation(job.operation)}</p>}
        </div>
        {job && <StatusBadge status={job.status} />}
      </div>

      {!job && (
        <p className="text-sm text-muted-foreground">
          Run a tool to process files in your account. The finished PDF, Word, Excel, images, or extracted text appear here for download. Originals are never overwritten.
        </p>
      )}

      {job && (
        <div className="space-y-3 text-sm">
          {job.status === "queued" && (
            <p className="text-muted-foreground">
              Waiting for a processor. Refresh this page if the job stays queued after a minute.
            </p>
          )}
          <Progress value={job.progress} />
          {busy && job.status === "processing" && (
            <p className="flex items-center gap-2 text-muted-foreground">
              <Loader2 className="size-4 animate-spin" />
              Working on your file…
            </p>
          )}
          {job.error_message && <p className="text-destructive">{job.error_message}</p>}

          {completed && (results.length > 0 || payloadText) && (
            <div className="space-y-2">
              {results.map((doc) => (
                <button
                  key={doc.id}
                  type="button"
                  className="flex h-11 w-full items-center justify-center gap-2 rounded-xl bg-primary text-sm font-medium text-primary-foreground hover:bg-primary/90 disabled:opacity-60"
                  onClick={() => downloadOne(doc)}
                  disabled={downloading === doc.id}
                >
                  {downloading === doc.id ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}
                  Download {doc.original_filename}
                </button>
              ))}
              {payloadText && (
                <Button
                  type="button"
                  variant="secondary"
                  className="h-11 w-full"
                  onClick={() =>
                    downloadTextFile(
                      textFilename(job),
                      payloadText,
                      payloadText.trim().startsWith("{") ? "application/json" : "text/plain;charset=utf-8",
                    )
                  }
                >
                  <FileDown />
                  Download {textFilename(job)}
                </Button>
              )}
              {results.length + (payloadText ? 1 : 0) > 1 && (
                <Button type="button" variant="outline" className="w-full" onClick={downloadAll}>
                  Download all
                </Button>
              )}
              {onUseResults && results.length > 0 && (
                <Button type="button" variant="ghost" className="w-full" onClick={() => onUseResults(results)}>
                  <RotateCcw />
                  Continue editing this result
                </Button>
              )}
            </div>
          )}

          {typeof job.result_payload.text === "string" && (
            <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-md bg-muted p-3 text-xs">
              {job.result_payload.text}
            </pre>
          )}
          {Array.isArray(job.result_payload.citations) && (
            <ul className="list-disc pl-4">
              {(job.result_payload.citations as Array<{ page: number; quote: string }>).map((item, index) => (
                <li key={index}>
                  Page {item.page}: {item.quote}
                </li>
              ))}
            </ul>
          )}
          {Array.isArray(job.result_payload.limitations) && (
            <Alert>
              <AlertTitle>Conversion limits</AlertTitle>
              <AlertDescription>
                {(job.result_payload.limitations as string[]).slice(0, 3).join(" ")}
              </AlertDescription>
            </Alert>
          )}
          <Link className="text-sm text-primary hover:underline" href={`/app/jobs/${job.id}`}>
            Open in job history
          </Link>
        </div>
      )}
      <div className="text-xs text-muted-foreground">
        Files stay in your account and expire on a retention schedule. Live AI providers stay off unless an operator enables them.
      </div>
    </aside>
  );
}

function textFilename(job: JobRecord | null): string {
  if (!job) return "result.txt";
  if (job.operation === "extract_structured") return "extracted-data.json";
  if (job.operation === "ocr") return "ocr-text.txt";
  if (job.operation === "extract_text") return "extracted-text.txt";
  if (job.operation === "summarize") return "summary.txt";
  if (job.operation === "ask") return "answer.txt";
  return `${job.operation}.txt`;
}
