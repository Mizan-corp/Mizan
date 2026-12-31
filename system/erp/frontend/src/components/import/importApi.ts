// The Excel/CSV import's API (ADR-019): each module mounts the same routes under its own path
// (/products/import, /customers/import, /suppliers/import).
import { api, downloadExport } from "@/lib/api";

export type ImportMode = "all" | "valid";

export interface ImportColumn {
  key: string;
  label: string;
  label_en: string;
  required: boolean;
  help: string;
  help_en: string;
}

export interface ImportOptionDef {
  key: string;
  label: string;
  label_en: string;
  type: "choice" | "bool";
  default: string | boolean;
  choices: { value: string; label: string; label_en: string }[] | null;
  help: string;
  help_en: string;
}

export interface ImportIssue {
  line: number;
  kind: "error" | "warning";
  message: string;
  message_en: string;
}

export interface ImportMessage {
  message: string;
  message_en: string;
}

/** What opens the decimals in a column's numbers: with a dot "1,500" is 1500, with a comma it is 1.5. */
export type DecimalMark = "dot" | "comma";
export type ImportNumbers = Record<string, DecimalMark>;

/** A column whose numbers can be read two ways: the person says which, once for the whole column. */
export interface NumberQuestion {
  key: string;
  label: string;
  label_en: string;
  /** How many of its rows are unclear. */
  count: number;
  /** From the sheet, with both readings. */
  examples: ({ line: number; text: string } & Record<DecimalMark, string>)[];
  answer: DecimalMark | null;
}

/** A row known only by its name (a product without a barcode), which is there already or is in the file again. */
export interface SameName {
  line: number;
  name: string;
  /** How many records have the name now: the answer holds only while they are as many. */
  seen: number;
  /** Which one the row is can't be told: it is left out until the person says. */
  unclear: boolean;
  as_new: boolean;
}
/** The rows the person said are new records: line → `seen`. */
export type ImportAsNew = Record<string, number>;

export type ImportMapping = Record<string, number | null>;
export type ImportOptions = Record<string, string | boolean>;

/** One row of the preview's table: a row that will be written, with the few fields shown. */
export interface ImportSampleRow {
  line: number;
  action: "create" | "update" | "skip";
  values: Record<string, string | null>;
}

interface ImportBase {
  entity: string;
  file_name: string;
  headers: string[];
  columns: ImportColumn[];
  mapping: ImportMapping;
  options: ImportOptions;
  option_defs: ImportOptionDef[];
  limits: { rows: number; bytes: number };
  problems: ImportMessage[];
  numbers?: NumberQuestion[];
  same_names?: SameName[];
  issues: ImportIssue[];
  error_file: string | null;
  /** What the import does besides the rows (opening stock turns stock tracking on). */
  notes?: ImportMessage[];
  preview_columns?: { key: string; label: string; label_en: string }[];
}

/** POST <path>/preview: what the import would do. */
export interface ImportPreview extends ImportBase {
  counts: { rows: number; create: number; update: number; skip: number; errors: number; warnings: number };
  sample?: ImportSampleRow[];
}

/** What an import did (nothing at all when `committed` is false). */
export interface ImportResult extends ImportBase {
  committed: boolean;
  /** The finished import, for «تراجع عن الاستيراد». */
  batch_id?: string | null;
  mode: ImportMode;
  counts: { rows: number; created?: number; updated?: number; skipped?: number; create?: number; update?: number; skip?: number; errors: number; warnings: number };
}

export interface ImportSettings {
  mapping?: ImportMapping;
  options?: ImportOptions;
  numbers?: ImportNumbers;
  as_new?: ImportAsNew;
  mode?: ImportMode;
}

function form(file: File, settings: ImportSettings): FormData {
  const data = new FormData();
  data.append("file", file);
  data.append("settings", JSON.stringify(settings));
  return data;
}

export const previewImport = (path: string, file: File, settings: ImportSettings) =>
  api.postForm<ImportPreview>(`${path}/preview`, form(file, settings));

/** An import, or undoing one, that carries on at the server after its press is answered. */
export interface ImportJob {
  id: string;
  kind: "import" | "undo";
  status: "waiting" | "running" | "done" | "stopped";
  file_name: string | null;
  created_at: string;
  created_by_name: string | null;
  /** Rows of an import, steps of an undo. */
  done: number;
  total: number;
  /** Once `done`, by its kind. An import may have saved nothing (`committed`). */
  result: ImportResult | null;
  undone: ImportUndone | null;
  /** Why it `stopped`, with nothing saved. */
  error: ImportMessage | null;
}

/** `clientId` names the attempt: sent again with the same one, it is the same import. */
export function startImport(path: string, file: File, settings: ImportSettings, clientId: string) {
  const data = form(file, settings);
  data.append("client_id", clientId);
  return api.postForm<ImportJob>(`${path}/start`, data);
}

export const importJob = (path: string, id: string) => api.get<ImportJob>(`${path}/jobs/${id}`);
/** The one under way in the shop, whoever began it. */
export const currentImport = async (path: string) => (await api.get<{ job: ImportJob | null }>(`${path}/jobs/current`))?.job ?? null;

export const downloadTemplate = (path: string, entity: string) =>
  downloadExport(`${path}/template`, undefined, `${entity}-template.xlsx`);

/** Save a base64 .xlsx the server handed back (the rows that need fixing). */
export function downloadBase64(base64: string, filename: string): void {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** A spreadsheet column's letter (0 → A, 26 → AA), shown next to each header in the mapping. */
export function columnLetter(index: number): string {
  let n = index + 1;
  let out = "";
  while (n > 0) {
    const r = (n - 1) % 26;
    out = String.fromCharCode(65 + r) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}

/** How many rows the run would write: new and updated rows, all of them or the valid ones only. */
export function rowsToImport(p: ImportPreview): number {
  return p.counts.create + p.counts.update;
}

/** Whether a column's numbers still wait for the person to say how they are read. */
export const unanswered = (p: ImportPreview): boolean => (p.numbers ?? []).some((q) => !q.answer);

/** Whether the run button can be pressed, and if not, why (Arabic, English). */
export function runBlocker(p: ImportPreview, mode: ImportMode): [string, string] | null {
  if (p.problems.length) return ["صحّح المشكلة اللي فوق الأول", "Fix the problem above first"];
  if (unanswered(p)) return ["اختار الأرقام بتتقري إزاي الأول", "Choose how the numbers are read first"];
  if (rowsToImport(p) === 0) return ["مفيش سطور هتتستورد", "There are no rows to import"];
  if (mode === "all" && p.counts.errors > 0) {
    return ["فيه سطور فيها أخطاء: صححها في الملف، أو اختار «استورد السطور السليمة بس»",
            "Some rows have errors: fix them in the file, or choose «Import the valid rows only»"];
  }
  return null;
}

/** Whether the file's columns all found their field: every required field is matched and no
 * column of the file is left over. Then the matching is folded to one line. */
export function allMatched(p: ImportPreview, mapping: ImportMapping): { done: boolean; unused: string[] } {
  const used = new Set(Object.values(mapping).filter((v): v is number => v !== null && v !== undefined));
  const requiredOk = p.columns.every((c) => !c.required || (mapping[c.key] !== null && mapping[c.key] !== undefined));
  const unused = p.headers.filter((h, i) => h && !used.has(i));
  return { done: requiredOk && unused.length === 0, unused };
}

/** One finished import (GET <path>/history): whether it can still be undone, and why not. */
export interface ImportBatch {
  id: string;
  entity: string;
  file_name: string | null;
  counts: { created?: number; updated?: number; skipped?: number; errors?: number };
  status: "done" | "undone";
  created_at: string | null;
  created_by_name: string | null;
  undone_at: string | null;
  undone_by_name: string | null;
  can_undo: boolean;
  reasons: ImportMessage[];
}

/** What undoing did. */
export interface ImportUndone extends ImportBatch {
  removed: number;
  restored: number;
  stopped?: number;
  movements_reversed?: number;
  balances_reversed?: number;
  kept: ImportMessage[];
}

export const importHistory = (path: string) => api.get<ImportBatch[]>(`${path}/history`, { limit: 5 });
export const importBatch = (path: string, id: string) => api.get<ImportBatch>(`${path}/history/${id}`);
export const startUndo = (path: string, id: string) => api.post<ImportJob>(`${path}/history/${id}/undo/start`);
