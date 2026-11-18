import Link from "next/link";
import { Check, Sparkles } from "lucide-react";
import { buttonVariants } from "@/components/ui/button";
import { CREDIT_PACKS } from "@/lib/credit-packs";
import { formatIdr, formatUsdFromCents } from "@/lib/money";
import { cn } from "cn";

export function CreditPackGrid({
  ctaHref = "/app/billing",
  ctaLabel = "Buy this pack",
}: {
  ctaHref?: string;
  ctaLabel?: string;
}) {
  return (
    <ul className="grid gap-4 md:grid-cols-3">
      {CREDIT_PACKS.map((pack) => (
        <li
          key={pack.id}
          className={cn(
            "flex flex-col rounded-3xl bg-card p-6 ring-1 ring-foreground/10",
            pack.featured && "ring-2 ring-primary/30 shadow-glow",
          )}
        >
          {pack.featured ? (
            <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-primary px-3 py-1 text-xs font-medium text-primary-foreground">
              <Sparkles className="size-3.5" />
              Most chosen
            </span>
          ) : (
            <span className="text-xs font-medium uppercase tracking-[0.18em] text-primary">Credit pack</span>
          )}
          <h3 className="mt-4 font-heading text-3xl">{pack.name}</h3>
          <p className="mt-1 text-muted-foreground">{pack.credits} credits</p>
          <p className="mt-5 font-heading text-4xl tracking-tight">{formatUsdFromCents(pack.usdCents)}</p>
          <p className="text-sm text-muted-foreground">{formatIdr(pack.idr)}</p>
          <p className="mt-4 text-sm text-pretty text-muted-foreground">{pack.blurb}</p>
          <ul className="mt-5 space-y-2 text-sm">
            <li className="flex items-start gap-2">
              <Check className="mt-0.5 size-4 shrink-0 text-primary" />
              PayPal in USD
            </li>
            <li className="flex items-start gap-2">
              <Check className="mt-0.5 size-4 shrink-0 text-primary" />
              Bank transfer in IDR
            </li>
          </ul>
          <Link className={buttonVariants({ className: "mt-6 w-full", variant: pack.featured ? "default" : "outline" })} href={ctaHref}>
            {ctaLabel}
          </Link>
        </li>
      ))}
    </ul>
  );
}
