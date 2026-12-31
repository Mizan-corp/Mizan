// The guide as the shop's website draws it, from the form as it stands, saved or not.
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/kit/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/kit/dialog";
import { Skeleton } from "@/components/kit/skeleton";
import { ApiError } from "@/lib/api";
import { useDebounced } from "@/lib/useDebounced";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "../guidesStrings";
import { type PreviewIn, usePreview } from "../api";

export default function SitePreview({ data, className }: { data: PreviewIn; className?: string }) {
  const { t } = useErpText();
  const drawn = usePreview(useDebounced(JSON.stringify(data), 400));
  // A text the website can't hold isn't drawn either: saving it says why.
  const failed = drawn.isError && !(drawn.error instanceof ApiError && drawn.error.status === 422);
  const [last, setLast] = useState(drawn.data?.html);
  useEffect(() => { if (drawn.data) setLast(drawn.data.html); }, [drawn.data]);
  return (
    <div className={cn("flex flex-col gap-1", className)}>
      {failed && (
        <p role="alert" className="flex flex-wrap items-center gap-x-3 text-[13px]">
          {t("معرفناش نجيب شكله على الموقع.")}
          <Button variant="link" className="h-11 px-0 text-[13px] underline md:h-9" onClick={() => void drawn.refetch()}>{t("جرّب تاني")}</Button>
        </p>
      )}
      {(last || !failed) && (
        <div className="relative min-h-0 flex-1 overflow-hidden rounded-2xl border border-border bg-card">
          {last ? <Page html={last} title={t("شكله على الموقع")} /> : <Skeleton className="size-full rounded-none" />}
        </div>
      )}
    </div>
  );
}

/** What comes next is laid out unseen and then takes its place, scrolled where it was, so nothing blinks while one types. */
function Page({ html, title }: { html: string; title: string }) {
  const [pages, setPages] = useState([{ id: 0, html, ready: false }]);
  const count = useRef(0), frames = useRef(new Map<number, HTMLIFrameElement>());
  useEffect(() => {
    setPages((old) => (old[old.length - 1].html === html ? old : [...old.filter((p) => p.ready).slice(-1), { id: ++count.current, html, ready: false }]));
  }, [html]);
  const showing = pages.find((p) => p.ready);

  const loaded = (id: number, frame: HTMLIFrameElement) => {
    const doc = frame.contentDocument;
    if (!doc) return;
    // Its links and forms lead nowhere from here, except to a part of the page itself.
    doc.addEventListener("click", (e) => {
      const to = (e.target as Element | null)?.closest?.("a")?.getAttribute("href");
      if (to === undefined || to === null) return;
      e.preventDefault();
      if (to.startsWith("#")) doc.getElementById(to.slice(1))?.scrollIntoView();
    }, true);
    doc.addEventListener("submit", (e) => e.preventDefault(), true);
    const before = showing && frames.current.get(showing.id)?.contentWindow;
    if (before) frame.contentWindow?.scrollTo(0, before.scrollY);
    setPages((old) => old.filter((p) => p.id >= id).map((p) => (p.id === id ? { ...p, ready: true } : p)));
  };
  return (
    <>
      {!showing && <Skeleton className="size-full rounded-none" />}
      {pages.map((p) => (
        <iframe key={p.id} title={title} srcDoc={p.html} sandbox="allow-same-origin" aria-hidden={p !== showing || undefined}
                ref={(el) => { if (el) frames.current.set(p.id, el); else frames.current.delete(p.id); }}
                onLoad={(e) => loaded(p.id, e.currentTarget)}
                className={cn("absolute inset-0 size-full border-0", p !== showing && "invisible")} />
      ))}
    </>
  );
}

/** The same where there is no room beside the form. */
export function PreviewDialog({ data, onClose }: { data: PreviewIn; onClose: () => void }) {
  const { t } = useErpText();
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent showCloseButton={false} className="flex h-[84dvh] flex-col gap-3 p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] max-sm:top-auto max-sm:bottom-0 max-sm:w-full max-sm:max-w-none max-sm:translate-y-0 max-sm:rounded-b-none sm:max-w-md">
        <DialogHeader><DialogTitle className="text-[13px] font-medium text-muted-foreground">{t("كده هيبان للزبون")}</DialogTitle></DialogHeader>
        <SitePreview data={data} className="min-h-0 flex-1" />
        <Button variant="outline" className="h-11 w-full" onClick={onClose}>{t("كمّل كتابة")}</Button>
      </DialogContent>
    </Dialog>
  );
}
