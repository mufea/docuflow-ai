"use client";

import type { ReactNode } from "react";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { JobFormState } from "@/lib/job-params";
import type { ToolDefinition } from "@/lib/tools";

export function ToolOptionFields({
  tool,
  form,
  onChange,
}: {
  tool: ToolDefinition;
  form: JobFormState;
  onChange: (patch: Partial<JobFormState>) => void;
}) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {tool.slug === "split" && (
        <Field label="Page ranges" hint="Example: 1-2,4">
          <Input className="h-10" value={form.ranges} onChange={(event) => onChange({ ranges: event.target.value })} />
        </Field>
      )}
      {["extract", "delete_pages", "pdf_to_images", "extract_text", "ocr", "summarize"].includes(tool.slug) && (
        <Field label="Pages" hint="Comma list or a range such as 2-5. Leave default to process the first pages.">
          <Input className="h-10" value={form.pages} onChange={(event) => onChange({ pages: event.target.value })} />
        </Field>
      )}
      {tool.slug === "reorder" && (
        <Field label="New order" hint="Permutation of every page, e.g. 3,2,1">
          <Input className="h-10" value={form.order} onChange={(event) => onChange({ order: event.target.value })} />
        </Field>
      )}
      {tool.slug === "rotate" && (
        <Field label="Rotations" hint="page:degrees, e.g. 1:90,2:180">
          <Input className="h-10" value={form.rotations} onChange={(event) => onChange({ rotations: event.target.value })} />
        </Field>
      )}
      {tool.slug === "compress" && (
        <Field label="Level">
          <select
            className="h-10 rounded-lg border bg-background px-2"
            value={form.level}
            onChange={(event) => onChange({ level: event.target.value })}
          >
            <option value="low">Low</option>
            <option value="medium">Medium</option>
            <option value="high">High</option>
          </select>
        </Field>
      )}
      {tool.slug === "pdf_to_images" && (
        <Field label="Image format">
          <select
            className="h-10 rounded-lg border bg-background px-2"
            value={form.format}
            onChange={(event) => onChange({ format: event.target.value })}
          >
            <option value="png">PNG</option>
            <option value="jpeg">JPEG</option>
          </select>
        </Field>
      )}
      {tool.slug === "protect" && (
        <Field label="New password">
          <Input className="h-10" type="password" value={form.newPassword} onChange={(event) => onChange({ newPassword: event.target.value })} />
        </Field>
      )}
      {["unlock", "protect"].includes(tool.slug) && (
        <Field label={tool.slug === "unlock" ? "Current password" : "Password if already encrypted"}>
          <Input className="h-10" type="password" value={form.password} onChange={(event) => onChange({ password: event.target.value })} />
        </Field>
      )}
      {tool.slug === "ask" && (
        <div className="md:col-span-2">
          <Field label="Question">
            <Textarea value={form.question} onChange={(event) => onChange({ question: event.target.value })} />
          </Field>
        </div>
      )}
      {tool.slug === "extract_structured" && (
        <div className="md:col-span-2">
          <Field label="JSON schema" hint="Fields to extract from the document text.">
            <Textarea value={form.schemaText} onChange={(event) => onChange({ schemaText: event.target.value })} rows={8} />
          </Field>
        </div>
      )}
    </div>
  );
}

function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="grid gap-1.5">
      <Label>{label}</Label>
      {children}
      {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
    </label>
  );
}
