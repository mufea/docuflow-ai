"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PdfWorkspace } from "@/components/pdf-workspace";
import { toolBySlug } from "@/lib/tools";

function WorkspaceBody() {
  const params = useSearchParams();
  const requested = params.get("tool") || "merge";
  const initialTool = toolBySlug(requested)?.slug ?? "merge";
  return <PdfWorkspace key={initialTool} initialTool={initialTool} />;
}

export default function WorkspacePage() {
  return (
    <Suspense fallback={<p className="text-muted-foreground">Loading workspace…</p>}>
      <WorkspaceBody />
    </Suspense>
  );
}
