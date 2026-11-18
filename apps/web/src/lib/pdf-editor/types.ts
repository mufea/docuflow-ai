export type EditorTool = "select" | "text" | "highlight" | "draw" | "cover" | "image" | "signature";

export type Box = {
  x: number;
  y: number;
  width: number;
  height: number;
};

export type TextAnnotation = Box & {
  id: string;
  type: "text";
  text: string;
  fontSize: number;
  color: string;
};

export type ShapeAnnotation = Box & {
  id: string;
  type: "highlight" | "cover";
  color: string;
};

export type InkAnnotation = {
  id: string;
  type: "ink";
  points: { x: number; y: number }[];
  color: string;
  strokeWidth: number;
};

export type ImageAnnotation = Box & {
  id: string;
  type: "image";
  dataUrl: string;
};

export type Annotation = TextAnnotation | ShapeAnnotation | InkAnnotation | ImageAnnotation;

export type EditorPage = {
  sourceIndex: number;
  rotation: 0 | 90 | 180 | 270;
  annotations: Annotation[];
};

export const EDITOR_TOOLS: { id: EditorTool; label: string }[] = [
  { id: "select", label: "Select" },
  { id: "text", label: "Text" },
  { id: "highlight", label: "Highlight" },
  { id: "draw", label: "Draw" },
  { id: "cover", label: "Cover" },
  { id: "image", label: "Image" },
  { id: "signature", label: "Signature" },
];

export const EDITOR_COLORS = ["#111827", "#0f766e", "#1d4ed8", "#b45309", "#be123c", "#facc15", "#ffffff"];
