import type { PDFDocumentProxy } from "pdfjs-dist";

let workerReady = false;

export async function loadPdfDocument(data: Uint8Array): Promise<PDFDocumentProxy> {
  const pdfjs = await import("pdfjs-dist");
  if (!workerReady) {
    pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";
    workerReady = true;
  }
  const task = pdfjs.getDocument({ data: data.slice(), disableRange: true, disableStream: true });
  try {
    return await task.promise;
  } catch (error) {
    const name = error instanceof Error ? error.name : "";
    const message = error instanceof Error ? error.message : "Unable to open this PDF.";
    if (name === "PasswordException" || /password/i.test(message)) {
      throw new Error("This PDF is password protected. Unlock it in the workspace, then open the result here.");
    }
    throw new Error(message);
  }
}
