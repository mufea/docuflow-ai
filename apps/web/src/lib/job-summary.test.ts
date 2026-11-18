import { describe, expect, it } from "vitest";
import type { DocumentRecord, JobRecord } from "./api";
import { filenamesForJob, formatAdminJobStamp, formatJobWhen, jobSubtitle } from "./job-summary";

const now = Date.parse("2026-11-18T12:00:00.000Z");

function job(partial: Partial<JobRecord>): JobRecord {
  return {
    id: "85e5b3443b7e4739bdeaec4ded008bf7",
    operation: "compress",
    status: "completed",
    progress: 100,
    params: {},
    input_document_ids: ["doc-1"],
    result_document_ids: [],
    result_payload: {},
    error_code: null,
    error_message: null,
    credits_reserved: 1,
    created_at: "2026-11-18T11:50:00.000Z",
    completed_at: "2026-11-18T11:50:05.000Z",
    ...partial,
  };
}

const docs: DocumentRecord[] = [
  {
    id: "doc-1",
    original_filename: "invoice.pdf",
    content_type: "application/pdf",
    kind: "pdf",
    byte_size: 1200,
    page_count: 2,
    origin: "upload",
    expires_at: "",
    created_at: null,
  },
  {
    id: "doc-2",
    original_filename: "scan.pdf",
    content_type: "application/pdf",
    kind: "pdf",
    byte_size: 800,
    page_count: 1,
    origin: "upload",
    expires_at: "",
    created_at: null,
  },
];

describe("job summary", () => {
  it("formats admin job date and time in a fixed zone", () => {
    expect(formatAdminJobStamp("2026-11-18T11:50:00.000Z", "UTC")).toEqual({
      date: "18 Nov 2026",
      time: "11:50",
    });
    expect(formatAdminJobStamp(null)).toEqual({ date: "Unknown date", time: "Unknown time" });
  });

  it("formats relative times instead of raw ids", () => {
    expect(formatJobWhen("2026-11-18T11:59:50.000Z", now)).toBe("Just now");
    expect(formatJobWhen("2026-11-18T11:50:00.000Z", now)).toBe("10 min ago");
    expect(formatJobWhen("2026-11-18T09:00:00.000Z", now)).toBe("3h ago");
  });

  it("names input files when they are still in the library", () => {
    expect(filenamesForJob(job({ input_document_ids: ["doc-1", "doc-2"] }), docs)).toBe("invoice.pdf + scan.pdf");
    expect(filenamesForJob(job({ input_document_ids: ["missing"] }), [])).toBe("1 file");
  });

  it("builds a human subtitle without the hex job id", () => {
    expect(jobSubtitle(job({}), docs, now)).toBe("10 min ago · invoice.pdf");
    expect(jobSubtitle(job({}), docs, now)).not.toContain("85e5b344");
  });
});
