export const FREE_PLAN = {
  name: "Free",
  monthlyCredits: 50,
  maxFileMb: 10,
  maxPages: 25,
} as const;

export const CREDIT_PACKS = [
  {
    id: "starter",
    name: "Starter",
    credits: 50,
    usdCents: 499,
    idr: 79_000,
    blurb: "A small top-up when the monthly allowance runs out.",
    featured: false,
  },
  {
    id: "plus",
    name: "Plus",
    credits: 200,
    usdCents: 1499,
    idr: 239_000,
    blurb: "The usual pack for regular merge, convert, and OCR work.",
    featured: true,
  },
  {
    id: "studio",
    name: "Studio",
    credits: 500,
    usdCents: 3499,
    idr: 549_000,
    blurb: "More credits for heavier conversion, OCR, and AI jobs.",
    featured: false,
  },
] as const;

export type CreditPack = (typeof CREDIT_PACKS)[number];

export function creditPackNames(): string {
  const names = CREDIT_PACKS.map((pack) => pack.name);
  if (names.length < 2) return names.join("");
  return `${names.slice(0, -1).join(", ")}, or ${names[names.length - 1]}`;
}
