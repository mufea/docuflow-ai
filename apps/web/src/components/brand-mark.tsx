import Link from "next/link";
import { Layers } from "lucide-react";
import { cn } from "cn";

export function BrandMark({ className }: { className?: string }) {
  return (
    <Link href="/" className={cn("group flex items-center gap-2.5", className)}>
      <span className="relative flex size-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm transition group-hover:scale-105 group-hover:shadow-glow">
        <Layers className="size-4" />
      </span>
      <span className="font-heading text-xl leading-none tracking-tight">
        DocuFlow <span className="text-primary">AI</span>
      </span>
    </Link>
  );
}
