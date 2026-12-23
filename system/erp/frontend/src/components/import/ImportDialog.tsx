/**
 * «استيراد من Excel» (ADR-019): one dialog for products, customers and suppliers.
 *
 * 1. Upload: download the template, or upload any .xlsx / .csv (5,000 rows, 5 MB).
 * 2. Review: the file's columns matched to the fields (by their Arabic or English titles, editable),
 *    the options, the counts (new / updated / left / errors) and each row's problem in plain words
 *    («السطر 7: …»). Every change asks the server again; nothing is written.
 * 3. Import: all or nothing, or the valid rows only (an explicit choice), then what was done and a
 *    file of the rows that were not imported.
 */
import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Upload, XCircle } from "lucide-react";
import { Button, ErrorBox, Modal, Select, Spinner } from "@/components/ui";
import { useI18nStore } from "@/i18n";
import {
  type ImportMapping,
  type ImportMode,
  type ImportOptions,
  type ImportPreview,
  type ImportResult,
  columnLetter,
  downloadBase64,
  downloadTemplate,
  previewImport,
  rowsToImport,
  runBlocker,
  runImport,
} from "./importApi";

const SHOWN_ISSUES = 200;

export interface ImportDialogProps {
  open: boolean;
  onClose: () => void;
  /** The routes' prefix: "/products/import". */
  path: string;
  /** "products", "customers", "suppliers": the files' names. */
  entity: string;
  /** What is imported, in both languages: ["الأصناف", "Products"]. */
  noun: [string, string];
  /** After a successful import (refresh the list). */
  onImported?: () => void;
}

function useText() {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar: string, english: string) => (en ? english : ar) };
}

export function ImportDialog({ open, onClose, path, entity, noun, onImported }: ImportDialogProps) {
  const { en, L } = useText();
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<ImportMapping | undefined>(undefined);
  const [options, setOptions] = useState<ImportOptions | undefined>(undefined);
  const [mode, setMode] = useState<ImportMode>("all");
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [templateError, setTemplateError] = useState<string | null>(null);

  const check = useMutation({
    mutationFn: (args: { file: File; mapping?: ImportMapping; options?: ImportOptions }) =>
      previewImport(path, args.file, { mapping: args.mapping, options: args.options }),
    onSuccess: (p) => {
      setPreview(p);
      setMapping(p.mapping);
      setOptions(p.options);
    },
  });
  const run = useMutation({
    mutationFn: () => runImport(path, file!, { mapping, options, mode }),
    onSuccess: (r) => {
      setResult(r);
      if (r.committed) onImported?.();
    },
  });

  function reset() {
    setFile(null);
    setMapping(undefined);
    setOptions(undefined);
    setMode("all");
    setPreview(null);
    setResult(null);
    check.reset();
    run.reset();
  }
  function close() {
    reset();
    onClose();
  }
  function choose(f: File | null | undefined) {
    if (!f) return;
    setFile(f);
    setResult(null);
    check.mutate({ file: f });
  }
  function remap(key: string, value: string) {
    const next = { ...(mapping ?? {}), [key]: value === "" ? null : Number(value) };
    setMapping(next);
    check.mutate({ file: file!, mapping: next, options });
  }
  function reoption(key: string, value: string | boolean) {
    const next = { ...(options ?? {}), [key]: value };
    setOptions(next);
    check.mutate({ file: file!, mapping, options: next });
  }
  const msg = (m: { message: string; message_en: string }) => (en ? m.message_en : m.message);

  const title = L(`استيراد ${noun[0]} من Excel`, `Import ${noun[1].toLowerCase()} from Excel`);
  const step = result?.committed ? "done" : preview ? "review" : "upload";

  return (
    <Modal open={open} onClose={close} title={title} wide>
      <div className="flex flex-col gap-5" dir={en ? "ltr" : "rtl"}>
        {step === "upload" && (
          <>
            <p className="text-sm text-muted-foreground">
              {L("حمّل القالب واملاه، أو ارفع ملفك زي ما هو من Excel أو من برنامج تاني: هنطابق الأعمدة بأسمائها بالعربي أو الإنجليزي، وتقدر تعدّلها قبل الاستيراد.",
                 "Download the template and fill it in, or upload your own file from Excel or another program: columns are matched by their Arabic or English titles, and you can change that before importing.")}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" onClick={() => {
                setTemplateError(null);
                downloadTemplate(path, entity).catch((e) => setTemplateError((e as Error).message));
              }}>
                <Download className="size-4" /> {L("تنزيل القالب", "Download the template")}
              </Button>
              <span className="text-xs text-muted-foreground">
                {L("فيه صفحة بتشرح كل عمود وسطر مثال", "It has a sheet explaining every column and an example row")}
              </span>
            </div>
            {templateError && <ErrorBox message={templateError} />}
            <label
              htmlFor={`import-file-${entity}`}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); choose(e.dataTransfer.files?.[0]); }}
              className="flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed border-line bg-elevated/40 px-6 py-10 text-center transition-colors hover:border-primary/60 hover:bg-primary/5"
            >
              {check.isPending ? <Spinner /> : <Upload className="size-8 text-primary" aria-hidden />}
              <span className="font-semibold">{check.isPending ? L("بنقرا الملف…", "Reading the file…") : L("اختار ملف أو اسحبه هنا", "Choose a file or drop it here")}</span>
              <span className="text-xs text-muted-foreground">{L(".xlsx أو .csv · حتى 5,000 سطر و 5 ميجابايت", ".xlsx or .csv · up to 5,000 rows and 5 MB")}</span>
              <input ref={inputRef} id={`import-file-${entity}`} type="file" accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                     className="sr-only" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
            {check.isError && <ErrorBox message={(check.error as Error).message} />}
          </>
        )}

        {step === "review" && preview && (
          <Review
            preview={preview} mapping={mapping ?? preview.mapping} options={options ?? preview.options} mode={mode}
            busy={check.isPending} running={run.isPending} fileName={file?.name ?? preview.file_name} entity={entity}
            failed={result && !result.committed ? result : null}
            runError={run.isError ? (run.error as Error).message : check.isError ? (check.error as Error).message : null}
            onRemap={remap} onOption={reoption} onMode={setMode}
            onRun={() => { setResult(null); run.mutate(); }}
            onChangeFile={() => { reset(); setTimeout(() => inputRef.current?.click(), 0); }}
            msg={msg}
          />
        )}

        {step === "done" && result && (
          <Done result={result} entity={entity} msg={msg} onClose={close} onAnother={reset} />
        )}
      </div>
    </Modal>
  );
}

function Count({ label, value, tone }: { label: string; value: number; tone?: "danger" | "warning" | "success" }) {
  const color = tone === "danger" && value > 0 ? "text-destructive-ink" : tone === "warning" && value > 0
    ? "text-amber-600 dark:text-amber-400" : tone === "success" ? "text-emerald-600 dark:text-emerald-400" : "text-foreground";
  return (
    <div className="rounded-xl border border-line bg-card px-3 py-2.5">
      <p className="text-[11px] font-medium text-muted-foreground">{label}</p>
      <p className={`num mt-0.5 text-xl font-bold ${color}`}>{value.toLocaleString("en")}</p>
    </div>
  );
}

function Issues({ issues, msg }: { issues: ImportPreview["issues"]; msg: (m: { message: string; message_en: string }) => string }) {
  const { L } = useText();
  if (!issues.length) return null;
  return (
    <ul className="max-h-56 overflow-y-auto rounded-xl border border-line text-xs" aria-label={L("مشاكل السطور", "Row problems")}>
      {issues.slice(0, SHOWN_ISSUES).map((i, n) => (
        <li key={n} className="flex items-start gap-2 border-b border-line/60 px-3 py-2 last:border-0">
          {i.kind === "error"
            ? <XCircle className="mt-0.5 size-3.5 shrink-0 text-destructive-ink" aria-label={L("خطأ", "Error")} />
            : <AlertTriangle className="mt-0.5 size-3.5 shrink-0 text-amber-500" aria-label={L("تنبيه", "Warning")} />}
          <span><span className="num font-semibold">{L(`السطر ${i.line}`, `Line ${i.line}`)}:</span> {msg(i)}</span>
        </li>
      ))}
      {issues.length > SHOWN_ISSUES && (
        <li className="px-3 py-2 text-muted-foreground">
          {L(`و${issues.length - SHOWN_ISSUES} كمان في ملف الأخطاء`, `and ${issues.length - SHOWN_ISSUES} more in the error file`)}
        </li>
      )}
    </ul>
  );
}

function Review(props: {
  preview: ImportPreview; mapping: ImportMapping; options: ImportOptions; mode: ImportMode; busy: boolean; running: boolean;
  fileName: string; entity: string; failed: ImportResult | null; runError: string | null;
  onRemap: (key: string, value: string) => void; onOption: (key: string, value: string | boolean) => void;
  onMode: (m: ImportMode) => void; onRun: () => void; onChangeFile: () => void;
  msg: (m: { message: string; message_en: string }) => string;
}) {
  const { en, L } = useText();
  const { preview: p, mapping, options, mode, msg } = props;
  const shown = props.failed ?? p;
  const blocker = runBlocker(p, mode);
  const total = rowsToImport(p);
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-elevated/40 px-3 py-2 text-sm">
        <span className="flex min-w-0 items-center gap-2">
          <FileSpreadsheet className="size-4 shrink-0 text-primary" aria-hidden />
          <span className="truncate font-medium" dir="ltr">{props.fileName}</span>
          {props.busy && <Spinner />}
        </span>
        <button type="button" className="text-xs text-primary underline" onClick={props.onChangeFile}>{L("ملف تاني", "Another file")}</button>
      </div>

      {shown.problems.length > 0 && (
        <div role="alert" className="rounded-xl border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive-ink">
          {shown.problems.map((m, i) => <p key={i}>{msg(m)}</p>)}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        <Count label={L("جديد", "New")} value={p.counts.create} tone="success" />
        <Count label={L("هيتحدّث", "Will update")} value={p.counts.update} />
        <Count label={L("هيتساب", "Left as is")} value={p.counts.skip} />
        <Count label={L("فيها أخطاء", "With errors")} value={p.counts.errors} tone="danger" />
        <Count label={L("تنبيهات", "Warnings")} value={p.counts.warnings} tone="warning" />
      </div>

      <section className="flex flex-col gap-2">
        <h3 className="text-sm font-bold">{L("ربط الأعمدة", "Match columns")}</h3>
        <p className="text-xs text-muted-foreground">{L("كل حقل بياخد قيمته من العمود ده في ملفك. الحقول اللي عليها * لازم تتربط.", "Each field takes its value from this column of your file. Fields marked * must be matched.")}</p>
        <div className="grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2">
          {p.columns.map((c) => (
            <label key={c.key} className="flex items-center justify-between gap-2 text-xs">
              <span className="min-w-0 flex-1 font-medium leading-snug" title={en ? c.help_en : c.help}>
                {en ? c.label_en : c.label}{c.required && <span className="text-destructive-ink"> *</span>}
              </span>
              <Select className="w-48 shrink-0 text-xs" value={mapping[c.key] ?? ""} aria-label={en ? c.label_en : c.label}
                      onChange={(e) => props.onRemap(c.key, e.target.value)}>
                <option value="">{L("— مش موجود في الملف —", "— not in the file —")}</option>
                {p.headers.map((h, i) => <option key={i} value={i}>{columnLetter(i)} · {h || L("(من غير عنوان)", "(no title)")}</option>)}
              </Select>
            </label>
          ))}
        </div>
      </section>

      {p.option_defs.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-bold">{L("الاختيارات", "Options")}</h3>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {p.option_defs.map((o) => o.type === "bool" ? (
              <label key={o.key} className="flex items-start gap-2 text-xs">
                <input type="checkbox" className="mt-0.5 size-4 accent-primary" checked={options[o.key] === true}
                       onChange={(e) => props.onOption(o.key, e.target.checked)} />
                <span><span className="font-medium">{en ? o.label_en : o.label}</span>
                  {(en ? o.help_en : o.help) && <span className="block text-muted-foreground">{en ? o.help_en : o.help}</span>}</span>
              </label>
            ) : (
              <label key={o.key} className="flex items-center justify-between gap-2 text-xs">
                <span className="min-w-0 flex-1 font-medium leading-snug">{en ? o.label_en : o.label}</span>
                <Select className="w-44 shrink-0 text-xs" value={String(options[o.key] ?? o.default)} aria-label={en ? o.label_en : o.label}
                        onChange={(e) => props.onOption(o.key, e.target.value)}>
                  {(o.choices ?? []).map((ch) => <option key={ch.value} value={ch.value}>{en ? ch.label_en : ch.label}</option>)}
                </Select>
              </label>
            ))}
          </div>
        </section>
      )}

      <section className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold">{L("مراجعة السطور", "Row check")}</h3>
          {shown.error_file && (
            <Button size="sm" variant="outline" onClick={() => downloadBase64(shown.error_file!, `${props.entity}-errors.xlsx`)}>
              <Download className="size-3.5" /> {L("تنزيل ملف الأخطاء", "Download the error file")}
            </Button>
          )}
        </div>
        {shown.issues.length ? <Issues issues={shown.issues} msg={msg} /> : (
          <p className="flex items-center gap-2 text-xs text-emerald-700 dark:text-emerald-400">
            <CheckCircle2 className="size-4" /> {L("كل السطور سليمة", "Every row is valid")}
          </p>
        )}
      </section>

      <fieldset className="flex flex-col gap-2 rounded-xl border border-line p-3 text-xs">
        <legend className="px-1 text-sm font-bold">{L("طريقة الاستيراد", "How to import")}</legend>
        <label className="flex items-start gap-2">
          <input type="radio" name="import-mode" className="mt-0.5 accent-primary" checked={mode === "all"} onChange={() => props.onMode("all")} />
          <span><span className="font-medium">{L("كل السطور أو ولا حاجة", "All rows or nothing")}</span>
            <span className="block text-muted-foreground">{L("لو أي سطر فيه مشكلة، مفيش حاجة هتتحفظ.", "If any row has a problem, nothing is saved.")}</span></span>
        </label>
        <label className="flex items-start gap-2">
          <input type="radio" name="import-mode" className="mt-0.5 accent-primary" checked={mode === "valid"} onChange={() => props.onMode("valid")} />
          <span><span className="font-medium">{L("استورد السطور السليمة بس", "Import the valid rows only")}</span>
            <span className="block text-muted-foreground">{L("السطور اللي فيها أخطاء بتتساب، وتنزّلها في ملف تصلحه وترفعه تاني.", "Rows with errors are left out; download them as a file to fix and upload again.")}</span></span>
        </label>
      </fieldset>

      {props.runError && <ErrorBox message={props.runError} />}
      {blocker && <p className="text-xs text-muted-foreground">{en ? blocker[1] : blocker[0]}</p>}
      <Button className="h-10 w-full font-bold" disabled={!!blocker || props.busy || props.running} onClick={props.onRun}>
        {props.running ? <Spinner /> : L(`استورد ${total.toLocaleString("en")} سطر`, `Import ${total.toLocaleString("en")} rows`)}
      </Button>
    </>
  );
}

function Done({ result, entity, msg, onClose, onAnother }: {
  result: ImportResult; entity: string; msg: (m: { message: string; message_en: string }) => string;
  onClose: () => void; onAnother: () => void;
}) {
  const { L } = useText();
  const c = result.counts;
  return (
    <>
      <div role="status" className="flex items-center gap-3 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-4 text-sm text-emerald-800 dark:text-emerald-300">
        <CheckCircle2 className="size-6 shrink-0" />
        <span className="font-semibold">{L("خلص الاستيراد", "The import is done")}</span>
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <Count label={L("اتضاف", "Added")} value={c.created ?? 0} tone="success" />
        <Count label={L("اتحدّث", "Updated")} value={c.updated ?? 0} />
        <Count label={L("اتساب زي ما هو", "Left as is")} value={c.skipped ?? 0} />
        <Count label={L("ما اتستوردش", "Not imported")} value={c.errors} tone="danger" />
      </div>
      {result.error_file && (
        <Button variant="outline" onClick={() => downloadBase64(result.error_file!, `${entity}-errors.xlsx`)}>
          <Download className="size-4" /> {L("تنزيل السطور اللي ما اتستوردتش", "Download the rows that were not imported")}
        </Button>
      )}
      <Issues issues={result.issues} msg={msg} />
      <div className="flex flex-wrap gap-2">
        <Button className="flex-1" onClick={onClose}>{L("تم", "Done")}</Button>
        <Button variant="outline" onClick={onAnother}>{L("استيراد ملف تاني", "Import another file")}</Button>
      </div>
    </>
  );
}
