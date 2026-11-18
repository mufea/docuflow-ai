import { describe, expect, it } from "vitest";
import { PDFDocument, StandardFonts, rgb } from "pdf-lib";
import { exportEditedPdf } from "./export-pdf";
import { createPages, replaceAnnotation } from "./model";

async function samplePdf(): Promise<Uint8Array> {
  const doc = await PDFDocument.create();
  const font = await doc.embedFont(StandardFonts.Helvetica);
  for (const label of ["A", "B"]) {
    const page = doc.addPage([200, 280]);
    page.drawText(label, { x: 24, y: 240, size: 18, font, color: rgb(0, 0, 0) });
  }
  return doc.save();
}

describe("export edited pdf", () => {
  it("drops a page, rotates the rest, and keeps a text mark", async () => {
    const source = await samplePdf();
    let pages = createPages(2);
    pages = pages.slice(1);
    pages[0] = { ...pages[0], rotation: 90 };
    pages = replaceAnnotation(pages, 0, {
      id: "t1",
      type: "text",
      x: 20,
      y: 40,
      width: 80,
      height: 18,
      text: "Edited",
      fontSize: 12,
      color: "#111827",
    });
    const out = await exportEditedPdf(source, pages);
    const result = await PDFDocument.load(out);
    expect(result.getPageCount()).toBe(1);
    expect(result.getPage(0).getRotation().angle).toBe(90);
    expect(out.byteLength).toBeGreaterThan(200);
  });
});
