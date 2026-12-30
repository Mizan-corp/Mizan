// «اقفل الموقع»: the owner closes the site for a while and opens it again (/site/closed). Visitors then find one plain
// page, and nothing on the site takes an order. What is published, and the orders already in, stay as they are.
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { DoorClosed, DoorOpen } from "lucide-react";
import {
  AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from "@/components/kit/alert-dialog";
import { Button } from "@/components/kit/button";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t } from "@app/platform/site/simple/simpleStrings";
import { LIVE } from "./api";

const TOUCH = "h-11 px-4 md:h-9 md:px-3";
const KEY = ["website", "closed"];

export function useSiteClosed(): boolean {
  return useQuery({ queryKey: KEY, queryFn: () => api.get<{ closed: boolean }>("/site/closed"), ...LIVE }).data?.closed ?? false;
}

function useChange(onDone?: () => void) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (closed: boolean) => api.put<{ closed: boolean }>("/site/closed", { closed }),
    onSuccess: (now) => { qc.setQueryData(KEY, now); onDone?.(); },
  });
}

/** Said first on the page while the site is closed, to whoever opens it. */
export function SiteClosedNote({ url }: { url: string }) {
  useUILang();
  const may = useAuth((s) => s.can)("site.settings");
  const open = useChange();
  return (
    <section aria-labelledby="website-closed-title" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <div className="min-w-0 flex-1 basis-72">
        <h2 id="website-closed-title" className="flex items-center gap-2 text-base font-semibold">
          <DoorClosed aria-hidden="true" className="size-5 shrink-0" />
          {t("موقعك مقفول دلوقتي")}
        </h2>
        <p className="m-0 text-sm text-muted-foreground">
          {t("الزوار بيلاقوا إن الموقع مقفول، ومحدش يقدر يطلب منه.")}{" "}
          <a href={url} target="_blank" rel="noopener noreferrer" className="font-medium text-foreground underline underline-offset-4">{t("شوف اللي بيظهر لهم")}</a>
        </p>
        {!may && <p className="m-0 text-sm">{t("صاحب المحل هو اللي يقدر يفتحه.")}</p>}
        {open.isError && <p role="alert" className="m-0 text-sm text-destructive">{t("الموقع لسه مقفول. حاول تاني.")}</p>}
      </div>
      {may && (
        <Button type="button" className={TOUCH} disabled={open.isPending} onClick={() => open.mutate(false)}>
          <DoorOpen data-icon="inline-start" aria-hidden="true" />
          {t("افتح الموقع للزوار")}
        </Button>
      )}
    </section>
  );
}

/** Last on the page while the site is open. */
export function CloseSite() {
  useUILang();
  const [asked, setAsked] = useState(false);
  const stay = useRef<HTMLButtonElement>(null);
  const close = useChange(() => setAsked(false));
  const en = getUILang() === "en";
  return (
    <section aria-labelledby="website-close-title" className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-card px-4 py-3">
      <div className="min-w-0 flex-1 basis-72">
        <h2 id="website-close-title" className="text-base font-semibold">{t("قفل الموقع مؤقتًا")}</h2>
        <p className="m-0 text-sm text-muted-foreground">{t("لو في إجازة أو جرد: الزوار يلاقوا إن الموقع مقفول لحد ما تفتحه.")}</p>
      </div>
      <Button type="button" variant="outline" className={TOUCH} onClick={() => { close.reset(); setAsked(true); }}>
        <DoorClosed data-icon="inline-start" aria-hidden="true" />
        {t("اقفل الموقع")}
      </Button>
      <AlertDialog open={asked} onOpenChange={(o) => { if (!o && !close.isPending) setAsked(false); }}>
        <AlertDialogContent dir={en ? "ltr" : "rtl"} initialFocus={stay} className="text-start data-[size=default]:max-w-[calc(100vw-2rem)] data-[size=default]:sm:max-w-md">
          <AlertDialogHeader className="place-items-start text-start">
            <AlertDialogTitle className="text-lg font-bold">{t("تقفل الموقع؟")}</AlertDialogTitle>
            <AlertDialogDescription render={<div />} className="flex flex-col gap-3 text-foreground">
              <p className="m-0 leading-relaxed"><strong>{t("هيقف:")}</strong> {t("الزوار مش هيشوفوا صفحات الموقع، ومحدش هيقدر يطلب منه أو يبعتلك رسالة.")}</p>
              <p className="m-0 leading-relaxed"><strong>{t("هيفضل:")}</strong> {t("صفحاتك ومنتجاتك والطلبات اللي وصلت قبل كده، كلها زي ما هي.")}</p>
              <p className="m-0 leading-relaxed text-muted-foreground">{t("تقدر تفتحه تاني في أي وقت.")}</p>
              {close.isError && <p role="alert" className="m-0 font-medium text-destructive-ink">{t("الموقع لسه مفتوح. حاول تاني.")}</p>}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="flex-row justify-start border-0 bg-transparent pt-0 sm:justify-start">
            <Button type="button" className={TOUCH} disabled={close.isPending} onClick={() => close.mutate(true)}>{t("اقفل الموقع")}</Button>
            <AlertDialogCancel ref={stay} className={TOUCH} disabled={close.isPending}>{t("سيبه مفتوح")}</AlertDialogCancel>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}
