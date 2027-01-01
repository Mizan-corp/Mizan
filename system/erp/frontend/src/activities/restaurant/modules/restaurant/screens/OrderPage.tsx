// Taking an order, on a waiter's phone or at the counter. What is new is apart from what the kitchen has, and goes with one
// button. Until the server says it arrived, it stays here and says so.
import { useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ChevronDown, ChevronUp } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { ApiError, isUnreachable } from "@/lib/api";
import { Button, ConfirmDialog, ErrorBox, Spinner, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { D } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { noteConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { useFeature, useRoleScreens } from "@app/lib/nav";
import { useTenantNav } from "@app/lib/tenant";
import { LATE } from "@app/platform/printing/api";
import { CallOutBox, SentCallOut } from "../components/CallOut";
import { CancelLine } from "../components/CancelLine";
import { BillDiscount, useGive } from "../components/BillDiscount";
import { NextStep, useMayPay } from "../components/NextStep";
import { OptionsSheet } from "../components/OptionsSheet";
import { OrderMenu } from "../components/OrderMenu";
import { type Owing, Pay, PayButton, useOwing } from "../components/Pay";
import { PrintBill } from "../components/PrintBill";
import { Shares, useNewest, useOwedBack } from "../components/Shares";
import { Split } from "../components/Split";
import { beside, filled, mainButton, outlined, plain, QtyStep, SentLines, Stale, useLineWords, useOrderWords, wide } from "../components/orderParts";
import { useCounts } from "../components/setupParts";
import { TillSheet } from "@activities/general/modules/pos/components/till/TillSheet";
import { add, bodyOf, type Draft, type DraftLine, mend, step, totalOf, tried, useDraft, without } from "../draft";
import { liveKeys, type Order, type OrderLine, ordersApi, type Unsent, useHalls, useMenu, useOrders, useStations } from "../ordersApi";
import type { Dish, HallTable, Menu } from "../setupApi";

const WHY: Record<Unsent["why"], string> = {
  gone: "مبقاش في المنيو", sold_out: "خلص", no_price: "من غير سعر", options: "اختياراته اتغيّرت، ضيفه من جديد", price: "سعره بقى {price}", sample: "صنف من المنيو المثال",
};

function NewLines({ lines, unsent, loud, onStep }: { lines: DraftLine[]; unsent: Unsent[]; loud: boolean; onStep: (id: string, by: number) => void }) {
  const { tf } = useErpText();
  const line = useLineWords();
  return (
    <ul className="divide-y divide-border/70">
      {lines.map((x) => {
        const why = unsent.find((u) => u.id === x.id);
        const more = line.under(x.picked, x.note);
        return (
          <li key={x.id} className="flex flex-col gap-1.5 py-2.5">
            <span className="flex items-start gap-3">
              {x.tried && <b className={cn("num min-w-6 text-center", loud && "text-2xl")}>{x.qty}</b>}
              <span className="min-w-0 flex-1">
                <span className={cn("block font-medium wrap-break-word", loud && "text-2xl font-bold")}><bdi>{line.dish(x)}</bdi></span>
                {more && <span className={cn("block text-muted-foreground wrap-break-word", loud ? "text-lg" : "text-sm")}><bdi>{more}</bdi></span>}
                {why && <span className="block text-sm font-medium text-destructive-ink">{tf(WHY[why.why], { price: plain(why.price ?? 0) })}</span>}
              </span>
              <span className="num font-semibold">{plain(D(x.price).times(x.qty).toFixed(2))}</span>
            </span>
            {!x.tried && <QtyStep value={x.qty} name={line.dish(x)} onStep={(by) => onStep(x.id, by)} />}
          </li>
        );
      })}
    </ul>
  );
}

function Writing({ branch, menu, order, table, at, now, reachable, kitchen }: {
  branch: string; menu: Menu; order: Order | null; table: HallTable | null; at: string; now: string; reachable: boolean; kitchen: boolean;
}) {
  const { t, tf } = useErpText();
  const words = useOrderWords();
  const line = useLineWords();
  const { dishes } = useCounts();
  const { toast } = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const mayCancel = useAuth((s) => s.can("restaurant:cancel"));
  const { draft, change, clear } = useDraft(branch, at);
  const [asking, setAsking] = useState<Dish | null>(null);
  const [cancelling, setCancelling] = useState<OrderLine | null>(null);
  const [open, setOpen] = useState(false);
  const [unsent, setUnsent] = useState<Unsent[]>([]);
  const [samples, setSamples] = useState<"send" | "pay" | null>(null);
  const pays = useMayPay();
  const owing = useOwing();
  const [paying, setPaying] = useState<Owing | null>(null);
  const [splitting, setSplitting] = useState<Order | null>(null);
  const newest = useNewest(branch);

  const title = order ? words.title(order) : table ? tf("ترابيزة {name}", { name: table.name }) : t("تيك أواي جديد");
  const people = draft.people ?? order?.people;
  const sub = beside(people && words.people(people), order?.waiter && tf("الويتر {name}", { name: order.waiter }));
  const hall = () => navigate(tenantTo("/restaurant/tables"), { state: { pick: table?.id ?? order?.id } });
  const fresh = () => qc.invalidateQueries({ queryKey: liveKeys.orders(branch) });
  const leave = async (said: string) => { toast("success", said); await fresh(); hall(); };

  const owed = useOwedBack({ order, onNewest: newest, onDone: (said) => void leave(said) });

  const send = useMutation({
    networkMode: "always",
    mutationFn: ({ lines, yes }: { lines: Draft; yes: boolean }) => ordersApi.send(bodyOf(lines, branch, table?.id ?? null, order?.id ?? null, yes)),
    onSuccess: async (sent) => {
      clear();
      noteConnection(true);
      void qc.invalidateQueries({ queryKey: LATE });
      await leave(tf(kitchen ? "{name}: الطلب وصل المطبخ" : "{name}: الطلب اتسجّل", { name: words.title(sent) }));
    },
    onError: (e, { lines }) => {
      setOpen(true);
      if (isUnreachable(e)) return noteConnection(false);
      change(() => lines); // a clear no: what had never been tried can be changed again
      refused(e, "send");
    },
  });
  const refused = (e: Error, asked: "send" | "pay") => {
    const why = e instanceof ApiError && (e.body as { lines?: Unsent[] } | undefined)?.lines;
    if (!why) return toast("error", e.message);
    setUnsent(why);
    setSamples(why.every((u) => u.why === "sample") ? asked : null);
  };
  /** A takeaway is paid as it is ordered: what it comes to is asked first, and the kitchen gets it with the money. */
  const price = useMutation({
    mutationFn: async ({ lines, yes }: { lines: Draft; yes: boolean }) => {
      const body = bodyOf(lines, branch, null, null, yes);
      return owing.ofNew(body, lines.lines, await ordersApi.price(body));
    },
    onSuccess: setPaying,
    onError: (e) => { setOpen(true); refused(e as Error, "pay"); },
  });
  const payNew = (lines: Draft, yes = false) => { setUnsent([]); change(() => lines); price.mutate({ lines, yes }); };
  const go = (lines: Draft, yes = false) => {
    setUnsent([]);
    change(() => tried(lines));
    send.mutate({ lines, yes });
  };
  const rest = mend(draft, unsent);

  const n = draft.lines.length;
  const last = draft.lines[n - 1];
  const waiting = !send.isPending && draft.lines.some((x) => x.tried);
  const sent = order?.lines.filter((x) => x.state !== "cancelled") ?? [];
  const wrong = unsent.some((u) => u.why !== "sample");
  const put = (d: Dish) => {
    setPaying(null);
    setSplitting(null);
    if (d.sizes.length || d.groups.some((id) => menu.groups.some((g) => g.id === id && g.choices.length))) return setAsking(d);
    change((x) => add(x, d, menu.groups, { size: null, options: [], note: "", qty: 1 }));
  };
  const onStep = (id: string, by: number) => { setPaying(null); setUnsent((u) => u.filter((x) => x.id !== id)); change((x) => step(x, id, by)); };

  const lists = (
    <>
      {waiting && <p role="alert" className="mt-2 rounded-lg bg-destructive/10 p-3 font-medium text-destructive-ink">{kitchen ? t("لسه ما وصلش المطبخ. ابعته تاني، أو قوله للمطبخ.") : t("لسه ما اتسجّلش. جرّب تاني.")}</p>}
      {n > 0 && <><h3 className="pt-3 text-sm font-medium text-muted-foreground">{t("جديد")}</h3><NewLines lines={draft.lines} unsent={unsent} loud={waiting} onStep={onStep} /></>}
      {order && order.lines.length > 0 && <>{owed.box ?? <Shares order={order} onNewest={newest} />}<h3 className="pt-3 text-sm font-medium text-muted-foreground">{kitchen ? t("عند المطبخ") : t("على الطلب")}</h3><SentLines lines={order.lines} shares={order.shares} onCancel={mayCancel && !order.paid ? setCancelling : undefined} othersCan={!mayCancel && !order.paid} /></>}
    </>
  );
  const callOut = order ? order.kind !== "table" && <SentCallOut key={order.call_out} order={order} branch={branch} />
    : !table && <CallOutBox value={draft.call_out ?? ""} disabled={draft.lines.some((x) => x.tried)} onChange={(call_out) => change((d) => ({ ...d, call_out }))} />;
  const first = pays && !order && !table && !waiting && !send.isPending; // a new takeaway, at the counter
  const later = first && n > 0;
  const mended = wrong ? rest : draft;
  const give = useGive(branch, order ?? null);
  const sendButton = (
    <button type="button" className={cn(mainButton, n > 0 && (first ? cn(outlined, "min-h-12 border text-base lg:min-h-12 lg:text-base") : filled))} disabled={!n || send.isPending || (wrong && !rest.lines.length)} onClick={() => go(wrong ? rest : draft)}>
      {send.isPending && <Spinner />}
      {waiting ? t("ابعت تاني") : wrong ? (rest.lines.length === n ? t("ابعت بالسعر الجديد") : t("ابعت الباقي")) : first ? t("ابعته ويدفع بعدين") : kitchen ? t("ابعت للمطبخ") : t("سجّل الطلب")}
    </button>
  );
  const button = (phone: boolean) => !n && order ? <>
      {(!phone || open) && !order.paid && (!owed.box || order.discount) && <BillDiscount before={order.before} discount={order.discount} old={pays ? order.bill_old : null} onGive={give} />}
      {phone && open && pays && !order.paid && <PrintBill order={order} onAsked={() => void fresh()} className="h-12" />}
      {owed.button ?? <NextStep order={order} onPay={(split) => (split ? setSplitting(order) : setPaying(owing.ofOrder(order)))} onDone={(said) => void leave(said)} />}
    </> : first ? <>
      {later && (!phone || open) && sendButton}
      <PayButton total={totalOf(mended.lines)} disabled={!mended.lines.length || price.isPending} onClick={() => payNew(mended)} />
    </> : sendButton;
  const live = paying && !paying.send && order && !order.paid ? owing.ofOrder(order) : paying;
  const stop = () => { setPaying(null); setSplitting(null); };
  const taking = splitting ? (
    <Split key={splitting.id} order={order && !order.paid ? order : splitting} title={title} inSheet={!wide()} branch={branch} onBack={stop} onPaid={() => void fresh()} onChanged={() => void fresh()} onClose={() => { stop(); hall(); }} />
  ) : live && (
    <Pay key={live.id} owing={live} title={title} inSheet={!wide()} branch={branch} onBack={() => setPaying(null)}
         onPaid={(paid) => { if (paying?.send) { change((d) => without(d, paid.order.lines)); void qc.invalidateQueries({ queryKey: LATE }); } void fresh(); }} onChanged={(lost) => { if (lost && paying?.send) change(tried); void fresh(); }}
         onUnsent={(why, message) => { setPaying(null); setUnsent(why); setOpen(true); toast("error", message); }} onClose={() => { setPaying(null); hall(); }} />
  );
  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] flex-col max-lg:-mx-4 max-lg:-my-6 md:max-lg:-mx-6 lg:grid lg:min-h-0 lg:grid-cols-[minmax(0,1fr)_24rem] lg:items-start lg:gap-4">
      <div className="flex min-w-0 flex-1 flex-col">
        {!reachable && <Stale said="مفيش نت. اللي قدامك لحد {time}." now={now} />}
        <OrderMenu menu={menu} draft={draft} onAdd={put} onStep={onStep} head={
          <>
            <Button variant="ghost" type="button" className="size-11 shrink-0 px-0!" aria-label={t("ارجع للصالة")} onClick={hall}><ArrowRight className="size-6 ltr:rotate-180" /></Button>
            <h1 className="min-w-0 max-w-[45%] shrink-0 leading-tight font-bold lg:hidden"><span className="block truncate">{title}</span>{(people || order?.call_out) && <small className="block truncate font-normal text-muted-foreground">{order?.call_out ? <bdi>{order.call_out}</bdi> : words.people(people!)}</small>}</h1>
          </>} />
      </div>

      <aside aria-label={title} className="flex h-[calc(100dvh-7.5rem)] flex-col rounded-xl border border-border bg-card p-4 max-lg:hidden">
        {taking && wide() ? taking : <>
        <header className="border-b border-border pb-3"><h2 className="text-xl font-bold">{title}</h2>{sub && <p className="text-sm text-muted-foreground">{sub}</p>}</header>
        <div className="min-h-0 flex-1 overflow-y-auto">{lists}{!n && !order && <p className="py-10 text-center text-muted-foreground">{t("دوس على الأصناف اللي طلبوها.")}</p>}</div>
        {n > 0 && <p className="flex justify-between py-3 font-semibold"><span>{t("الجديد")}</span><span className="num">{plain(totalOf(draft.lines))}</span></p>}
        {callOut && <div className="pb-3">{callOut}</div>}
        <div className="flex flex-col gap-2">{button(false)}</div>
        </>}
      </aside>

      <div className="sticky bottom-0 z-20 flex max-h-[80dvh] flex-col gap-2 rounded-t-2xl bg-card px-3 pt-2 pb-3 shadow-[0_-8px_24px_rgb(0_0_0/0.12)] lg:hidden">
        <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="flex min-h-13 items-center gap-3 rounded-lg px-1.5 text-start outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40">
          <span className="min-w-0 flex-1">
            <b className="block truncate">{n ? <><bdi className="num">{last.qty}</bdi> × <bdi>{line.dish(last)}</bdi></> : t("الطلب")}</b>
            <small className="block text-muted-foreground">{n ? tf("{dishes} لسه ما اتبعتش", { dishes: dishes(n) }) : sent.length ? tf(kitchen ? "{dishes} عند المطبخ" : "{dishes} على الطلب", { dishes: dishes(sent.length) }) : t("لسه فاضي")}</small>
          </span>
          {open ? <ChevronDown className="size-6" aria-hidden /> : <ChevronUp className="size-6" aria-hidden />}
        </button>
        {open && <div className="min-h-0 overflow-y-auto px-1.5">{lists}</div>}
        {(order || n > 0) && callOut && <div>{callOut}</div>}
        {button(true)}
      </div>
      {taking && !wide() && <TillSheet open onClose={stop} title={title}>{taking}</TillSheet>}

      {asking && <OptionsSheet dish={asking} groups={menu.groups} onClose={() => setAsking(null)} onAdd={(picks) => { change((x) => add(x, asking, menu.groups, picks)); setAsking(null); }} />}
      {cancelling && order && <CancelLine order={order} line={cancelling} onDone={fresh} onClose={() => setCancelling(null)} />}
      <ConfirmDialog open={!!samples} onClose={() => setSamples(null)} danger={false} title={t("تبيع من المنيو المثال؟")} message={t("الأصناف دي وأسعارها مثال، مش منيو محلك. الطلب هيتسجل بيها.")}
                     confirmLabel={t("أيوه، ابعت")} onConfirm={() => { setSamples(null); (samples === "pay" ? payNew : go)(draft, true); }} />
    </div>
  );
}

export default function OrderPage() {
  const { t } = useErpText();
  const { kind, id } = useParams();
  const { branchId, noBranch } = useBranch();
  const screens = useRoleScreens();
  const tables = useFeature("restaurant.tables", branchId);
  if (noBranch) return <ErrorBox message={t("محدش حدد لك فرع. اطلبه من المدير.")} />;
  if (!branchId || screens.isPending) return <Skeleton className="h-96 w-full rounded-xl" />;
  return <Loaded key={`${branchId}/${kind}/${id}`} branch={branchId} kind={kind} id={id} tables={tables} />;
}

function Loaded({ branch, kind, id, tables }: { branch: string; kind: string | undefined; id: string | undefined; tables: boolean }) {
  const { t } = useErpText();
  const { tenantTo } = useTenantNav();
  const navigate = useNavigate();
  const menu = useMenu(branch);
  const stations = useStations(branch);
  const orders = useOrders(branch);
  const halls = useHalls(branch, tables && kind === "table");
  const failed = [menu, stations, orders, halls].find((q) => q.isError && !q.data);
  if (failed) return <ErrorBox message={(failed.error as Error).message} onRetry={() => void failed.refetch()} />;
  if (!menu.data || !stations.data || !orders.data || (tables && kind === "table" && !halls.data)) return <Skeleton className="h-96 w-full rounded-xl" />;
  const table = kind === "table" ? halls.data?.halls.flatMap((h) => h.tables).find((x) => x.id === id) ?? null : null;
  const order = orders.data.orders.find((o) => (kind === "table" ? o.table_id === id : o.id === id)) ?? null;
  if (kind !== "new" && !table && !order) {
    return (
      <div className="flex flex-col items-center gap-4 py-16 text-center">
        <p className="text-lg font-semibold">{kind === "table" ? t("الترابيزة دي مش موجودة.") : t("الطلب ده اتقفل.")}</p>
        <Button type="button" className="h-11" onClick={() => navigate(tenantTo("/restaurant/tables"))}>{t("ارجع للصالة")}</Button>
      </div>
    );
  }
  return <Writing branch={branch} menu={menu.data} order={order} table={table} at={id ?? "new"} now={orders.data.now} reachable={orders.reachable}
                  kitchen={!stations.data.stations.length || stations.data.stations.some((s) => s.how !== "none")} />;
}
