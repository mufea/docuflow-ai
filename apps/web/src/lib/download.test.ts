import { afterEach, describe, expect, it, vi } from "vitest";
import { downloadAuthenticatedFile, filenameFromDisposition, formatByteSize, textFromJobPayload } from "./download";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("downloads", () => {
  it("formats byte sizes for tiny PDFs", () => {
    expect(formatByteSize(446)).toBe("446 B");
    expect(formatByteSize(2048)).toBe("2.0 KB");
  });

  it("reads RFC 5987 and quoted filenames", () => {
    expect(filenameFromDisposition(`attachment; filename="merged.pdf"`, "out.bin")).toBe("merged.pdf");
    expect(filenameFromDisposition("attachment; filename*=UTF-8''edited%20file.pdf", "out.bin")).toBe("edited file.pdf");
  });

  it("starts authenticated downloads with navigation instead of cross-origin fetch", async () => {
    const click = vi.fn();
    const remove = vi.fn();
    const appendChild = vi.fn();
    const link = { href: "", download: "", click, remove };
    vi.stubGlobal("document", {
      createElement: vi.fn(() => link),
      body: { appendChild },
    });
    const fetch = vi.fn();
    vi.stubGlobal("fetch", fetch);

    await downloadAuthenticatedFile("/v1/documents/doc-1/download", "result.pdf");

    expect(link.href).toBe("/v1/documents/doc-1/download");
    expect(link.download).toBe("result.pdf");
    expect(appendChild).toHaveBeenCalledWith(link);
    expect(click).toHaveBeenCalledOnce();
    expect(remove).toHaveBeenCalledOnce();
    expect(fetch).not.toHaveBeenCalled();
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
