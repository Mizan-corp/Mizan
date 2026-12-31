// The home's three cards of repairs (manifest "widgets"): every open ticket is counted in one of them, and a card opens
// the list with the tickets it counted. On a phone they are three rows of one card (index.ts "phoneRows").
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, MessageCircleQuestion, PackageCheck, Wrench, type LucideIcon } from "lucide-react";
import { Num } from "@/components/app/shared";
import { Skeleton } from "@/components/kit/skeleton";
import { api } from "@/lib/api";
import { cn } from "@/lib/utils";
import { SampleTag } from "@app/components/SampleTag";
import { KpiCard } from "@app/framework/widgets";
import { counted, type CountForms } from "@app/lib/countForm";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useSampleData } from "@app/lib/samples";
import { useTenantNav } from "@app/lib/tenant";
import type { OpenIn } from "./api";
import { HOME_WORDS } from "./homeWords";
import { OPEN_IN } from "./ticketView";

addErpStrings(HOME_WORDS);

const useOpenTickets = () =>
  useQuery({ queryKey: ["repairs", "open"], queryFn: () => api.get<Record<OpenIn, number>>("/repairs/tickets/open") });

function Card({ of, icon, none }: { of: OpenIn; icon: LucideIcon; none: string }) {
  const { t, en } = useErpText();
  const { tenantTo } = useTenantNav();
  const open = useOpenTickets();
  const count = open.data?.[of] ?? 0;
  const sample = !!useSampleData()?.records?.repair_tickets?.length && count > 0;
  const name = t(OPEN_IN[of]), to = tenantTo(`/repairs?now=${of}`);
  const Arrow = en ? ChevronRight : ChevronLeft;
  const figure = (look: string) => open.isLoading ? <Skeleton className="h-8 w-20 max-sm:h-6 max-sm:w-8" />
    : open.isError ? <span className="text-xs text-destructive-ink">{t("تعذر التحميل")}</span>
      : <span className={cn("num font-mono font-black tracking-tight text-foreground", look)}><Num value={count} /></span>;
  const row = "flex min-h-13 items-center gap-3 px-4 py-2 text-sm font-medium text-foreground";
  const cells = <><span className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">{name}<SampleTag show={sample} /></span>{figure("text-xl")}<Arrow aria-hidden="true" className={cn("size-4 shrink-0 text-muted-foreground", !count && "invisible")} /></>;
  return (
    <>
      <div className="sm:hidden">
        {count ? <Link to={to} className={cn(row, "outline-none active:bg-secondary focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset")}>{cells}</Link>
          : <div className={row}>{cells}</div>}
      </div>
      <div className="h-full max-sm:hidden">
        <KpiCard label={name} icon={icon} sample={sample} footer={open.data && (count
          ? <Link to={to} className="font-medium text-primary hover:underline">{t("اعرضها ←")}</Link>
          : t(none))}>
          {figure("text-3xl")}
        </KpiCard>
      </div>
    </>
  );
}

type Waits = { ar: CountForms; en: readonly [one: string, more: string] };
const PICKUP: Waits = { ar: ["جهاز واحد جاهز ومستني صاحبه.", "جهازين جاهزين ومستنيين أصحابهم.", "{n} أجهزة جاهزة ومستنية أصحابها.", "{n} جهاز جاهز ومستني صاحبه."],
  en: ["1 device is ready and waiting for its owner.", "{n} devices are ready and waiting for their owners."] };
const REPLY: Waits = { ar: ["جهاز واحد مستني رد صاحبه على السعر.", "جهازين مستنيين رد أصحابهم على السعر.", "{n} أجهزة مستنية رد أصحابها على السعر.", "{n} جهاز مستني رد صاحبه على السعر."],
  en: ["1 device is waiting for its owner’s reply to the price.", "{n} devices are waiting for their owners’ reply to the price."] };
const BENCH: Waits = { ar: ["جهاز واحد مستنيك في الورشة.", "جهازين مستنيينك في الورشة.", "{n} أجهزة مستنياك في الورشة.", "{n} جهاز مستنيك في الورشة."],
  en: ["1 device is waiting for you in the workshop.", "{n} devices are waiting for you in the workshop."] };

/** What waits on the tickets page, for a role that starts there: hand over first, then ask for replies, then repair. */
export function Waiting() {
  const { t, en } = useErpText();
  const open = useOpenTickets().data;
  if (!open) return null;
  const [n, waits] = ([[open.ready, PICKUP], [open.answer, REPLY], [open.workshop, BENCH]] as const).find(([count]) => count > 0) ?? [0, null];
  if (!waits) return <>{t("مفيش حاجة مستنياك دلوقتي.")}</>;
  return <>{en ? waits.en[n === 1 ? 0 : 1].replace("{n}", String(n)) : counted(n, waits.ar)}</>;
}

export const Ready = () => <Card of="ready" icon={PackageCheck} none="مفيش جهاز مستني صاحبه." />;
export const Answer = () => <Card of="answer" icon={MessageCircleQuestion} none="مفيش سعر مستني رد." />;
export const Workshop = () => <Card of="workshop" icon={Wrench} none="مفيش أجهزة في الورشة." />;
