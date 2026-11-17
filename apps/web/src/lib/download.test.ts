import { describe, expect, it } from "vitest";
import { filenameFromDisposition, formatByteSize, textFromJobPayload } from "./download";

describe("downloads", () => {
  it("formats byte sizes for tiny PDFs", () => {
    expect(formatByteSize(446)).toBe("446 B");
    expect(formatByteSize(2048)).toBe("2.0 KB");
  });

  it("reads RFC 5987 and quoted filenames", () => {
    expect(filenameFromDisposition(`attachment; filename="merged.pdf"`, "out.bin")).toBe("merged.pdf");
    expect(filenameFromDisposition("attachment; filename*=UTF-8''edited%20file.pdf", "out.bin")).toBe("edited file.pdf");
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
