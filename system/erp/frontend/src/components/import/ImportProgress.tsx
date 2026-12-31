// An import, or undoing one, carries on at the server after its press is answered (ADR-019): how far it has got, and
// finding it again when the window or the page is opened again.
import { useCallback, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui";
import { ApiError } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { type ImportJob, currentImport, importJob } from "./importApi";

const JOB_KEY = "import-job";
const kept = (path: string) => `mizan.import.${path}`;

export const underWay = (job: ImportJob | null | undefined): boolean => job?.status === "waiting" || job?.status === "running";

/** The import of these records to show: the one begun here, else the one under way in the shop, whoever began it.
 *  `onEnd` runs once when it ends, the window open or not. */
export function useImportJob(path: string, open: boolean, onEnd: (job: ImportJob) => void) {
  const qc = useQueryClient();
  const [id, setId] = useState<string | null>(() => {
    try { return localStorage.getItem(kept(path)); } catch { return null; }
  });
  const follow = useCallback((job: ImportJob | null) => {
    try {
      if (job) localStorage.setItem(kept(path), job.id);
      else localStorage.removeItem(kept(path));
    } catch { /* private window: found while it is under way */ }
    qc.setQueryData([JOB_KEY, path, job?.id ?? null], job);
    setId(job?.id ?? null);
  }, [path, qc]);

  const { data: job = null, error } = useQuery<ImportJob | null>({
    queryKey: [JOB_KEY, path, id],
    queryFn: () => (id ? importJob(path, id) : currentImport(path)),
    enabled: (q) => open || underWay(q.state.data),
    staleTime: 0, // each time the window opens: somebody else may have begun one
    refetchInterval: (q) => (!underWay(q.state.data) ? false : q.state.dataUpdateCount < 6 ? 400 : 1500),
  });
  useEffect(() => {
    if (!id && underWay(job)) follow(job); // one that ended is shown until the window is closed
    if (id && error instanceof ApiError && error.status === 404) follow(null);
  }, [id, job, error, follow]);

  const told = useRef<string | null>(null);
  const tell = useRef(onEnd);
  useEffect(() => { tell.current = onEnd; });
  useEffect(() => {
    if (!job || underWay(job)) return;
    const end = `${job.id} ${job.created_at}`; // begun again, it keeps its id
    if (told.current !== end) tell.current(job);
    told.current = end;
  }, [job]);
  return { job, follow };
}

/** «بنستورد الأصناف: 2,340 من 5,000». */
export function ImportProgress({ job, noun, onClose }: { job: ImportJob; noun: [string, string]; onClose: () => void }) {
  const en = useI18nStore((s) => s.locale) === "en";
  const L = (ar: string, english: string) => (en ? english : ar);
  const undoing = job.kind === "undo";
  const percent = job.total ? Math.min(100, Math.floor((job.done / job.total) * 100)) : 0;
  const n = (x: number) => x.toLocaleString("en");
  const line = job.status === "waiting" ? L("هيبدأ حالًا. لو فيه استيراد تاني شغال، هيبدأ بعده", "Starting now. If another import is under way, it starts after it")
    : undoing ? L(`بنتراجع عن الاستيراد: ${percent}%`, `Undoing the import: ${percent}%`)
      : !job.total ? L("بنقرا الملف…", "Reading the file…")
        : L(`بنستورد ${noun[0]}: ${n(job.done)} من ${n(job.total)}`, `Importing ${noun[1].toLowerCase()}: ${n(job.done)} of ${n(job.total)}`);
  return (
    <>
      <div className="flex flex-col gap-3 rounded-xl border border-line bg-elevated/40 p-4">
        <p role="status" className="num font-semibold">{line}</p>
        <div role="progressbar" aria-label={undoing ? L("التراجع عن الاستيراد", "Undoing the import") : L("الاستيراد", "The import")}
             aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} className="h-2 overflow-hidden rounded-full bg-line">
          <div className="h-full rounded-full bg-primary transition-[width] duration-500" style={{ width: `${percent}%` }} />
        </div>
        {job.file_name && <p className="truncate text-xs text-muted-foreground"><bdi>{job.file_name}</bdi>{job.created_by_name && <> · <bdi>{job.created_by_name}</bdi></>}</p>}
      </div>
      <p className="text-sm text-muted-foreground">
        {undoing
          ? L("تقدر تقفل الشاشة دي وتكمّل شغلك، والتراجع هيكمّل لوحده. الاستيراد هيفضل زي ما هو لحد ما التراجع يخلص كله.",
              "You can close this window and carry on working: the undo goes on by itself. The import stays as it is until all of it is undone.")
          : L("تقدر تقفل الشاشة دي وتكمّل شغلك، والاستيراد هيكمّل لوحده. مفيش حاجة من الملف هتظهر قبل ما يخلص كله.",
              "You can close this window and carry on working: the import goes on by itself. Nothing from the file shows until all of it is done.")}
      </p>
      <Button variant="outline" onClick={onClose}>{L("اقفل وكمّل شغلك", "Close and carry on")}</Button>
    </>
  );
}
