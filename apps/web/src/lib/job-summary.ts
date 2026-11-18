import type { DocumentRecord, JobRecord } from "./api";

export function formatAdminJobStamp(
  iso: string | null,
  timeZone?: string,
): { date: string; time: string } {
  if (!iso) return { date: "Unknown date", time: "Unknown time" };
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return { date: "Unknown date", time: "Unknown time" };
  const zone = timeZone ? { timeZone } : {};
  return {
    date: new Intl.DateTimeFormat("en-GB", {
      day: "numeric",
      month: "short",
      year: "numeric",
      ...zone,
    }).format(date),
    time: new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      ...zone,
    }).format(date),
  };
}

export function formatJobWhen(iso: string | null, now = Date.now()): string {
  if (!iso) return "Time unknown";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "Time unknown";
  const delta = now - date.getTime();
  const minutes = Math.round(delta / 60_000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days}d ago`;
  return date.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function filenamesForJob(job: JobRecord, documents: DocumentRecord[]): string {
  const byId = new Map(documents.map((doc) => [doc.id, doc.original_filename]));
  const names = [...new Set(job.input_document_ids.map((id) => byId.get(id)).filter((name): name is string => Boolean(name)))];
  if (names.length === 1) return names[0];
  if (names.length === 2) return `${names[0]} + ${names[1]}`;
  if (names.length > 2) return `${names[0]} +${names.length - 1} more`;
  const count = job.input_document_ids.length;
  if (count === 1) return "1 file";
  if (count > 1) return `${count} files`;
  return "No file attached";
}

export function jobSubtitle(job: JobRecord, documents: DocumentRecord[] = [], now = Date.now()): string {
  return `${formatJobWhen(job.created_at, now)} · ${filenamesForJob(job, documents)}`;
}
