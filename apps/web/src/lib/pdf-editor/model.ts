import type { Annotation, Box, EditorPage, ImageAnnotation, InkAnnotation } from "./types";

export function createPages(pageCount: number): EditorPage[] {
  return Array.from({ length: pageCount }, (_, sourceIndex) => ({
    sourceIndex,
    rotation: 0,
    annotations: [],
  }));
}

export function clonePages(pages: EditorPage[]): EditorPage[] {
  return structuredClone(pages);
}

export function newAnnotationId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return `anno-${Date.now()}-${Math.round(Math.random() * 1e9)}`;
}

export function normalizeBox(x0: number, y0: number, x1: number, y1: number): Box {
  return {
    x: Math.min(x0, x1),
    y: Math.min(y0, y1),
    width: Math.abs(x1 - x0),
    height: Math.abs(y1 - y0),
  };
}

export function boxContains(box: Box, x: number, y: number): boolean {
  return x >= box.x && y >= box.y && x <= box.x + box.width && y <= box.y + box.height;
}

function distanceToSegment(px: number, py: number, ax: number, ay: number, bx: number, by: number): number {
  const dx = bx - ax;
  const dy = by - ay;
  const length = dx * dx + dy * dy;
  if (length === 0) return Math.hypot(px - ax, py - ay);
  const t = Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length));
  return Math.hypot(px - (ax + t * dx), py - (ay + t * dy));
}

export function annotationContains(annotation: Annotation, x: number, y: number): boolean {
  if (annotation.type === "ink") {
    const threshold = Math.max(6, annotation.strokeWidth * 2);
    for (let i = 1; i < annotation.points.length; i += 1) {
      const prev = annotation.points[i - 1];
      const next = annotation.points[i];
      if (distanceToSegment(x, y, prev.x, prev.y, next.x, next.y) <= threshold) return true;
    }
    return false;
  }
  return boxContains(annotation, x, y);
}

export function hitTest(annotations: Annotation[], x: number, y: number): Annotation | null {
  for (let i = annotations.length - 1; i >= 0; i -= 1) {
    if (annotationContains(annotations[i], x, y)) return annotations[i];
  }
  return null;
}

export function moveAnnotation(annotation: Annotation, dx: number, dy: number): Annotation {
  if (annotation.type === "ink") {
    return {
      ...annotation,
      points: annotation.points.map((point) => ({ x: point.x + dx, y: point.y + dy })),
    };
  }
  return { ...annotation, x: annotation.x + dx, y: annotation.y + dy };
}

export function replaceAnnotation(pages: EditorPage[], pageIndex: number, annotation: Annotation): EditorPage[] {
  return pages.map((page, index) => {
    if (index !== pageIndex) return page;
    const existing = page.annotations.findIndex((item) => item.id === annotation.id);
    const annotations = existing === -1 ? [...page.annotations, annotation] : page.annotations.map((item) => (item.id === annotation.id ? annotation : item));
    return { ...page, annotations };
  });
}

export function removeAnnotation(pages: EditorPage[], pageIndex: number, id: string): EditorPage[] {
  return pages.map((page, index) =>
    index === pageIndex ? { ...page, annotations: page.annotations.filter((item) => item.id !== id) } : page,
  );
}

export function rotatePage(pages: EditorPage[], pageIndex: number, delta: 90 | -90): EditorPage[] {
  return pages.map((page, index) => {
    if (index !== pageIndex) return page;
    const next = ((page.rotation + delta + 360) % 360) as EditorPage["rotation"];
    return { ...page, rotation: next };
  });
}

export function removePageAt(pages: EditorPage[], pageIndex: number): EditorPage[] {
  if (pages.length <= 1) return pages;
  return pages.filter((_, index) => index !== pageIndex);
}

export function movePage(pages: EditorPage[], from: number, to: number): EditorPage[] {
  if (from === to || from < 0 || to < 0 || from >= pages.length || to >= pages.length) return pages;
  const next = pages.slice();
  const [page] = next.splice(from, 1);
  next.splice(to, 0, page);
  return next;
}

export function isInk(annotation: Annotation): annotation is InkAnnotation {
  return annotation.type === "ink";
}

export function isImage(annotation: Annotation): annotation is ImageAnnotation {
  return annotation.type === "image";
}

export function hasEdits(pages: EditorPage[]): boolean {
  return pages.some((page, index) => page.sourceIndex !== index || page.rotation !== 0 || page.annotations.length > 0);
}
