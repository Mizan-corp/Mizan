/**
 * PAGE CONTRACT
 * Page: الكاشير، الشكل الجديد (/pos/new)
 * User: كاشير بيخدم عميل قدامه، وفي إيده قارئ باركود
 * Outcome: الأصناف تنزل سطور فاتورة، والدفع جنبها على طول
 * Primary information: خانة المسح، سطور الفاتورة (الأحدث فوق)، المطلوب، وبعد البيع الباقي للعميل
 * What the till does is hooks/useTill's, the same as /pos; an open cart is the same cart in both.
 */
import { Ellipsis, Pause } from "lucide-react";
import { useSyncExternalStore } from "react";

import { Button } from "@/components/ui";
import { Kbd } from "@/components/kit/kbd";
import { formatTime } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import { useAuth } from "@/stores/auth";
import { Ended } from "../components/till/Ended";
import { InvoiceRows } from "../components/till/InvoiceRows";
import { Nothing } from "../components/till/Nothing";
import { PaySide } from "../components/till/PaySide";
import { Phone } from "../components/till/Phone";
import { Rail } from "../components/till/Rail";
import { ScanBox } from "../components/till/ScanBox";
import { Tablet } from "../components/till/Tablet";
import { TillDialogs, useItems } from "../components/till/TillDialogs";
import { SellingIn } from "@app/components/SellingIn";
import { NoBranch } from "../components/NoBranch";
import { MissedCodes } from "../components/MissedCodes";
import { ConnectionNotice, SavedSalesChips } from "../components/SavedSales";
import { type Till, useTill } from "../hooks/useTill";
import { TILL_WORDS } from "../tillStrings";

const COUNTER = "(min-width: 1024px)", TABLET = "(min-width: 768px) and (min-height: 900px)";

/** A counter, an upright tablet or a phone: three ways to hold one till, with the same open sale. */
export default function TillPage() {
  const till = useTill({ panel: true });
  const counter = useMedia(COUNTER), tablet = useMedia(TABLET);
  if (counter) return <Counter till={till} />;
  return tablet ? <Tablet till={till} /> : <Phone till={till} />;
}

function useMedia(query: string): boolean {
  return useSyncExternalStore((changed) => { const m = matchMedia(query); m.addEventListener("change", changed); return () => m.removeEventListener("change", changed); }, () => matchMedia(query).matches);
}

function Counter({ till }: { till: Till }) {
  return (
    <div className="grid h-full min-h-0 grid-cols-[72px_minmax(0,1fr)_340px] xl:grid-cols-[88px_minmax(0,1fr)_372px] min-[1400px]:grid-cols-[88px_minmax(0,1fr)_408px]">
      <Rail onKeys={() => till.setShortcutsModalOpen(true)} />
      {till.noBranch ? <main className="col-span-2 overflow-y-auto p-6"><NoBranch title="نقطة البيع" /></main> : (<>
      <main className="flex min-h-0 min-w-0 flex-col gap-3 p-3 xl:p-4">
        <ConnectionNotice syncedAt={till.kept.data?.at} />
        {till.ended ? <Ended till={till} chips /> : <Sale till={till} />}
      </main>
      <aside className="flex min-h-0 flex-col overflow-y-auto border-s border-line bg-card px-4 py-4 xl:px-5"><PaySide till={till} /></aside>
      </>)}
      <TillDialogs till={till} />
      <SellingIn />
    </div>
  );
}

function Sale({ till }: { till: Till }) {
  const { t, tf } = useErpText(TILL_WORDS);
  const items = useItems();
  const user = useAuth((s) => s.user);
  const { cart, held, mode, shift } = till;
  return (
    <section aria-label={t("الفاتورة")} className="flex min-h-0 flex-1 flex-col rounded-2xl border border-line bg-card text-base">
      <ScanBox till={till} />
      <div className="flex-none px-3 empty:hidden"><MissedCodes codes={till.missed} onPick={till.answerMissed} onSeen={(code) => till.setMissed((m) => m.filter((x) => x.code !== code))} /></div>
      {/* The sale being recorded doesn't change under it; a scan then is told to wait. */}
      {cart.length ? <div className="contents" inert={till.paying}><InvoiceRows till={till} /></div> : <Nothing till={till} />}
      <footer inert={till.paying} className="flex flex-none flex-wrap items-center gap-2.5 border-t border-line px-3 py-2.5 ps-5">
        {!!cart.length && <b className="text-lg whitespace-nowrap">{items(cart.length)}</b>}
        <span className="min-w-0 flex-1 text-[13px] text-muted-foreground">
          {[till.branchName, user?.full_name].filter(Boolean).join(" · ")}
          {shift.data && <> · {tf("الوردية من {time}", { time: formatTime(shift.data.started_at) })}</>}
          {mode === "wholesale" && <> · <b className="text-primary">{t("سعر الجملة")}</b></>}
        </span>
        <SavedSalesChips onOpen={() => till.setQueueOpen(true)} />
        <Button variant="outline" className="h-11 text-base" disabled={!cart.length && !held.length} onClick={() => (cart.length ? till.start("hold") : till.setResumeOpen(true))}>
          <Pause className="size-5" aria-hidden />{t(cart.length || !held.length ? "علّق" : "المتعلّقة")}
          {held.length > 0 && <span className="num grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs text-primary-foreground">{held.length}</span>}<Kbd>F4</Kbd></Button>
        <Button variant="outline" className="h-11 text-base" onClick={() => till.setMoreOpen(true)}><Ellipsis className="size-5" aria-hidden />{t("المزيد")}</Button>
      </footer>
    </section>
  );
}
