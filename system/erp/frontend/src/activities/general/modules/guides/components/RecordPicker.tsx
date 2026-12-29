// Choosing the service or product a guide leads to: what is on the website now, by name.
import { useState } from "react";
import { Check, Headset, Package } from "lucide-react";
import { SearchField } from "@/components/app/shared";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Skeleton } from "@/components/kit/skeleton";
import { ErrorBox } from "@/components/ui";
import { useDebounced } from "@/lib/useDebounced";
import { cn } from "@/lib/utils";
import Choices from "@app/components/Choices";
import { useErpText } from "@app/lib/erpStrings";
import "../guidesStrings";
import { type GuideRecord, type Source, useRecords } from "../api";
import { dirOf, photoSrc } from "../lib";

export function RecordPicture({ record, className }: { record: { kind: string; photo: string | null }; className?: string }) {
  const src = photoSrc(record.photo), Icon = record.kind === "service" ? Headset : Package;
  return (
    <span className={cn("grid size-12 shrink-0 place-items-center overflow-hidden rounded-lg border border-border bg-secondary/50 text-primary", className)}>
      {src ? <img src={src} alt="" className="size-full object-contain" /> : <Icon className="size-5" aria-hidden />}
    </span>
  );
}

export default function RecordPicker({ sources, current, onPick, onClose }: {
  sources: Source[]; current: GuideRecord | null; onPick: (record: GuideRecord) => void; onClose: () => void;
}) {
  const { t, en, named, lang } = useErpText();
  const [source, setSource] = useState(sources.find((s) => s.id === current?.source)?.id ?? sources[0]?.id ?? "");
  const [typed, setTyped] = useState("");
  const found = useRecords(source, useDebounced(typed.trim(), 250));
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="flex max-h-[min(38rem,86dvh)] flex-col gap-0 p-0 max-sm:top-auto max-sm:bottom-0 max-sm:h-[84dvh] max-sm:max-h-none max-sm:w-full max-sm:max-w-none max-sm:translate-y-0 max-sm:rounded-b-none sm:max-w-xl">
        <DialogHeader className="px-5 pt-5 pb-3"><DialogTitle>{t("الدليل ده بيوصّل لإيه؟")}</DialogTitle></DialogHeader>
        <div className="flex flex-wrap items-center gap-3 border-b border-border px-5 pb-4">
          <SearchField value={typed} onChange={setTyped} placeholder={t("دوّر بالاسم")} label={t("دوّر بالاسم")} className="sm:w-auto sm:flex-1" />
          {sources.length > 1 && (
            <Choices label={t("النوع")} picked={source} options={sources.map((s) => ({ id: s.id, name: named(s.name, s.name_en) }))} onPick={(id) => { if (id) setSource(id); }} />
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {found.isPending ? <div className="space-y-3 p-5" aria-busy="true">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
            : found.isError ? <div className="p-5"><ErrorBox message={(found.error as Error).message} onRetry={() => found.refetch()} /></div>
            : !found.data.items.length ? (
              <div className="grid justify-items-center gap-1 px-5 py-12 text-center">
                <p className="font-semibold">{t("مفيش حاجة بالاسم ده")}</p>
                <p className="text-sm text-muted-foreground">{t("جرّب اسم تاني.")}</p>
              </div>
            ) : (
              <ul>
                {found.data.items.map((r) => {
                  const name = named(r.name, r.name_en), now = r.id === current?.id && r.source === current.source;
                  return (
                    <li key={r.id} className="border-b border-border last:border-0">
                      <button type="button" aria-current={now || undefined} onClick={() => onPick(r)}
                              className="flex min-h-16 w-full items-center gap-3 px-5 py-2.5 text-start hover:bg-secondary/60 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring">
                        <RecordPicture record={r} />
                        <span className="min-w-0 flex-1">
                          <span className="block font-medium"><bdi lang={lang(name)} dir={dirOf(name)}>{name}</bdi></span>
                          <span className="block text-[13px] text-muted-foreground">{(en ? r.price_en : r.price) ?? ""}</span>
                        </span>
                        {now && <Check className="size-5 shrink-0 text-primary" aria-hidden />}
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
        </div>
        <p className="border-t border-border px-5 py-3 text-[13px] text-muted-foreground max-sm:pb-[calc(0.75rem+env(safe-area-inset-bottom))]">{t("هنا اللي معروض على موقعك بس.")}</p>
      </DialogContent>
    </Dialog>
  );
}
