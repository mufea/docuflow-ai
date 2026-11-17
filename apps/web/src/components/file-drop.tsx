"use client";

import { useRef, useState } from "react";
import { FileText, UploadCloud, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { formatByteSize } from "@/lib/download";

type Props = {
  accept: string;
  multiple?: boolean;
  files: File[];
  onChange: (files: File[]) => void;
  hint: string;
};

export function FileDrop({ accept, multiple = false, files, onChange, hint }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [active, setActive] = useState(false);

  function add(list: FileList | null) {
    if (!list) return;
    const next = Array.from(list);
    onChange(multiple ? [...files, ...next] : next.slice(0, 1));
  }

  function remove(index: number) {
    onChange(files.filter((_, item) => item !== index));
  }

  return (
    <div
      onDragOver={(event) => {
        event.preventDefault();
        setActive(true);
      }}
      onDragLeave={() => setActive(false)}
      onDrop={(event) => {
        event.preventDefault();
        setActive(false);
        add(event.dataTransfer.files);
      }}
      className={`rounded-3xl border-2 border-dashed p-6 text-center transition ${
        active ? "border-primary bg-primary/8 shadow-glow" : "border-border bg-card/80"
      }`}
    >
      <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-primary/10 text-primary">
        <UploadCloud className="size-5" />
      </span>
      <p className="mt-3 font-medium">Drop files here</p>
      <p className="mt-1 text-sm text-pretty text-muted-foreground">{hint}</p>
      <input
        ref={inputRef}
        className="sr-only"
        type="file"
        accept={accept}
        multiple={multiple}
        onChange={(event) => add(event.target.files)}
      />
      <Button type="button" className="mt-4" onClick={() => inputRef.current?.click()}>
        Choose files
      </Button>
      {files.length > 0 && (
        <ul className="mt-4 space-y-2 text-left text-sm">
          {files.map((file, index) => (
            <li
              key={`${file.name}-${file.size}-${index}`}
              className="flex items-center justify-between gap-3 rounded-xl bg-muted/80 px-3 py-2"
            >
              <span className="flex min-w-0 items-center gap-2">
                <FileText className="size-4 shrink-0 text-primary" />
                <span className="truncate">
                  {file.name} · {formatByteSize(file.size)}
                </span>
              </span>
              <button
                type="button"
                className="rounded-md p-1 text-muted-foreground hover:bg-background hover:text-foreground"
                aria-label={`Remove ${file.name}`}
                onClick={() => remove(index)}
              >
                <X className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
