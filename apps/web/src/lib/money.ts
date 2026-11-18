export function formatUsdFromCents(cents: number): string {
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" }).format(cents / 100);
}

export function formatIdr(amount: number): string {
  return new Intl.NumberFormat("id-ID", {
    style: "currency",
    currency: "IDR",
    maximumFractionDigits: 0,
  }).format(amount);
}

export function formatTopupAmount(currency: string, amountMinor: number): string {
  return currency === "IDR" ? formatIdr(amountMinor) : formatUsdFromCents(amountMinor);
}
