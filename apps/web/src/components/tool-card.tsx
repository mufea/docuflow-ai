import Link from "next/link";
import { ArrowUpRight } from "lucide-react";
import { Card, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ToolIcon } from "@/lib/tool-visuals";
import type { ToolDefinition } from "@/lib/tools";

export function ToolCard({ tool }: { tool: ToolDefinition }) {
  return (
    <Link href={tool.href} className="group block h-full focus-visible:outline-none">
      <Card className="h-full transition duration-300 group-hover:-translate-y-1 group-hover:shadow-lg group-hover:ring-primary/25 group-focus-visible:ring-2 group-focus-visible:ring-ring">
        <CardHeader className="gap-3">
          <span className="flex size-11 items-center justify-center rounded-2xl bg-primary/10 text-primary transition group-hover:bg-primary group-hover:text-primary-foreground">
            <ToolIcon slug={tool.slug} className="size-5" />
          </span>
          <div className="flex items-start justify-between gap-3">
            <CardTitle className="text-lg">{tool.name}</CardTitle>
            <ArrowUpRight className="mt-0.5 size-4 shrink-0 text-muted-foreground transition group-hover:text-primary" />
          </div>
          <CardDescription className="text-pretty">{tool.description}</CardDescription>
        </CardHeader>
      </Card>
    </Link>
  );
}
