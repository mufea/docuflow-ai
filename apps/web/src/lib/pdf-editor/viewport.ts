import type { Box } from "./types";

type Converter = {
  convertToViewportPoint: (x: number, y: number) => number[];
  convertToPdfPoint: (x: number, y: number) => number[];
};

export function boxToViewport(viewport: Converter, box: Box): Box {
  const a = viewport.convertToViewportPoint(box.x, box.y);
  const b = viewport.convertToViewportPoint(box.x + box.width, box.y + box.height);
  return {
    x: Math.min(a[0], b[0]),
    y: Math.min(a[1], b[1]),
    width: Math.abs(b[0] - a[0]),
    height: Math.abs(b[1] - a[1]),
  };
}

export function eventToPdf(
  viewport: Converter,
  canvas: HTMLCanvasElement,
  event: { clientX: number; clientY: number },
): { x: number; y: number } {
  const rect = canvas.getBoundingClientRect();
  const scaleX = canvas.width / rect.width;
  const scaleY = canvas.height / rect.height;
  const [x, y] = viewport.convertToPdfPoint((event.clientX - rect.left) * scaleX, (event.clientY - rect.top) * scaleY);
  return { x, y };
}

export function inkToSvg(viewport: Converter, points: { x: number; y: number }[]): string {
  return points
    .map((point, index) => {
      const [x, y] = viewport.convertToViewportPoint(point.x, point.y);
      return `${index === 0 ? "M" : "L"} ${x} ${y}`;
    })
    .join(" ");
}
