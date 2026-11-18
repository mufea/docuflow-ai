import type { ReactNode } from "react";
import { Check } from "lucide-react";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";

const benefits = [
  "50 monthly credits on Free, then Starter, Plus, or Studio packs",
  "Real merge, convert, OCR, and cited AI tools",
  "Files isolated per account and auto-expired",
  "No card required to start",
];

export function AuthShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
}) {
  return (
    <>
      <SiteHeader />
      <main className="relative isolate flex-1 overflow-hidden">
        <div className="bg-mesh pointer-events-none absolute inset-0 -z-10" />
        <div className="mx-auto grid w-full max-w-6xl items-center gap-10 px-4 py-12 lg:grid-cols-[1fr_26rem] lg:py-20">
          <div className="hidden max-w-lg lg:block">
            <p className="text-sm font-medium uppercase tracking-[0.18em] text-primary">Start in a minute</p>
            <h2 className="mt-3 font-heading text-4xl leading-tight">A workspace for documents you actually need to finish.</h2>
            <p className="mt-4 text-muted-foreground">
              Create a free account, drop a file, and run a real processing job. Monthly credits refresh; buy a pack
              when you need more.
            </p>
            <ul className="mt-8 space-y-3">
              {benefits.map((item) => (
                <li key={item} className="flex items-start gap-3 text-sm">
                  <span className="mt-0.5 flex size-5 items-center justify-center rounded-full bg-primary/12 text-primary">
                    <Check className="size-3.5" />
                  </span>
                  {item}
                </li>
              ))}
            </ul>
          </div>
          <div className="mx-auto w-full max-w-md">
            <div className="rounded-3xl bg-card p-6 text-card-foreground shadow-glow ring-1 ring-foreground/10 sm:p-8">
              <h1 className="font-heading text-3xl tracking-tight">{title}</h1>
              {subtitle && <div className="mt-2 text-sm text-muted-foreground">{subtitle}</div>}
              <div className="mt-6">{children}</div>
            </div>
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
