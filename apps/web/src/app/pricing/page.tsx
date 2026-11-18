import Link from "next/link";
import { Check, Sparkles } from "lucide-react";
import { PageHeader } from "@/components/page-header";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { buttonVariants } from "@/components/ui/button";

const included = [
  "50 credits every month",
  "Files up to 10 MB and 25 pages",
  "Core PDF edit tools",
  "Conversion, OCR, and thumbnails",
  "Mock AI summaries, Q&A, and extraction with page citations",
  "Background jobs, downloads, and usage ledger",
  "Account isolation and automatic file expiry",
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
            title="Start free. Stay because the tools work."
            description="Every account is on the Free plan. There is no paid Pro or Business checkout — the workspace you try today is the product."
          />

          <div className="mt-12 grid items-start gap-6 lg:grid-cols-[minmax(0,28rem)_1fr]">
            <article className="relative overflow-hidden rounded-3xl bg-card p-6 shadow-glow ring-2 ring-primary/25 sm:p-8">
              <span className="inline-flex items-center gap-1.5 rounded-full bg-primary px-3 py-1 text-xs font-medium text-primary-foreground">
                <Sparkles className="size-3.5" />
                Current plan
              </span>
              <h2 className="mt-5 font-heading text-4xl">Free</h2>
              <p className="mt-2 text-muted-foreground">50 credits / month</p>
              <p className="mt-6 font-heading text-5xl tracking-tight">
                $0
                <span className="ml-2 text-lg font-sans text-muted-foreground">forever, for now</span>
              </p>
              <Link className={`${buttonVariants({ size: "xl", className: "mt-8 w-full" })}`} href="/register">
                Create a free account
              </Link>
              <p className="mt-3 text-center text-xs text-muted-foreground">No card. Verification email uses the configured adapter.</p>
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
              <div className="mt-8 rounded-2xl bg-muted/70 p-4 text-sm text-muted-foreground">
                Paid Pro and Business are not for sale yet. Need more credits? Signed-in accounts can top up with
                PayPal in USD or bank transfer in IDR from Billing. Bank account details come from the administrator
                panel.
              </div>
              <Link className={`${buttonVariants({ variant: "outline", className: "mt-4" })}`} href="/app/billing">
                Top up credits
              </Link>
            </div>
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
