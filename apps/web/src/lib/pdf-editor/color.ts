import { rgb, type RGB } from "pdf-lib";

export function hexToRgb(hex: string): RGB {
  const value = hex.replace("#", "").trim();
  const normalized = value.length === 3 ? value.split("").map((item) => item + item).join("") : value;
  const int = Number.parseInt(normalized, 16);
  if (!Number.isFinite(int) || normalized.length !== 6) return rgb(0.07, 0.09, 0.15);
  return rgb(((int >> 16) & 255) / 255, ((int >> 8) & 255) / 255, (int & 255) / 255);
}

export function winAnsiText(value: string): string {
  return value.replace(/[^\t\n\r\u0020-\u007e]/g, "?");
}
