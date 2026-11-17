import { CheckCircle2, FileText, Sparkles } from "lucide-react";

export function HeroPreview() {
  return (
    <div className="relative mx-auto w-full max-w-lg pb-2 sm:pb-6 lg:max-w-none">
      <div className="absolute -left-6 top-10 hidden size-24 rounded-3xl bg-accent/70 blur-2xl animate-float sm:block" />
      <div className="absolute -right-4 bottom-8 hidden size-28 rounded-full bg-primary/20 blur-2xl animate-float-delayed sm:block" />

      <div className="relative animate-float-delayed rounded-3xl border border-white/40 bg-card/80 p-3 shadow-glow ring-1 ring-foreground/10 backdrop-blur dark:border-white/5">
        <div className="flex items-center gap-2 px-3 py-2">
          <span className="size-2.5 rounded-full bg-destructive/70" />
          <span className="size-2.5 rounded-full bg-accent" />
          <span className="size-2.5 rounded-full bg-primary" />
          <span className="ml-3 text-xs text-muted-foreground">workspace · merge.pdf</span>
        </div>
        <div className="rounded-2xl bg-background/80 p-5">
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm font-medium">Drop files to process</p>
            <span className="rounded-full bg-primary/10 px-2.5 py-1 text-[11px] font-medium text-primary">1 credit</span>
          </div>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <PreviewFile name="contract.pdf" pages="12 pages" />
            <PreviewFile name="appendix.pdf" pages="4 pages" />
          </div>
          <div className="mt-5 h-2 overflow-hidden rounded-full bg-muted">
            <div className="h-full w-3/4 rounded-full bg-primary" />
          </div>
          <div className="mt-5 flex flex-wrap gap-2">
            {["Merge", "Protect", "OCR", "Ask"].map((chip) => (
              <span key={chip} className="rounded-full bg-secondary px-3 py-1 text-xs font-medium">
                {chip}
              </span>
            ))}
          </div>
          <div className="mt-5 flex items-start gap-3 rounded-2xl bg-primary/8 p-4">
            <Sparkles className="mt-0.5 size-4 text-primary" />
            <div>
              <p className="text-sm font-medium">Cited answer ready</p>
              <p className="mt-1 text-xs text-muted-foreground">
                The agreement renews on page 3. Original files stay in your account.
              </p>
            </div>
          </div>
        </div>
      </div>

      <div className="absolute -bottom-5 left-4 hidden animate-float items-center gap-2 rounded-2xl bg-card px-3 py-2 text-xs shadow-lg ring-1 ring-foreground/10 sm:left-8 sm:flex">
        <CheckCircle2 className="size-4 text-primary" />
        Job completed · download ready
      </div>
    </div>
  );
}

function PreviewFile({ name, pages }: { name: string; pages: string }) {
  return (
    <div className="flex items-center gap-3 rounded-2xl border bg-card px-3 py-3">
      <span className="flex size-9 items-center justify-center rounded-xl bg-primary/10 text-primary">
        <FileText className="size-4" />
      </span>
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{name}</p>
        <p className="text-xs text-muted-foreground">{pages}</p>
      </div>
    </div>
  );
}
