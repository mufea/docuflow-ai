import type { Metadata } from "next";
import Link from "next/link";
import { Check } from "lucide-react";
import { CreditPackGrid } from "@/components/credit-pack-grid";
import { PageHeader } from "@/components/page-header";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { buttonVariants } from "@/components/ui/button";
import { FREE_PLAN, creditPackNames } from "@/lib/credit-packs";

export const metadata: Metadata = {
  title: "Pricing",
  description: `Start free with ${FREE_PLAN.monthlyCredits} credits each month, then buy ${creditPackNames()} credit packs with PayPal or bank transfer.`,
};

const included = [
  `${FREE_PLAN.monthlyCredits} credits every month`,
  `Files up to ${FREE_PLAN.maxFileMb} MB and ${FREE_PLAN.maxPages} pages`,
  "Core PDF edit tools",
  "Conversion, OCR, and thumbnails",
  "Mock AI summaries, Q&A, and extraction with page citations",
  "Background jobs, downloads, and usage ledger",
  "Account isolation and automatic file expiry",
  `${creditPackNames()} packs when you need more credits`,
];

export default function PricingPage() {
  return (
    <>
      <SiteHeader />
      <main className="relative isolate flex-1 overflow-hidden">
        <div className="bg-mesh pointer-events-none absolute inset-0 -z-10" />
        <div className="mx-auto w-full max-w-6xl px-4 py-12 lg:py-16">
          <PageHeader
            eyebrow="Pricing"
            title="Start free. Buy credits when you need more."
            description="Every account stays on Free. Extra credits come from Starter, Plus, and Studio packs — PayPal in USD or bank transfer in IDR."
          />

          <div className="mt-12 grid items-start gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
            <article className="relative overflow-hidden rounded-3xl bg-card p-6 shadow-glow ring-2 ring-primary/25 sm:p-8">
              <span className="text-xs font-medium uppercase tracking-[0.18em] text-primary">Included</span>
              <h2 className="mt-5 font-heading text-4xl">{FREE_PLAN.name}</h2>
              <p className="mt-2 text-muted-foreground">{FREE_PLAN.monthlyCredits} credits / month</p>
              <p className="mt-6 font-heading text-5xl tracking-tight">
                $0
                <span className="ml-2 text-lg font-sans text-muted-foreground">to start</span>
              </p>
              <Link className={`${buttonVariants({ size: "xl", className: "mt-8 w-full" })}`} href="/register">
                Create a free account
              </Link>
              <p className="mt-3 text-center text-xs text-muted-foreground">No card. Buy a pack later from Billing.</p>
            </article>

            <div className="rounded-3xl bg-card/80 p-6 ring-1 ring-foreground/10 sm:p-8">
              <h3 className="font-heading text-2xl">What you get on day one</h3>
              <ul className="mt-6 grid gap-3 sm:grid-cols-2">
                {included.map((item) => (
                  <li key={item} className="flex items-start gap-3 text-sm">
                    <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-primary/12 text-primary">
                      <Check className="size-3.5" />
                    </span>
                    {item}
                  </li>
                ))}
              </ul>
            </div>
          </div>

          <section className="mt-14 space-y-6">
            <div>
              <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">Credit packs</p>
              <h2 className="mt-2 font-heading text-3xl tracking-tight">Starter, Plus, and Studio</h2>
              <p className="mt-2 max-w-2xl text-muted-foreground">
                One-time purchases that add credits to the same Free account. PayPal captures USD immediately. Bank
                transfers in IDR wait for administrator confirmation.
              </p>
            </div>
            <CreditPackGrid />
          </section>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
