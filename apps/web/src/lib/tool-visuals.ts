import { createElement } from "react";
import type { LucideIcon } from "lucide-react";
import {
  Combine,
  Scissors,
  FileStack,
  ListOrdered,
  RotateCw,
  Trash2,
  Minimize2,
  Lock,
  Unlock,
  FileText,
  Images,
  ImageDown,
  FileOutput,
  Table2,
  FileInput,
  ScanText,
  Sparkles,
  MessageSquareText,
  Braces,
  PencilLine,
  RefreshCw,
  Brain,
} from "lucide-react";
import type { ToolDefinition } from "@/lib/tools";

export const TOOL_ICONS: Record<string, LucideIcon> = {
  merge: Combine,
  split: Scissors,
  extract: FileStack,
  reorder: ListOrdered,
  rotate: RotateCw,
  delete_pages: Trash2,
  compress: Minimize2,
  protect: Lock,
  unlock: Unlock,
  extract_text: FileText,
  images_to_pdf: Images,
  pdf_to_images: ImageDown,
  pdf_to_docx: FileOutput,
  pdf_to_xlsx: Table2,
  docx_to_pdf: FileInput,
  ocr: ScanText,
  summarize: Sparkles,
  ask: MessageSquareText,
  extract_structured: Braces,
};

export const TOOL_GROUP_META: Record<
  ToolDefinition["group"],
  { title: string; description: string; icon: LucideIcon }
> = {
  edit: {
    title: "Edit PDFs",
    description: "Merge, split, rotate, protect, and tidy pages without leaving the original behind.",
    icon: PencilLine,
  },
  convert: {
    title: "Convert",
    description: "Move between PDF, images, Word, and Excel with content-aware engines.",
    icon: RefreshCw,
  },
  ai: {
    title: "AI and OCR",
    description: "Read scans, summarize with citations, and ask questions against extracted text.",
    icon: Brain,
  },
};

export function ToolIcon({ slug, className }: { slug: string; className?: string }) {
  return createElement(TOOL_ICONS[slug] ?? FileText, { className });
}

export function GroupIcon({
  group,
  className,
}: {
  group: ToolDefinition["group"];
  className?: string;
}) {
  return createElement(TOOL_GROUP_META[group].icon, { className });
}

export function labelForOperation(operation: string): string {
  const names: Record<string, string> = {
    merge: "Merge PDFs",
    split: "Split PDF",
    extract: "Extract pages",
    reorder: "Reorder pages",
    rotate: "Rotate pages",
    delete_pages: "Delete pages",
    compress: "Compress PDF",
    protect: "Protect PDF",
    unlock: "Unlock PDF",
    extract_text: "Extract text",
    images_to_pdf: "Images to PDF",
    pdf_to_images: "PDF to images",
    pdf_to_docx: "PDF to Word",
    pdf_to_xlsx: "PDF to Excel",
    docx_to_pdf: "Word to PDF",
    ocr: "OCR",
    summarize: "Summarize",
    ask: "Ask a PDF",
    extract_structured: "Extract data",
  };
  return names[operation] ?? operation.replaceAll("_", " ");
}
