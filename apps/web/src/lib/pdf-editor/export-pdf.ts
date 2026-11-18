import { LineCapStyle, PDFDocument, StandardFonts, degrees } from "pdf-lib";
import { hexToRgb, winAnsiText } from "./color";
import { dataUrlMime, dataUrlToBytes } from "./filenames";
import type { EditorPage } from "./types";

export async function exportEditedPdf(source: Uint8Array, pages: EditorPage[]): Promise<Uint8Array> {
  if (pages.length === 0) throw new Error("This document has no pages left to download.");
  const input = await PDFDocument.load(source);
  const output = await PDFDocument.create();
  const copied = await output.copyPages(
    input,
    pages.map((page) => page.sourceIndex),
  );
  const font = await output.embedFont(StandardFonts.Helvetica);

  for (const [index, page] of copied.entries()) {
    const spec = pages[index];
    output.addPage(page);
    if (spec.rotation) page.setRotation(degrees(spec.rotation));
    for (const annotation of spec.annotations) {
      if (annotation.type === "text") {
        const lines = winAnsiText(annotation.text || "Text").split("\n");
        const size = Math.max(6, annotation.fontSize);
        lines.forEach((line, lineIndex) => {
          page.drawText(line || " ", {
            x: annotation.x,
            y: annotation.y + annotation.height - size * (lineIndex + 1),
            size,
            font,
            color: hexToRgb(annotation.color),
          });
        });
      } else if (annotation.type === "highlight" || annotation.type === "cover") {
        page.drawRectangle({
          x: annotation.x,
          y: annotation.y,
          width: annotation.width,
          height: annotation.height,
          color: hexToRgb(annotation.color),
          opacity: annotation.type === "highlight" ? 0.38 : 1,
          borderWidth: 0,
        });
      } else if (annotation.type === "ink") {
        for (let i = 1; i < annotation.points.length; i += 1) {
          const start = annotation.points[i - 1];
          const end = annotation.points[i];
          page.drawLine({
            start,
            end,
            thickness: annotation.strokeWidth,
            color: hexToRgb(annotation.color),
            opacity: 1,
            lineCap: LineCapStyle.Round,
          });
        }
      } else if (annotation.type === "image") {
        const bytes = dataUrlToBytes(annotation.dataUrl);
        const mime = dataUrlMime(annotation.dataUrl);
        const image = mime.includes("jpeg") || mime.includes("jpg") ? await output.embedJpg(bytes) : await output.embedPng(bytes);
        page.drawImage(image, {
          x: annotation.x,
          y: annotation.y,
          width: annotation.width,
          height: annotation.height,
        });
      }
    }
  }

  return output.save();
}
