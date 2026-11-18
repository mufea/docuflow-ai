import { PageHeader } from "@/components/page-header";
import { SiteFooter } from "@/components/site-footer";
import { SiteHeader } from "@/components/site-header";
import { ToolCatalog } from "@/components/tool-catalog";

export default function ToolsPage() {
  return (
    <>
      <SiteHeader />
      <main className="relative isolate flex-1 overflow-hidden">
        <div className="bg-mesh pointer-events-none absolute inset-0 -z-10 opacity-70" />
        <div className="mx-auto w-full max-w-6xl px-4 py-12 lg:py-16">
          <PageHeader
            eyebrow="Toolbox"
            title="Every tile submits a real job."
            description="If an engine is missing on the server, the page says so instead of faking success. Sign in, drop a file, and download the result. Extra credits come from Starter, Plus, or Studio packs."
          />
          <div className="mt-10">
            <ToolCatalog />
          </div>
        </div>
      </main>
      <SiteFooter />
    </>
  );
}
