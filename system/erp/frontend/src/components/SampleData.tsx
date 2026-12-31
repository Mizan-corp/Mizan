// Sample data is always said: the amber bar on every screen while there is any, with one button to
// remove it for whoever manages the settings. What the samples are called, and what the dialog says of
// them beyond their number, is their module's (`samples` in its index.ts). Rows carry SampleTag.
import { useEffect, useRef, useState } from "react";
import { FlaskConical } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/kit/alert-dialog";
import { Button } from "@/components/kit/button";
import { Skeleton } from "@/components/kit/skeleton";
import { useToast } from "@/components/ui";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { useErpText } from "@app/lib/erpStrings";
import { SAMPLES_KEY, useSampleData, type SamplePlan } from "@app/lib/samples";
import { sampleList, sampleNotes } from "./sampleCounts";
import "./sampleStrings";

export function SampleDataBar() {
  const data = useSampleData();
  const { t, tf, locale } = useErpText();
  const [open, setOpen] = useState(false);
  if (!data?.any) return null;

  const list = sampleList(locale, data.counts);
  const one = Object.values(data.counts).reduce((sum, n) => sum + n, 0) === 1;
  return (
    <section aria-label={t("بتتفرج على بيانات تجريبية.")}
             className="no-print @container basis-[34rem] border-b border-warning/40 bg-warning/15 text-sm text-foreground">
      {/* One thin line whatever the width: how much there is shows only where it fits, and the button's
          touch area is taller than the line. */}
      <div className="flex min-h-9 items-center justify-between gap-3 px-4 py-1 md:px-6">
        <p className="m-0 flex min-w-0 items-center gap-2">
          <FlaskConical aria-hidden="true" className="size-4 shrink-0 text-warning-ink" />
          <span className="truncate">
            <strong className="font-bold">{t("بتتفرج على بيانات تجريبية.")}</strong>
            {list && <span className="hidden @3xl:inline"> {tf(one ? "{list} هنا مش حقيقي." : "{list} هنا مش حقيقيين.", { list })}</span>}
          </span>
        </p>
        {data.can_remove && (
          <Button variant="outline" size="xs" onClick={() => setOpen(true)}
                  className="relative h-7 border-warning/50 bg-card px-2.5 font-bold after:absolute after:inset-x-0 after:-inset-y-2 after:content-['']">
            {t("امسح البيانات التجريبية")}
          </Button>
        )}
      </div>
      {open && <RemoveSamples onClose={() => setOpen(false)} />}
    </section>
  );
}

export function RemoveSamples({ onClose }: { onClose: () => void }) {
  const { t, tf, locale, en } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [notice, setNotice] = useState("");
  const cancel = useRef<HTMLButtonElement>(null);
  const plan = useQuery({
    queryKey: [...SAMPLES_KEY, "plan"],
    queryFn: () => api.get<SamplePlan>("/platform/samples/plan"),
    staleTime: 0,
    gcTime: 0,
    refetchOnWindowFocus: false,  // the numbers don't change under the reader; the server refuses old ones
  });
  const remove = useMutation({
    mutationFn: (token: string) => api.post("/platform/wipe-demo", { token }),
    onSuccess: done,
    onError: (e) => {
      // A refusal or an error the server answered changed nothing; without an answer it may have gone
      // through, and then the plan read again is empty.
      setNotice(t(isUnreachable(e) ? "الاتصال اتقطع وإحنا بنمسح. دي آخر أرقام وصلتنا، جرّب تاني."
        : e instanceof ApiError && e.status === 409 ? "البيانات اتغيرت وانت فاتح النافذة. دي الأرقام الجديدة، راجعها وأكّد تاني."
        : "المسح ما كملش، ومفيش حاجة اتغيرت. جرّب تاني."));
      void plan.refetch();
    },
  });
  function done() {
    toast("success", t("اتمسحت البيانات التجريبية"));
    onClose();
    void qc.invalidateQueries();
  }
  const p = plan.data;
  const gone = !!p?.empty;
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (gone) done(); }, [gone]);
  const goes = p ? sampleList(locale, p.remove) : "";
  const stays = p ? sampleList(locale, p.keep) : "";
  const notes = p ? sampleNotes(locale, p.notes) : [];
  const blocked = p && (en ? p.blocked_en ?? p.blocked : p.blocked);
  const busy = remove.isPending || plan.isFetching;

  return (
    <AlertDialog open onOpenChange={(o) => { if (!o && !remove.isPending) onClose(); }}>
      <AlertDialogContent dir={en ? "ltr" : "rtl"} initialFocus={cancel}
                          className="max-h-[calc(100svh-2rem)] overflow-y-auto text-start data-[size=default]:max-w-[calc(100vw-2rem)] data-[size=default]:sm:max-w-md">
        <AlertDialogHeader className="place-items-start text-start">
          <AlertDialogTitle className="text-lg font-bold">{t("نمسح البيانات التجريبية؟")}</AlertDialogTitle>
          <AlertDialogDescription render={<div />} className="flex flex-col gap-3 text-foreground">
            {plan.isError && !p ? (
              <div className="flex flex-wrap items-center gap-3">
                <p role="alert" className="m-0 text-destructive-ink">{t("مقدرناش نحسب اللي هيتمسح.")}</p>
                <Button variant="outline" size="sm" className="pointer-coarse:h-11" disabled={busy} onClick={() => plan.refetch()}>{t("جرّب تاني")}</Button>
              </div>
            ) : !p ? (
              <div role="status" aria-label={t("بنحسب اللي هيتمسح…")} className="w-72 max-w-full space-y-2">
                <Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-3/4" />
              </div>
            ) : (
              <>
                <p className="m-0 leading-relaxed">
                  <strong>{t("هيتمسح:")}</strong> {goes ? `${goes}.` : t("مفيش حاجة: كل البيانات التجريبية انت شغال بيها.")}
                  <br />
                  <strong>{t("هيفضل:")}</strong> {t("كل حاجة ضفتها أو بعتها بنفسك. لو بعت صنف تجريبي، الصنف بيفضل عشان فاتورتك تفضل سليمة.")}
                </p>
                {(stays || notes.length > 0) && (
                  <ul className="m-0 list-none space-y-1.5 rounded-lg bg-secondary/60 p-3 leading-relaxed">
                    {stays && <li>{tf("هيفضل من التجريبي: {list}.", { list: stays })}</li>}
                    {notes.map((note) => <li key={note}>{note}</li>)}
                  </ul>
                )}
                {blocked ? <p role="alert" className="m-0 font-medium text-destructive-ink">{blocked}</p>
                  : <p className="m-0 text-muted-foreground">{t("مش هتقدر ترجّعها بعد المسح.")}</p>}
              </>
            )}
            {notice && !blocked && <p role="alert" className="m-0 font-medium text-destructive-ink">{notice}</p>}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="flex-row justify-start border-0 bg-transparent pt-0 sm:justify-start">
          {!blocked && (
            <Button className="bg-destructive text-destructive-foreground hover:bg-destructive/90 pointer-coarse:h-11" disabled={!p || busy}
                    onClick={() => { setNotice(""); if (p) remove.mutate(p.token); }}>
              {t(remove.isPending ? "بنمسح…" : "امسح البيانات التجريبية")}
            </Button>
          )}
          <AlertDialogCancel ref={cancel} className="pointer-coarse:h-11" disabled={remove.isPending}>{t("إلغاء")}</AlertDialogCancel>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
