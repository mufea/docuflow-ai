export function formatByteSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

export function filenameFromDisposition(header: string | null, fallback: string): string {
  if (!header) return fallback;
  const utf = /filename\*=UTF-8''([^;]+)/i.exec(header);
  if (utf?.[1]) {
    try {
      return decodeURIComponent(utf[1]);
    } catch {
      return utf[1];
    }
  }
  const quoted = /filename="([^"]+)"/i.exec(header);
  if (quoted?.[1]) return quoted[1];
  const plain = /filename=([^;]+)/i.exec(header);
  if (plain?.[1]) return plain[1].trim();
  return fallback;
}

export function bytesToBlob(bytes: Uint8Array, type: string): Blob {
  const copy = new Uint8Array(bytes.byteLength);
  copy.set(bytes);
  return new Blob([copy as unknown as BlobPart], { type });
}

export function triggerBlobDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadAuthenticatedFile(path: string, fallbackName: string) {
  const response = await fetch(path, { credentials: "include", cache: "no-store" });
  if (!response.ok) {
    throw new Error("Download failed. Sign in again if the file is still in your account.");
  }
  const blob = await response.blob();
  const name = filenameFromDisposition(response.headers.get("content-disposition"), fallbackName);
  triggerBlobDownload(blob, name);
}

export function downloadTextFile(filename: string, contents: string, type = "text/plain;charset=utf-8") {
  triggerBlobDownload(new Blob([contents], { type }), filename);
}

export function textFromJobPayload(payload: Record<string, unknown>): string | null {
  if (typeof payload.text === "string" && payload.text.trim()) return payload.text;
  if (Array.isArray(payload.pages)) {
    const lines = (payload.pages as Array<Record<string, unknown>>).map((page) => {
      const number = page.page ?? "";
      const text = typeof page.text === "string" ? page.text : "";
      return `--- page ${number} ---\n${text}`.trim();
    });
    const joined = lines.filter(Boolean).join("\n\n");
    return joined || null;
  }
  if (payload.structured && typeof payload.structured === "object") {
    return JSON.stringify(payload.structured, null, 2);
  }
  return null;
}
