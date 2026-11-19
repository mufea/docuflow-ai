import { afterEach, describe, expect, it, vi } from "vitest";
import { Docs } from "./api";
import { downloadAuthenticatedFile, filenameFromDisposition, formatByteSize, textFromJobPayload } from "./download";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("downloads", () => {
  it("builds a same-origin proxy URL for JavaScript downloads", () => {
    expect(Docs.downloadUrl("doc-1", true)).toBe("/v1/documents/doc-1/download?proxy=true");
  });

  it("formats byte sizes for tiny PDFs", () => {
    expect(formatByteSize(446)).toBe("446 B");
    expect(formatByteSize(2048)).toBe("2.0 KB");
  });

  it("reads RFC 5987 and quoted filenames", () => {
    expect(filenameFromDisposition(`attachment; filename="merged.pdf"`, "out.bin")).toBe("merged.pdf");
    expect(filenameFromDisposition("attachment; filename*=UTF-8''edited%20file.pdf", "out.bin")).toBe("edited file.pdf");
  });

  it("downloads authenticated files from the same-origin proxy", async () => {
    const click = vi.fn();
    const remove = vi.fn();
    const appendChild = vi.fn();
    const link = { href: "", download: "", click, remove };
    vi.stubGlobal("document", {
      createElement: vi.fn(() => link),
      body: { appendChild },
    });
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", {
      createObjectURL: vi.fn(() => "blob:result"),
      revokeObjectURL,
    });
    vi.stubGlobal("window", { setTimeout: (callback: () => void) => callback() });
    const fetch = vi.fn(async () => ({
      ok: true,
      blob: async () => new Blob(["pdf"], { type: "application/pdf" }),
      headers: { get: () => `attachment; filename="result.pdf"` },
    }));
    vi.stubGlobal("fetch", fetch);

    await downloadAuthenticatedFile("/v1/documents/doc-1/download?proxy=true", "fallback.pdf");

    expect(fetch).toHaveBeenCalledWith("/v1/documents/doc-1/download?proxy=true", {
      credentials: "include",
      cache: "no-store",
    });
    expect(link.href).toBe("blob:result");
    expect(link.download).toBe("result.pdf");
    expect(appendChild).toHaveBeenCalledWith(link);
    expect(click).toHaveBeenCalledOnce();
    expect(remove).toHaveBeenCalledOnce();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:result");
  });

  it("formats OCR pages and structured payloads", () => {
    expect(
      textFromJobPayload({
        pages: [
          { page: 1, text: "Hello" },
          { page: 2, text: "World" },
        ],
      }),
    ).toContain("page 1");
    expect(textFromJobPayload({ structured: { title: "Invoice" } })).toContain("Invoice");
    expect(textFromJobPayload({ text: "Summary" })).toBe("Summary");
  });
});
