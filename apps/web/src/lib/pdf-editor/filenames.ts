export function editedPdfFilename(original: string): string {
  const trimmed = original.trim() || "document.pdf";
  if (/\.pdf$/i.test(trimmed)) return trimmed.replace(/\.pdf$/i, ".edited.pdf");
  return `${trimmed}.edited.pdf`;
}

export function dataUrlToBytes(dataUrl: string): Uint8Array {
  const match = /^data:([^;]+);base64,(.+)$/.exec(dataUrl);
  if (!match) throw new Error("Image data is not a valid data URL.");
  const binary = atob(match[2]);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i);
  return bytes;
}

export function dataUrlMime(dataUrl: string): string {
  return /^data:([^;]+);/i.exec(dataUrl)?.[1] ?? "image/png";
}
