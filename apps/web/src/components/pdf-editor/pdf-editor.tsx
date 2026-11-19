"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import Link from "next/link";
import { toast } from "sonner";
import {
  Download,
  Highlighter,
  FilePenLine,
  ImagePlus,
  MousePointer2,
  PenLine,
  Redo2,
  RotateCcw,
  RotateCw,
  Square,
  Trash2,
  Type,
  Undo2,
  UploadCloud,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import { EditorCanvas } from "@/components/pdf-editor/editor-canvas";
import { EditorThumbs } from "@/components/pdf-editor/editor-thumbs";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Docs, type DocumentRecord } from "@/lib/api";
import { bytesToBlob, formatByteSize, triggerBlobDownload } from "@/lib/download";
import { clonePages, createPages, hasEdits, movePage, removeAnnotation, removePageAt, replaceAnnotation, rotatePage } from "@/lib/pdf-editor/model";
import { exportEditedPdf } from "@/lib/pdf-editor/export-pdf";
import { editedPdfFilename } from "@/lib/pdf-editor/filenames";
import { loadPdfDocument } from "@/lib/pdf-editor/pdfjs";
import { EDITOR_COLORS, type EditorPage, type EditorTool } from "@/lib/pdf-editor/types";
import { cn } from "cn";
import type { PDFDocumentProxy } from "pdfjs-dist";

const TOOLS: { id: EditorTool; label: string; icon: typeof Type }[] = [
  { id: "select", label: "Select", icon: MousePointer2 },
  { id: "text", label: "Text", icon: Type },
  { id: "highlight", label: "Highlight", icon: Highlighter },
  { id: "draw", label: "Draw", icon: PenLine },
  { id: "cover", label: "Cover", icon: Square },
  { id: "image", label: "Image", icon: ImagePlus },
  { id: "signature", label: "Signature", icon: FilePenLine },
];

type Props = {
  initialDocumentId?: string | null;
};

export function PdfEditor({ initialDocumentId }: Props) {
  const [library, setLibrary] = useState<DocumentRecord[]>([]);
  const [filename, setFilename] = useState("document.pdf");
  const [bytes, setBytes] = useState<Uint8Array | null>(null);
  const [pdf, setPdf] = useState<PDFDocumentProxy | null>(null);
  const [pages, setPages] = useState<EditorPage[]>([]);
  const [pageIndex, setPageIndex] = useState(0);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tool, setTool] = useState<EditorTool>("select");
  const [color, setColor] = useState("#111827");
  const [fontSize, setFontSize] = useState(14);
  const [strokeWidth, setStrokeWidth] = useState(2.4);
  const [zoom, setZoom] = useState(1.15);
  const [history, setHistory] = useState<EditorPage[][]>([]);
  const [future, setFuture] = useState<EditorPage[][]>([]);
  const [busy, setBusy] = useState(false);
  const [opening, setOpening] = useState(false);
  const [pendingImage, setPendingImage] = useState<{ dataUrl: string; width: number; height: number } | null>(null);
  const [signatureOpen, setSignatureOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const imageRef = useRef<HTMLInputElement>(null);

  const current = pages[pageIndex];
  const selected = current?.annotations.find((item) => item.id === selectedId) ?? null;
  const dirty = useMemo(() => hasEdits(pages), [pages]);

  useEffect(() => {
    Docs.list()
      .then((rows) => setLibrary(rows.filter((row) => row.kind === "pdf" || row.content_type.includes("pdf"))))
      .catch(() => setLibrary([]));
  }, []);

  const openBytes = useCallback(async (nextBytes: Uint8Array, nextName: string) => {
    setOpening(true);
    try {
      const document = await loadPdfDocument(nextBytes);
      setBytes(nextBytes);
      setPdf(document);
      setFilename(nextName);
      setPages(createPages(document.numPages));
      setPageIndex(0);
      setSelectedId(null);
      setHistory([]);
      setFuture([]);
      setPendingImage(null);
      toast.success(`Opened ${nextName}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not open this PDF.");
    } finally {
      setOpening(false);
    }
  }, []);

  useEffect(() => {
    if (!initialDocumentId) return;
    let cancelled = false;
    (async () => {
      try {
        const meta = await Docs.get(initialDocumentId);
        const response = await fetch(Docs.downloadUrl(initialDocumentId, true), {
          credentials: "include",
          cache: "no-store",
        });
        if (!response.ok) throw new Error("Could not download that file.");
        const data = new Uint8Array(await response.arrayBuffer());
        if (!cancelled) await openBytes(data, meta.original_filename);
      } catch (error) {
        if (!cancelled) toast.error(error instanceof Error ? error.message : "Could not open that file.");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [initialDocumentId, openBytes]);

  const beginGesture = useCallback(() => {
    setHistory((currentHistory) => [...currentHistory.slice(-39), clonePages(pages)]);
    setFuture([]);
  }, [pages]);

  const undo = useCallback(() => {
    setHistory((currentHistory) => {
      if (currentHistory.length === 0) return currentHistory;
      const previous = currentHistory[currentHistory.length - 1];
      setPages((currentPages) => {
        setFuture((currentFuture) => [clonePages(currentPages), ...currentFuture]);
        return previous;
      });
      setSelectedId(null);
      return currentHistory.slice(0, -1);
    });
  }, []);

  const redo = useCallback(() => {
    setFuture((currentFuture) => {
      if (currentFuture.length === 0) return currentFuture;
      const [next, ...rest] = currentFuture;
      setPages((currentPages) => {
        setHistory((currentHistory) => [...currentHistory, clonePages(currentPages)]);
        return next;
      });
      setSelectedId(null);
      return rest;
    });
  }, []);

  async function onLocalFile(file: File | undefined) {
    if (!file) return;
    if (file.type && !file.type.includes("pdf") && !file.name.toLowerCase().endsWith(".pdf")) {
      toast.error("Choose a PDF file.");
      return;
    }
    await openBytes(new Uint8Array(await file.arrayBuffer()), file.name);
  }

  function pickTool(next: EditorTool) {
    setTool(next);
    if (next === "image") imageRef.current?.click();
    if (next === "signature") setSignatureOpen(true);
  }

  async function onImageFiles(list: FileList | null) {
    const file = list?.[0];
    if (!file) return;
    const dataUrl = await fileToDataUrl(file);
    const size = await imageSize(dataUrl);
    setPendingImage({ dataUrl, ...size });
    setTool("image");
    toast.message("Click the page to place the image.");
  }

  async function downloadEdited() {
    if (!bytes) return;
    setBusy(true);
    try {
      const out = await exportEditedPdf(bytes, pages);
      triggerBlobDownload(bytesToBlob(out, "application/pdf"), editedPdfFilename(filename));
      toast.success(`Saved ${editedPdfFilename(filename)}`);
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not build the edited PDF.");
    } finally {
      setBusy(false);
    }
  }

  async function saveToLibrary() {
    if (!bytes) return;
    setBusy(true);
    try {
      const out = await exportEditedPdf(bytes, pages);
      const file = new File([bytesToBlob(out, "application/pdf")], editedPdfFilename(filename), { type: "application/pdf" });
      await Docs.upload(file);
      toast.success("Edited PDF saved to your library.");
      window.dispatchEvent(new Event("docuflow:credits"));
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Could not save to your library.");
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      const meta = event.metaKey || event.ctrlKey;
      if (meta && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) redo();
        else undo();
      }
      if ((event.key === "Delete" || event.key === "Backspace") && selectedId && !(event.target instanceof HTMLInputElement) && !(event.target instanceof HTMLTextAreaElement)) {
        beginGesture();
        setPages(removeAnnotation(pages, pageIndex, selectedId));
        setSelectedId(null);
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [beginGesture, pages, pageIndex, selectedId, undo, redo]);

  if (!pdf || !bytes) {
    return (
      <Welcome
        library={library}
        opening={opening}
        fileRef={fileRef}
        onLocalFile={onLocalFile}
        onOpenLibrary={async (doc) => {
          const response = await fetch(Docs.downloadUrl(doc.id, true), {
            credentials: "include",
            cache: "no-store",
          });
          if (!response.ok) {
            toast.error("Could not open that file.");
            return;
          }
          await openBytes(new Uint8Array(await response.arrayBuffer()), doc.original_filename);
        }}
      />
    );
  }

  return (
    <div className="flex h-[calc(100dvh-4rem)] min-h-[32rem] flex-col bg-muted/40">
      <div className="flex flex-wrap items-center gap-2 border-b bg-card px-3 py-2">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium">{filename}</p>
          <p className="text-xs text-muted-foreground">
            {pages.length} page{pages.length === 1 ? "" : "s"}
            {dirty ? " · unsaved edits" : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {TOOLS.map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                title={item.label}
                onClick={() => pickTool(item.id)}
                className={cn(
                  "inline-flex h-9 items-center gap-1.5 rounded-xl px-2.5 text-sm",
                  tool === item.id ? "bg-primary text-primary-foreground" : "hover:bg-muted",
                )}
              >
                <Icon className="size-4" />
                <span className="hidden sm:inline">{item.label}</span>
              </button>
            );
          })}
        </div>
        <div className="flex items-center gap-1">
          <Button type="button" variant="ghost" size="icon" onClick={undo} disabled={history.length === 0} aria-label="Undo">
            <Undo2 />
          </Button>
          <Button type="button" variant="ghost" size="icon" onClick={redo} disabled={future.length === 0} aria-label="Redo">
            <Redo2 />
          </Button>
          <Button type="button" variant="ghost" size="icon" onClick={() => setZoom((value) => Math.max(0.55, Number((value - 0.15).toFixed(2))))} aria-label="Zoom out">
            <ZoomOut />
          </Button>
          <Button type="button" variant="ghost" size="icon" onClick={() => setZoom((value) => Math.min(2.4, Number((value + 0.15).toFixed(2))))} aria-label="Zoom in">
            <ZoomIn />
          </Button>
          <Button type="button" onClick={downloadEdited} disabled={busy}>
            {busy ? "Preparing…" : "Download"}
            <Download />
          </Button>
        </div>
      </div>

      <div className="grid min-h-0 flex-1 md:grid-cols-[9.5rem_minmax(0,1fr)_16rem]">
        <aside className="border-b bg-card md:border-r md:border-b-0">
          <EditorThumbs
            pdf={pdf}
            pages={pages}
            current={pageIndex}
            onSelect={setPageIndex}
            onMove={(from, to) => {
              beginGesture();
              setPages(movePage(pages, from, to));
              setPageIndex(to);
            }}
          />
        </aside>

        <div className="min-h-0 overflow-auto bg-[radial-gradient(circle_at_top,rgba(15,118,110,0.08),transparent_28rem)] p-4">
          <EditorCanvas
            pdf={pdf}
            pages={pages}
            pageIndex={pageIndex}
            zoom={zoom}
            tool={tool}
            color={color}
            fontSize={fontSize}
            strokeWidth={strokeWidth}
            selectedId={selectedId}
            pendingImage={pendingImage}
            onSelect={setSelectedId}
            onGestureStart={beginGesture}
            onChange={setPages}
            onConsumeImage={() => setPendingImage(null)}
          />
        </div>

        <aside className="space-y-4 overflow-auto border-t bg-card p-4 md:border-t-0 md:border-l">
          <section>
            <h2 className="font-heading text-sm">Page</h2>
            <div className="mt-2 flex flex-wrap gap-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  beginGesture();
                  setPages(rotatePage(pages, pageIndex, -90));
                }}
              >
                <RotateCcw />
                Left
              </Button>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  beginGesture();
                  setPages(rotatePage(pages, pageIndex, 90));
                }}
              >
                <RotateCw />
                Right
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={pages.length <= 1}
                onClick={() => {
                  beginGesture();
                  const next = removePageAt(pages, pageIndex);
                  setPages(next);
                  setPageIndex((index) => Math.min(index, next.length - 1));
                  setSelectedId(null);
                }}
              >
                <Trash2 />
                Delete
              </Button>
            </div>
          </section>

          <section className="space-y-2">
            <h2 className="font-heading text-sm">Style</h2>
            <div className="flex flex-wrap gap-1.5">
              {EDITOR_COLORS.map((item) => (
                <button
                  key={item}
                  type="button"
                  onClick={() => setColor(item)}
                  className={cn("size-7 rounded-full ring-2 ring-offset-2 ring-offset-card", color === item ? "ring-primary" : "ring-transparent")}
                  style={{ background: item, boxShadow: item === "#ffffff" ? "inset 0 0 0 1px rgba(0,0,0,.15)" : undefined }}
                  aria-label={item}
                />
              ))}
            </div>
            <label className="block text-xs text-muted-foreground">
              Text size
              <Input type="number" min={8} max={48} value={fontSize} onChange={(event) => setFontSize(Number(event.target.value) || 14)} />
            </label>
            <label className="block text-xs text-muted-foreground">
              Pen width
              <Input type="number" min={1} max={16} step={0.5} value={strokeWidth} onChange={(event) => setStrokeWidth(Number(event.target.value) || 2)} />
            </label>
          </section>

          {selected?.type === "text" && (
            <section className="space-y-2">
              <Label htmlFor="editor-text">Selected text</Label>
              <Textarea
                id="editor-text"
                value={selected.text}
                onChange={(event) => setPages(replaceAnnotation(pages, pageIndex, { ...selected, text: event.target.value }))}
              />
            </section>
          )}

          {selected && (
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                beginGesture();
                setPages(removeAnnotation(pages, pageIndex, selected.id));
                setSelectedId(null);
              }}
            >
              <Trash2 />
              Remove mark
            </Button>
          )}

          <div className="space-y-2 pt-2">
            <Button type="button" className="w-full" size="lg" onClick={downloadEdited} disabled={busy}>
              Download edited PDF
              <Download />
            </Button>
            <Button type="button" variant="secondary" className="w-full" onClick={saveToLibrary} disabled={busy}>
              Save to library
            </Button>
            <Button type="button" variant="outline" className="w-full" onClick={() => fileRef.current?.click()}>
              Open another PDF
            </Button>
            <Link className="block text-center text-sm text-primary hover:underline" href="/app/workspace">
              Back to workspace tools
            </Link>
          </div>
        </aside>
      </div>

      <input ref={fileRef} className="sr-only" type="file" accept="application/pdf,.pdf" onChange={(event) => onLocalFile(event.target.files?.[0])} />
      <input ref={imageRef} className="sr-only" type="file" accept="image/png,image/jpeg,image/webp" onChange={(event) => onImageFiles(event.target.files)} />

      {signatureOpen && (
        <SignaturePad
          color={color}
          onCancel={() => {
            setSignatureOpen(false);
            setTool("select");
          }}
          onInsert={(dataUrl, width, height) => {
            setPendingImage({ dataUrl, width, height });
            setSignatureOpen(false);
            setTool("image");
            toast.message("Click the page to place your signature.");
          }}
        />
      )}
    </div>
  );
}

function Welcome({
  library,
  opening,
  fileRef,
  onLocalFile,
  onOpenLibrary,
}: {
  library: DocumentRecord[];
  opening: boolean;
  fileRef: RefObject<HTMLInputElement | null>;
  onLocalFile: (file: File | undefined) => void;
  onOpenLibrary: (doc: DocumentRecord) => void;
}) {
  const [active, setActive] = useState(false);
  return (
    <div className="mx-auto w-full max-w-3xl space-y-6 px-4 py-8">
      <div>
        <h1 className="font-heading text-3xl tracking-tight">PDF editor</h1>
        <p className="mt-2 text-muted-foreground">
          Open a PDF in the browser, add text, highlights, drawings, images, or a signature, then download the edited file. Originals stay untouched.
        </p>
        <Link className="mt-2 inline-block text-sm text-primary hover:underline" href="/app/workspace">
          Prefer batch tools? Open the workspace
        </Link>
      </div>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setActive(true);
        }}
        onDragLeave={() => setActive(false)}
        onDrop={(event) => {
          event.preventDefault();
          setActive(false);
          onLocalFile(event.dataTransfer.files[0]);
        }}
        className={cn(
          "rounded-3xl border-2 border-dashed p-10 text-center transition",
          active ? "border-primary bg-primary/8" : "border-border bg-card",
        )}
      >
        <span className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-primary/10 text-primary">
          <UploadCloud className="size-6" />
        </span>
        <p className="mt-4 font-medium">{opening ? "Opening…" : "Drop a PDF to edit it here"}</p>
        <p className="mt-1 text-sm text-muted-foreground">Edits stay on this device until you download or save to your library.</p>
        <input ref={fileRef} className="sr-only" type="file" accept="application/pdf,.pdf" onChange={(event) => onLocalFile(event.target.files?.[0])} />
        <Button type="button" className="mt-5" size="lg" onClick={() => fileRef.current?.click()} disabled={opening}>
          Choose PDF
        </Button>
      </div>
      {library.length > 0 && (
        <section className="rounded-3xl bg-card p-5 ring-1 ring-foreground/10">
          <h2 className="font-heading text-lg">From your library</h2>
          <ul className="mt-3 grid gap-2">
            {library.map((doc) => (
              <li key={doc.id}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-3 rounded-2xl bg-muted/70 px-3 py-2 text-left text-sm hover:bg-muted"
                  onClick={() => onOpenLibrary(doc)}
                >
                  <span className="truncate">{doc.original_filename}</span>
                  <span className="shrink-0 text-xs text-muted-foreground">{formatByteSize(doc.byte_size)}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function SignaturePad({
  color,
  onCancel,
  onInsert,
}: {
  color: string;
  onCancel: () => void;
  onInsert: (dataUrl: string, width: number, height: number) => void;
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.fillStyle = "rgba(0,0,0,0)";
    ctx.clearRect(0, 0, canvas.width, canvas.height);
  }, []);

  function point(event: React.PointerEvent<HTMLCanvasElement>) {
    const canvas = canvasRef.current;
    if (!canvas) return { x: 0, y: 0 };
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * (canvas.width / rect.width),
      y: (event.clientY - rect.top) * (canvas.height / rect.height),
    };
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div className="w-full max-w-lg rounded-3xl bg-card p-5 shadow-xl ring-1 ring-foreground/10">
        <h2 className="font-heading text-lg">Draw a signature</h2>
        <p className="mt-1 text-sm text-muted-foreground">Sign below, then place it on the page.</p>
        <canvas
          ref={canvasRef}
          width={640}
          height={240}
          className="mt-4 h-40 w-full touch-none rounded-2xl bg-white ring-1 ring-foreground/10"
          onPointerDown={(event) => {
            drawing.current = true;
            const ctx = canvasRef.current?.getContext("2d");
            if (!ctx) return;
            const { x, y } = point(event);
            ctx.strokeStyle = color === "#ffffff" ? "#111827" : color;
            ctx.lineWidth = 3;
            ctx.lineCap = "round";
            ctx.beginPath();
            ctx.moveTo(x, y);
            event.currentTarget.setPointerCapture(event.pointerId);
          }}
          onPointerMove={(event) => {
            if (!drawing.current) return;
            const ctx = canvasRef.current?.getContext("2d");
            if (!ctx) return;
            const { x, y } = point(event);
            ctx.lineTo(x, y);
            ctx.stroke();
          }}
          onPointerUp={() => {
            drawing.current = false;
          }}
        />
        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              const ctx = canvasRef.current?.getContext("2d");
              if (ctx && canvasRef.current) ctx.clearRect(0, 0, canvasRef.current.width, canvasRef.current.height);
            }}
          >
            Clear
          </Button>
          <Button type="button" variant="outline" onClick={onCancel}>
            Cancel
          </Button>
          <Button
            type="button"
            onClick={() => {
              const canvas = canvasRef.current;
              if (!canvas) return;
              onInsert(canvas.toDataURL("image/png"), canvas.width, canvas.height);
            }}
          >
            Use signature
          </Button>
        </div>
      </div>
    </div>
  );
}

function fileToDataUrl(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("Could not read that image."));
    reader.readAsDataURL(file);
  });
}

function imageSize(dataUrl: string): Promise<{ width: number; height: number }> {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve({ width: image.width, height: image.height });
    image.onerror = () => reject(new Error("Could not read that image."));
    image.src = dataUrl;
  });
}
