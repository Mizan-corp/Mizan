// «تراجع عن الاستيراد» (ADR-019): undo a finished import while nothing happened to its records
// since. On the result screen and in the import history; says why when it is no longer possible.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, History, Undo2 } from "lucide-react";
import { Button, ErrorBox, Spinner } from "@/components/ui";
import { dateTime } from "@/lib/format";
import { useI18nStore } from "@/i18n";
import { type ImportBatch, type ImportMessage, type ImportUndone, importBatch, importHistory, undoImport } from "./importApi";

function useText() {
  const en = useI18nStore((s) => s.locale) === "en";
  return { en, L: (ar: string, english: string) => (en ? english : ar), msg: (m: ImportMessage) => (en ? m.message_en : m.message) };
}

export const HISTORY_KEY = "import-history";

function Undone({ result }: { result: ImportUndone }) {
  const { L, msg } = useText();
  const reversed = (result.movements_reversed ?? 0) + (result.balances_reversed ?? 0);
  return (
    <div role="status" className="flex flex-col gap-1 rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-900 dark:text-emerald-200">
      <p className="flex items-center gap-2 font-bold"><CheckCircle2 className="size-4" /> {L("اتلغى الاستيراد", "The import was undone")}</p>
      <p>{L(`اتمسح ${result.removed} · رجع لما كان ${result.restored} · اتلغى ${reversed} رصيد افتتاحي`,
            `${result.removed} removed · ${result.restored} put back · ${reversed} opening balances cancelled`)}</p>
      {result.kept.map((k, i) => <p key={i} className="text-amber-800 dark:text-amber-300">{msg(k)}</p>)}
    </div>
  );
}

/** The undo action for one import: the button, a confirmation, the result, or why it can't. */
export function UndoImport({ path, batch, onUndone, compact = false }: {
  path: string; batch: ImportBatch; onUndone?: () => void; compact?: boolean;
}) {
  const { L, msg } = useText();
  const qc = useQueryClient();
  const [asking, setAsking] = useState(false);
  const undo = useMutation({
    mutationFn: () => undoImport(path, batch.id),
    onSuccess: () => {
      setAsking(false);
      qc.invalidateQueries({ queryKey: [HISTORY_KEY, path] });
      onUndone?.();
    },
  });
  if (undo.data) return <Undone result={undo.data} />;
  if (batch.status === "undone") {
    return <p className="text-[11px] text-muted-foreground">{L("اتلغى", "Undone")}{batch.undone_by_name ? ` — ${batch.undone_by_name}` : ""}{batch.undone_at ? ` · ${dateTime(batch.undone_at)}` : ""}</p>;
  }
  if (!batch.can_undo) {
    return (
      <p className="text-[11px] text-muted-foreground">
        <span className="font-semibold">{L("التراجع مش ممكن: ", "Can't be undone: ")}</span>
        {batch.reasons.map(msg).join(" · ")}
      </p>
    );
  }
  if (!asking) {
    return (
      <Button size="sm" variant="outline" className={compact ? "" : "w-full"} onClick={() => setAsking(true)}>
        <Undo2 className="size-3.5" /> {L("تراجع عن الاستيراد", "Undo the import")}
      </Button>
    );
  }
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-destructive/30 bg-destructive/5 p-3 text-xs">
      <p>{L("هيتمسح اللي الاستيراد ضافه، ويرجع اللي عدّله لما كان، وتتعكس أرصدته الافتتاحية بقيود عكسية في الحسابات. متأكد؟",
            "What the import added is deleted, what it changed is put back, and its opening balances are reversed with reversing entries in the books. Sure?")}</p>
      {undo.isError && <ErrorBox message={(undo.error as Error).message} />}
      <div className="flex gap-2">
        <Button size="sm" variant="danger" disabled={undo.isPending} onClick={() => undo.mutate()}>
          {undo.isPending ? <Spinner /> : L("أيوه، اتراجع", "Yes, undo it")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => setAsking(false)}>{L("لا", "No")}</Button>
      </div>
    </div>
  );
}

/** The result screen's undo: asks the server for the import's state first. */
export function UndoThisImport({ path, batchId, onUndone }: { path: string; batchId: string; onUndone?: () => void }) {
  const state = useQuery({ queryKey: [HISTORY_KEY, path, batchId], queryFn: () => importBatch(path, batchId) });
  if (!state.data) return null;
  return <UndoImport path={path} batch={state.data} onUndone={onUndone} />;
}

/** «آخر عمليات الاستيراد»: the latest imports of these records, each with its undo. */
export function ImportHistory({ path, onUndone }: { path: string; onUndone?: () => void }) {
  const { L } = useText();
  const list = useQuery({ queryKey: [HISTORY_KEY, path], queryFn: () => importHistory(path) });
  if (!list.data?.length) return null;
  return (
    <section className="flex flex-col gap-2" aria-label={L("آخر عمليات الاستيراد", "Recent imports")}>
      <h3 className="flex items-center gap-2 text-sm font-bold"><History className="size-4 text-primary" /> {L("آخر عمليات الاستيراد", "Recent imports")}</h3>
      <ul className="flex flex-col divide-y divide-line rounded-xl border border-line">
        {list.data.map((b) => (
          <li key={b.id} className="flex flex-col gap-1.5 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold" dir="auto">{b.file_name || L("ملف", "File")}</span>
              <span className="num text-muted-foreground">{b.created_at ? dateTime(b.created_at) : ""}{b.created_by_name ? ` · ${b.created_by_name}` : ""}</span>
            </div>
            <span className="text-muted-foreground">
              {L(`اتضاف ${b.counts.created ?? 0} · اتحدّث ${b.counts.updated ?? 0}`, `${b.counts.created ?? 0} added · ${b.counts.updated ?? 0} updated`)}
            </span>
            <UndoImport path={path} batch={b} onUndone={onUndone} compact />
          </li>
        ))}
      </ul>
    </section>
  );
}
