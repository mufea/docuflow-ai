import { describe, expect, it } from "vitest";
import { dataUrlToBytes, editedPdfFilename } from "./filenames";

describe("editor filenames", () => {
  it("inserts .edited before the pdf suffix", () => {
    expect(editedPdfFilename("Invoice.PDF")).toBe("Invoice.edited.pdf");
    expect(editedPdfFilename("notes")).toBe("notes.edited.pdf");
  });

  it("decodes a tiny PNG data URL", () => {
    const bytes = dataUrlToBytes("data:image/png;base64,aGVsbG8=");
    expect(Array.from(bytes)).toEqual([104, 101, 108, 108, 111]);
  });
});
