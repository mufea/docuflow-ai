export type JobFormState = {
  ranges: string;
  pages: string;
  order: string;
  rotations: string;
  level: string;
  password: string;
  newPassword: string;
  format: string;
  question: string;
  schemaText: string;
};

export const DEFAULT_JOB_FORM: JobFormState = {
  ranges: "1-2",
  pages: "1,2",
  order: "1,2,3",
  rotations: "1:90",
  level: "medium",
  password: "",
  newPassword: "",
  format: "png",
  question: "What is this document about?",
  schemaText: `{
  "type": "object",
  "properties": {
    "title": { "type": "string" },
    "dates": { "type": "array" }
  }
}`,
};

export function parsePageList(value: string): number[] | string {
  const trimmed = value.trim();
  if (!trimmed) return [];
  if (trimmed.includes("-")) return trimmed;
  return trimmed
    .split(",")
    .map((item) => Number(item.trim()))
    .filter((item) => Number.isInteger(item) && item > 0);
}

export function parseOrder(value: string): number[] {
  return value
    .split(",")
    .map((item) => Number(item.trim()))
    .filter((item) => Number.isInteger(item) && item > 0);
}

export function parseRotations(value: string): Record<number, number> {
  const rotations: Record<number, number> = {};
  for (const pair of value.split(",")) {
    const [pageRaw, angleRaw] = pair.split(":").map((item) => item.trim());
    const page = Number(pageRaw);
    const angle = Number(angleRaw);
    if (Number.isInteger(page) && page > 0 && Number.isFinite(angle)) {
      rotations[page] = angle;
    }
  }
  return rotations;
}

export function parseSchema(value: string): Record<string, unknown> {
  const parsed = JSON.parse(value) as unknown;
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Structured extraction schema must be a JSON object.");
  }
  return parsed as Record<string, unknown>;
}

export function buildJobParams(slug: string, form: JobFormState): Record<string, unknown> {
  const params: Record<string, unknown> = {};
  if (slug === "split") params.ranges = form.ranges;
  if (["extract", "delete_pages", "pdf_to_images", "extract_text", "ocr", "summarize"].includes(slug)) {
    params.pages = parsePageList(form.pages);
  }
  if (slug === "reorder") params.order = parseOrder(form.order);
  if (slug === "rotate") params.rotations = parseRotations(form.rotations);
  if (slug === "compress") params.level = form.level;
  if (slug === "protect") params.new_password = form.newPassword;
  if (["unlock", "protect"].includes(slug) && form.password) params.password = form.password;
  if (slug === "unlock") params.password = form.password;
  if (slug === "pdf_to_images") params.format = form.format;
  if (slug === "ask") params.question = form.question;
  if (slug === "extract_structured") params.schema = parseSchema(form.schemaText);
  return params;
}

export function acceptForInputs(inputs: "pdf" | "pdf+" | "image+" | "docx"): string {
  if (inputs === "image+") return "image/png,image/jpeg,image/gif,image/webp,.png,.jpg,.jpeg,.gif,.webp";
  if (inputs === "docx") return ".docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
  return "application/pdf,.pdf";
}

export function hintForInputs(inputs: "pdf" | "pdf+" | "image+" | "docx"): string {
  if (inputs === "pdf+") return "PDF files, maximum 10 MB each on Free. Contents are validated, not just the extension.";
  if (inputs === "image+") return "JPEG, PNG, GIF, or WebP. Images are inspected before conversion.";
  if (inputs === "docx") return "DOCX only. Text, tables, and images are converted. Complex Word layout is approximate.";
  return "A single PDF. Encrypted files need the password you are authorized to use.";
}

export function minimumFilesFor(slug: string, inputs: string): number {
  if (slug === "merge" || inputs === "pdf+" || inputs === "image+") return 2;
  return 1;
}
