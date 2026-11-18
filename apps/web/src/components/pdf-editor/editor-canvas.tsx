"use client";

import { useEffect, useRef, useState } from "react";
import type { PDFDocumentProxy, RenderTask } from "pdfjs-dist";
import { hitTest, moveAnnotation, newAnnotationId, normalizeBox, replaceAnnotation } from "@/lib/pdf-editor/model";
import { boxToViewport, eventToPdf, inkToSvg } from "@/lib/pdf-editor/viewport";
import type { Annotation, EditorPage, EditorTool, ImageAnnotation, InkAnnotation, TextAnnotation } from "@/lib/pdf-editor/types";

type ViewportLike = {
  width: number;
  height: number;
  convertToViewportPoint: (x: number, y: number) => number[];
  convertToPdfPoint: (x: number, y: number) => number[];
};

type Props = {
  pdf: PDFDocumentProxy;
  pages: EditorPage[];
  pageIndex: number;
  zoom: number;
  tool: EditorTool;
  color: string;
  fontSize: number;
  strokeWidth: number;
  selectedId: string | null;
  pendingImage: { dataUrl: string; width: number; height: number } | null;
  onSelect: (id: string | null) => void;
  onGestureStart: () => void;
  onChange: (pages: EditorPage[]) => void;
  onConsumeImage: () => void;
};

export function EditorCanvas({
  pdf,
  pages,
  pageIndex,
  zoom,
  tool,
  color,
  fontSize,
  strokeWidth,
  selectedId,
  pendingImage,
  onSelect,
  onGestureStart,
  onChange,
  onConsumeImage,
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [viewport, setViewport] = useState<ViewportLike | null>(null);
  const [draft, setDraft] = useState<Annotation | null>(null);
  const originRef = useRef<{ x: number; y: number } | null>(null);
  const dragRef = useRef<{ id: string; lastX: number; lastY: number } | null>(null);
  const page = pages[pageIndex];

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !page) return;
    let cancelled = false;
    let task: RenderTask | null = null;
    (async () => {
      const pdfPage = await pdf.getPage(page.sourceIndex + 1);
      if (cancelled) return;
      const nextViewport = pdfPage.getViewport({ scale: zoom, rotation: page.rotation });
      canvas.width = nextViewport.width;
      canvas.height = nextViewport.height;
      const ctx = canvas.getContext("2d");
      if (!ctx) return;
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      task = pdfPage.render({ canvasContext: ctx, viewport: nextViewport });
      try {
        await task.promise;
      } catch {
        /* cancelled */
      }
      if (!cancelled) setViewport(nextViewport);
    })();
    return () => {
      cancelled = true;
      task?.cancel();
    };
  }, [pdf, page, zoom]);

  if (!page) return null;

  function pointerPdf(event: React.PointerEvent) {
    const canvas = canvasRef.current;
    if (!canvas || !viewport) return null;
    return eventToPdf(viewport, canvas, event);
  }

  function onPointerDown(event: React.PointerEvent<SVGSVGElement>) {
    if (!viewport) return;
    const point = pointerPdf(event);
    if (!point) return;
    event.currentTarget.setPointerCapture(event.pointerId);

    if (pendingImage) {
      const ratio = pendingImage.height / pendingImage.width || 0.6;
      const width = 160;
      const annotation: ImageAnnotation = {
        id: newAnnotationId(),
        type: "image",
        x: point.x,
        y: point.y - width * ratio,
        width,
        height: width * ratio,
        dataUrl: pendingImage.dataUrl,
      };
      onGestureStart();
      onChange(replaceAnnotation(pages, pageIndex, annotation));
      onSelect(annotation.id);
      onConsumeImage();
      return;
    }

    const hit = hitTest(page.annotations, point.x, point.y);
    if (tool === "select") {
      onSelect(hit?.id ?? null);
      if (hit) {
        onGestureStart();
        dragRef.current = { id: hit.id, lastX: point.x, lastY: point.y };
      }
      return;
    }

    if (tool === "text") {
      const box = normalizeBox(point.x, point.y, point.x + 160, point.y + fontSize + 8);
      const annotation: TextAnnotation = {
        id: newAnnotationId(),
        type: "text",
        ...box,
        text: "Text",
        fontSize,
        color,
      };
      onGestureStart();
      onChange(replaceAnnotation(pages, pageIndex, annotation));
      onSelect(annotation.id);
      return;
    }

    onGestureStart();
    originRef.current = point;
    if (tool === "draw") {
      const annotation: InkAnnotation = {
        id: newAnnotationId(),
        type: "ink",
        points: [point],
        color,
        strokeWidth,
      };
      setDraft(annotation);
      onSelect(annotation.id);
      return;
    }

    if (tool === "highlight" || tool === "cover") {
      setDraft({
        id: newAnnotationId(),
        type: tool,
        x: point.x,
        y: point.y,
        width: 0,
        height: 0,
        color: tool === "highlight" ? "#facc15" : color,
      });
    }
  }

  function onPointerMove(event: React.PointerEvent<SVGSVGElement>) {
    const point = pointerPdf(event);
    if (!point) return;
    if (draft?.type === "ink") {
      setDraft({ ...draft, points: [...draft.points, point] });
      return;
    }
    if (draft && (draft.type === "highlight" || draft.type === "cover") && originRef.current) {
      setDraft({ ...draft, ...normalizeBox(originRef.current.x, originRef.current.y, point.x, point.y) });
      return;
    }
    const drag = dragRef.current;
    if (drag && tool === "select") {
      const current = page.annotations.find((item) => item.id === drag.id);
      if (!current) return;
      const moved = moveAnnotation(current, point.x - drag.lastX, point.y - drag.lastY);
      dragRef.current = { ...drag, lastX: point.x, lastY: point.y };
      onChange(replaceAnnotation(pages, pageIndex, moved));
    }
  }

  function onPointerUp() {
    if (draft) {
      const tooSmall =
        draft.type === "ink" ? draft.points.length < 2 : !("width" in draft) || (draft.width < 3 && draft.height < 3);
      if (!tooSmall) onChange(replaceAnnotation(pages, pageIndex, draft));
      setDraft(null);
    }
    originRef.current = null;
    dragRef.current = null;
  }

  const marks = draft ? [...page.annotations.filter((item) => item.id !== draft.id), draft] : page.annotations;
  const width = viewport?.width ?? 1;
  const height = viewport?.height ?? 1;

  return (
    <div className="relative mx-auto max-w-full shadow-xl" style={{ width, height }}>
      <canvas ref={canvasRef} className="block h-auto w-full bg-white" />
      {viewport && (
        <svg
          className="absolute inset-0 h-full w-full touch-none"
          viewBox={`0 0 ${width} ${height}`}
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={onPointerUp}
          onPointerCancel={onPointerUp}
        >
          {marks.map((annotation) => (
            <AnnotationMark
              key={annotation.id}
              annotation={annotation}
              viewport={viewport}
              selected={annotation.id === selectedId}
            />
          ))}
        </svg>
      )}
    </div>
  );
}

function AnnotationMark({
  annotation,
  viewport,
  selected,
}: {
  annotation: Annotation;
  viewport: ViewportLike;
  selected: boolean;
}) {
  const stroke = selected ? "#0f766e" : "transparent";
  if (annotation.type === "ink") {
    return (
      <path
        d={inkToSvg(viewport, annotation.points)}
        fill="none"
        stroke={annotation.color}
        strokeWidth={annotation.strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    );
  }
  const box = boxToViewport(viewport, annotation);
  if (annotation.type === "image") {
    return (
      <image
        href={annotation.dataUrl}
        x={box.x}
        y={box.y}
        width={box.width}
        height={box.height}
        preserveAspectRatio="none"
        stroke={stroke}
      />
    );
  }
  if (annotation.type === "text") {
    return (
      <g>
        <rect
          x={box.x}
          y={box.y}
          width={box.width}
          height={box.height}
          fill="rgba(15,118,110,0.06)"
          stroke={stroke}
          strokeDasharray={selected ? "4 3" : undefined}
        />
        <text
          x={box.x + 4}
          y={box.y + Math.min(box.height - 2, annotation.fontSize)}
          fill={annotation.color}
          fontSize={Math.min(annotation.fontSize, Math.max(10, box.height - 2))}
          fontFamily="Helvetica, ui-sans-serif, system-ui"
        >
          {annotation.text || "Text"}
        </text>
      </g>
    );
  }
  return (
    <rect
      x={box.x}
      y={box.y}
      width={Math.max(box.width, 1)}
      height={Math.max(box.height, 1)}
      fill={annotation.color}
      opacity={annotation.type === "highlight" ? 0.38 : 1}
      stroke={stroke}
      strokeWidth={selected ? 2 : 0}
    />
  );
}
