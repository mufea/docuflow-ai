"use client";

import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PdfEditor } from "@/components/pdf-editor/pdf-editor";

function EditorBody() {
  const params = useSearchParams();
  const doc = params.get("doc");
  return <PdfEditor key={doc || "new"} initialDocumentId={doc} />;
}

export default function EditorPage() {
  return (
    <Suspense fallback={<p className="p-6 text-muted-foreground">Loading editor…</p>}>
      <EditorBody />
    </Suspense>
  );
}
