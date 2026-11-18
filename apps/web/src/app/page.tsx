import Link from "next/link";
import {
  ArrowRight,
  Check,
  Clock3,
  FileLock2,
  Layers3,
  ShieldCheck,
  Sparkles,
  Upload,
  Workflow,
} from "lucide-react";
import { HeroPreview } from "@/components/hero-preview";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { ToolCard } from "@/components/tool-card";
import { buttonVariants } from "@/components/ui/button";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { CreditPackGrid } from "@/components/credit-pack-grid";
import { FREE_PLAN, creditPackNames } from "@/lib/credit-packs";
import { TOOLS } from "@/lib/tools";

const stats = [
  { value: "19", label: "working PDF tools" },
  { value: String(FREE_PLAN.monthlyCredits), label: "credits every month" },
  { value: "3", label: "credit packs to buy" },
];

const steps = [
  {
    icon: Upload,
    title: "Drop a real file",
    body: "Contents are inspected, not just the extension. Encrypted PDFs stay locked until you provide the password you are allowed to use.",
  },
  {
    icon: Workflow,
    title: "Run a background job",
    body: "Merge, convert, OCR, or ask a question. The browser is not held hostage while the engine works.",
  },
  {
    icon: Sparkles,
    title: "Download or keep asking",
    body: "Results land in your account. AI answers cite pages from extracted text instead of inventing a gallery of buttons.",
  },
];

const pillars = [
  {
    icon: Layers3,
    title: "Actual PDF engines",
    body: "Merge, split, compress, protect, convert, and OCR run on the server. If an engine is missing, the product says so.",
  },
  {
    icon: ShieldCheck,
    title: "Your files stay yours",
    body: "Uploads are isolated per account, stored off the web process, and expire on a retention schedule.",
  },
  {
    icon: FileLock2,
    title: "AI stays optional",
    body: "Core tools never need a model key. Live providers stay off until an operator enables them.",
  },
  {
    icon: Clock3,
    title: "Credits that make sense",
    body: `Every account starts on Free with ${FREE_PLAN.monthlyCredits} credits a month. Buy ${creditPackNames()} packs when you need more — usage is an integer ledger, not a surprise invoice.`,
  },
];

const faqs = [
  {
    q: "Do I need a credit card?",
    a: `No. Create an account and you are on Free with ${FREE_PLAN.monthlyCredits} credits each month.`,
  },
  {
    q: "Are the tools real or just UI?",
    a: "Each tool submits a processing job. Files are validated by content, jobs report progress, and you download the result.",
  },
  {
    q: "What happens to my documents?",
    a: "They live in your account on object storage and expire automatically. Document bytes are not sent to an external AI vendor unless a live provider is enabled.",
  },
  {
    q: "How do I buy more credits?",
    a: `Stay on Free. Buy a ${creditPackNames()} pack from Billing with PayPal in USD or bank transfer in IDR. Credits are added after PayPal capture or after an administrator confirms the transfer.`,
  },
];

export default function HomePage() {
  return (
    <>
      <SiteHeader />
      <main className="relative isolate overflow-hidden">
        <div className="bg-mesh pointer-events-none absolute inset-0 -z-20" />
        <div className="bg-grid pointer-events-none absolute inset-x-0 top-0 -z-10 h-[42rem]" />

        <section className="mx-auto grid w-full max-w-6xl items-center gap-12 px-4 pt-12 pb-16 lg:grid-cols-[1.05fr_0.95fr] lg:pt-20 lg:pb-24">
          <div>
            <p className="animate-fade-up inline-flex items-center gap-2 rounded-full border bg-card/80 px-3 py-1 text-sm text-primary shadow-sm">
              <span className="size-1.5 rounded-full bg-primary" />
              Free · {FREE_PLAN.monthlyCredits} credits / month · {creditPackNames()} packs
            </p>
            <h1 className="animate-fade-up anim-delay-100 mt-5 max-w-2xl font-heading text-4xl leading-[1.08] tracking-tight text-balance sm:text-5xl lg:text-6xl">
              Finish PDF work that other tools only preview.
            </h1>
            <p className="animate-fade-up anim-delay-200 mt-5 max-w-xl text-lg text-pretty text-muted-foreground">
              Merge, repair, convert, protect, and question documents with real server-side processing. Start free, keep
              your files in your account, and make AI a cited extra — not the whole product.
            </p>
            <div className="animate-fade-up anim-delay-300 mt-8 flex flex-wrap gap-3">
              <Link className={buttonVariants({ size: "xl" })} href="/register">
                Start free
                <ArrowRight />
              </Link>
              <Link className={buttonVariants({ size: "xl", variant: "secondary" })} href="/app/editor">
                Edit a PDF in the browser
              </Link>
            </div>
            <ul className="animate-fade-up anim-delay-400 mt-8 grid gap-2 text-sm text-muted-foreground sm:grid-cols-2">
              {["In-browser visual PDF editor", "Background jobs with downloads", "Per-user file isolation", "Cited AI on extracted text"].map(
                (item) => (
                  <li key={item} className="flex items-center gap-2">
                    <Check className="size-4 text-primary" />
                    {item}
                  </li>
                ),
              )}
            </ul>
          </div>
          <div className="animate-fade-up anim-delay-200">
            <HeroPreview />
          </div>
        </section>

        <section className="border-y bg-card/60">
          <div className="mx-auto grid w-full max-w-6xl gap-6 px-4 py-8 sm:grid-cols-3">
            {stats.map((stat) => (
              <div key={stat.label} className="text-center sm:text-left">
                <p className="font-heading text-4xl tracking-tight">{stat.value}</p>
                <p className="mt-1 text-sm text-muted-foreground">{stat.label}</p>
              </div>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="mx-auto w-full max-w-6xl px-4 py-20">
          <div className="max-w-2xl">
            <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">How it works</p>
            <h2 className="mt-2 font-heading text-3xl tracking-tight md:text-4xl">From drop to download in three honest steps.</h2>
          </div>
          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {steps.map((step, index) => (
              <Card key={step.title} className="h-full">
                <CardHeader className="gap-3">
                  <div className="flex items-center justify-between">
                    <span className="flex size-11 items-center justify-center rounded-2xl bg-primary/10 text-primary">
                      <step.icon className="size-5" />
                    </span>
                    <span className="font-heading text-2xl text-muted-foreground/50">0{index + 1}</span>
                  </div>
                  <CardTitle className="text-xl">{step.title}</CardTitle>
                  <CardDescription className="text-pretty">{step.body}</CardDescription>
                </CardHeader>
              </Card>
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-6xl px-4 pb-8">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
            <div>
              <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">Toolbox</p>
              <h2 className="mt-2 font-heading text-3xl tracking-tight md:text-4xl">Pick a job. Get a file back.</h2>
            </div>
            <Link className={buttonVariants({ variant: "secondary" })} href="/tools">
              View all tools
              <ArrowRight />
            </Link>
          </div>
          <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {TOOLS.slice(0, 9).map((tool) => (
              <ToolCard key={tool.slug} tool={tool} />
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-6xl px-4 py-20">
          <div className="max-w-2xl">
            <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">Why people stay</p>
            <h2 className="mt-2 font-heading text-3xl tracking-tight md:text-4xl">Built like a workshop, not a landing-page demo.</h2>
          </div>
          <div className="mt-10 grid gap-4 md:grid-cols-2">
            {pillars.map((pillar) => (
              <Card key={pillar.title}>
                <CardHeader className="flex flex-row items-start gap-4">
                  <span className="flex size-11 shrink-0 items-center justify-center rounded-2xl bg-accent/50 text-accent-foreground">
                    <pillar.icon className="size-5" />
                  </span>
                  <div>
                    <CardTitle className="text-xl">{pillar.title}</CardTitle>
                    <CardDescription className="mt-2 text-pretty">{pillar.body}</CardDescription>
                  </div>
                </CardHeader>
              </Card>
            ))}
          </div>
        </section>

        <section className="mx-auto w-full max-w-6xl px-4 pb-8">
          <div className="overflow-hidden rounded-3xl bg-primary px-6 py-10 text-primary-foreground shadow-glow sm:px-10 lg:flex lg:items-center lg:justify-between lg:gap-10">
            <div className="max-w-xl">
              <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary-foreground/70">Free, then credit packs</p>
              <h2 className="mt-2 font-heading text-3xl tracking-tight md:text-4xl">
                {FREE_PLAN.monthlyCredits} credits to start. {creditPackNames()} when you need more.
              </h2>
              <p className="mt-3 text-primary-foreground/80">
                Every account stays on Free. Buy extra credits from Billing with PayPal in USD or bank transfer in IDR —
                the same PDF tools, conversion, OCR, and assistant.
              </p>
            </div>
            <div className="mt-6 flex flex-wrap gap-3 lg:mt-0">
              <Link className={buttonVariants({ size: "xl", className: "bg-card text-foreground hover:bg-card/90" })} href="/register">
                Create a free account
              </Link>
              <Link className={buttonVariants({ size: "xl", variant: "outline", className: "border-primary-foreground/30 bg-transparent text-primary-foreground hover:bg-primary-foreground/10" })} href="/pricing">
                See credit packs
              </Link>
            </div>
          </div>
          <div className="mt-8">
            <CreditPackGrid />
          </div>
        </section>

        <section className="mx-auto w-full max-w-6xl px-4 py-20">
          <div className="max-w-2xl">
            <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">FAQ</p>
            <h2 className="mt-2 font-heading text-3xl tracking-tight md:text-4xl">Straight answers before you sign up.</h2>
          </div>
          <div className="mt-8 grid gap-4 md:grid-cols-2">
            {faqs.map((item) => (
              <div key={item.q} className="rounded-2xl bg-card p-5 ring-1 ring-foreground/10">
                <h3 className="font-medium">{item.q}</h3>
                <p className="mt-2 text-sm text-pretty text-muted-foreground">{item.a}</p>
              </div>
            ))}
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
