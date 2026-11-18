"use client";

import { useEffect, useRef } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import { cn } from "cn";
import type { EditorPage } from "@/lib/pdf-editor/types";

type Props = {
  pdf: PDFDocumentProxy;
  pages: EditorPage[];
  current: number;
  onSelect: (index: number) => void;
  onMove: (from: number, to: number) => void;
};

export function EditorThumbs({ pdf, pages, current, onSelect, onMove }: Props) {
  return (
    <div className="flex gap-2 overflow-x-auto p-3 md:h-full md:flex-col md:overflow-y-auto">
      {pages.map((page, index) => (
        <Thumb
          key={`${page.sourceIndex}-${index}-${page.rotation}`}
          pdf={pdf}
          page={page}
          index={index}
          active={index === current}
          onSelect={() => onSelect(index)}
          onMove={onMove}
        />
      ))}
    </div>
  );
}

function Thumb({
  pdf,
  page,
  index,
  active,
  onSelect,
  onMove,
}: {
  pdf: PDFDocumentProxy;
  page: EditorPage;
  index: number;
  active: boolean;
  onSelect: () => void;
  onMove: (from: number, to: number) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    let cancelled = false;
    let task: RenderTask | null = null;
    (async () => {
      const pdfPage = await pdf.getPage(page.sourceIndex + 1);
      if (cancelled) return;
      const viewport = pdfPage.getViewport({ scale: 0.18, rotation: page.rotation });
      canvas.width = viewport.width;
      canvas.height = viewport.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      task = pdfPage.render({ canvasContext: ctx, viewport });
      try {
        await task.promise;
      } catch {
        /* cancelled */
      }
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [pdf, page.sourceIndex, page.rotation]);

  return (
    <button
      type="button"
      draggable
      onClick={onSelect}
      onDragStart={(event) => {
        event.dataTransfer.setData("text/page-index", String(index));
        event.dataTransfer.effectAllowed = "move";
      }}
      onDragOver={(event) => event.preventDefault()}
      onDrop={(event) => {
        event.preventDefault();
        const from = Number(event.dataTransfer.getData("text/page-index"));
        if (Number.isInteger(from)) onMove(from, index);
      }}
      className={cn(
        "shrink-0 rounded-xl bg-white p-1 ring-1 transition",
        active ? "ring-2 ring-primary" : "ring-foreground/10 hover:ring-primary/40",
      )}
    >
      <canvas ref={canvasRef} className="block h-24 w-auto md:h-auto md:w-28" />
      <span className="mt-1 block text-center text-[11px] text-muted-foreground">{index + 1}</span>
    </button>
  );
}
