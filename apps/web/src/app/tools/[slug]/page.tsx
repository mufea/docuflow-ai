import Link from "next/link";
import { notFound } from "next/navigation";
import { SiteHeader } from "@/components/site-header";
import { SiteFooter } from "@/components/site-footer";
import { ToolWorkspace } from "@/components/tool-workspace";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { TOOL_GROUP_META, ToolIcon } from "@/lib/tool-visuals";
import { toolBySlug } from "@/lib/tools";

export default async function ToolPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const tool = toolBySlug(slug);
  if (!tool) notFound();
  const group = TOOL_GROUP_META[tool.group];

  return (
    <>
      <SiteHeader />
      <main className="relative isolate mx-auto w-full max-w-6xl flex-1 px-4 py-10">
        <div className="bg-mesh pointer-events-none absolute inset-x-0 top-0 -z-10 h-64 opacity-80" />
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
          <span className="flex size-14 items-center justify-center rounded-2xl bg-primary/10 text-primary">
            <ToolIcon slug={tool.slug} className="size-7" />
          </span>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary">{group.title}</Badge>
              <Badge variant="outline">Sign in required to run</Badge>
            </div>
            <h1 className="mt-3 font-heading text-4xl tracking-tight">{tool.name}</h1>
            <p className="mt-2 max-w-2xl text-muted-foreground">{tool.description}</p>
            <Link className={`${buttonVariants({ variant: "secondary", className: "mt-4" })}`} href={`/app/workspace?tool=${tool.slug}`}>
              Open in PDF workspace
            </Link>
          </div>
        </div>
        <div className="mt-8">
          <ToolWorkspace tool={tool} />
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
