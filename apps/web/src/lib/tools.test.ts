import { describe, expect, it } from "vitest";
import { creditsFor, documentMatchesTool, toolBySlug, TOOLS } from "./tools";

describe("tool catalog", () => {
  it("includes the core PDF operations", () => {
    const slugs = TOOLS.map((tool) => tool.slug);
    expect(slugs).toContain("merge");
    expect(slugs).toContain("unlock");
    expect(toolBySlug("compress")?.name).toBe("Compress PDF");
    expect(toolBySlug("docx_to_pdf")?.description).toMatch(/Word document to PDF/i);
  });

  it("does not point ask at a fake placeholder", () => {
    expect(toolBySlug("ask")?.href).toBe("/app/assistant");
  });

  it("matches documents to the selected tool inputs", () => {
    expect(documentMatchesTool("pdf", "application/pdf", "pdf")).toBe(true);
    expect(documentMatchesTool("image", "image/png", "image+")).toBe(true);
    expect(documentMatchesTool("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx")).toBe(true);
    expect(documentMatchesTool("pdf", "application/pdf", "docx")).toBe(false);
    expect(creditsFor("ocr")).toBe(8);
  });
});
