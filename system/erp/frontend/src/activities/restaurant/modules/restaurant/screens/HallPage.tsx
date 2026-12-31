// The dining room: every table and what it needs, and the takeaway orders. Beside it, the order of the one picked.
import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { Plus, ShoppingBag } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { Button, ErrorBox, useToast } from "@/components/ui";
import { cn } from "@/lib/utils";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { useErpText } from "@app/lib/erpStrings";
import { useFeature, useRoleScreens } from "@app/lib/nav";
import { useTenantNav } from "@app/lib/tenant";
import { SentCallOut } from "../components/CallOut";
import { CancelLine } from "../components/CancelLine";
import { BillDiscount, useGive } from "../components/BillDiscount";
import { NextStep, useMayPay } from "../components/NextStep";
import { Pay, useOwing } from "../components/Pay";
import { PrintBill } from "../components/PrintBill";
import { Shares, useNewest, useOwedBack } from "../components/Shares";
import { Split } from "../components/Split";
import { beside, filled, mainButton, plain, SentLines, Stale, Tab, Tabs, useOrderWords, wide } from "../components/orderParts";
import { Idle, useCounts } from "../components/setupParts";
import { setPeople } from "../draft";
import { liveKeys, type Order, type OrderLine, useHalls, useOrders } from "../ordersApi";
import type { HallTable } from "../setupApi";
import { leftOf } from "../split";

const OUT = "out";

const LOOK = {
  free: "border-dashed text-muted-foreground",
  busy: "",
  ready: "border-success/50 bg-success/12 text-success-ink",
  bill: "border-warning bg-warning-loud text-warning-ink",
};
const partly = (o: Order | undefined) => !!o && !o.paid && o.shares.length > 0;
const look = (o: Order | undefined) => (!o ? "free" : o.state === "bill" || partly(o) ? "bill" : o.state === "ready" ? "ready" : "busy");

function Tile({ table, order, now, on, onPick }: { table: HallTable; order: Order | undefined; now: string; on: boolean; onPick: () => void }) {
  const { t, tf } = useErpText();
  const left = partly(order) ? leftOf(order!) : null;
  const { chairs } = useCounts();
  const words = useOrderWords();
  const is = look(order);
  const time = order && words.since(order.opened_at, now);
  const people = order?.paid ? t("مدفوع") : order?.people && words.people(order.people);
  const said = left ? (left.lt(0) ? tf("ليهم {amount}", { amount: plain(left.neg().toFixed(2)) }) : tf("باقي {left}", { left: plain(left.toFixed(2)) })) : is === "free" ? t("فاضية") : is === "ready" ? t("الأكل جاهز") : is === "bill" ? t("عايزين الحساب") : time;
  const more = left ? (left.lt(0) ? t("دفعوا أكتر") : tf("اتدفع {paid}", { paid: plain(order!.already_paid) })) : is === "free" ? chairs(table.seats) : is === "busy" ? people : time;
  return (
    <button type="button" aria-pressed={on} aria-label={[tf("ترابيزة {name}", { name: table.name }), said, more].filter(Boolean).join("، ")} onClick={onPick}
            className={cn("flex min-w-0 flex-col items-center justify-center rounded-xl border-[1.5px] border-input bg-card px-1.5 py-2 text-center leading-snug outline-none focus-visible:ring-[3px] focus-visible:ring-ring/40",
              table.seats > 4 && "lg:col-span-2", LOOK[is], on && "border-solid border-primary ring-1 ring-primary")}>
      <b dir="auto" className="max-w-full truncate text-3xl font-bold lg:text-4xl">{table.name}</b>
      <span className="text-sm font-semibold">{said}</span>
      <small className="text-[13px]">{more}</small>
    </button>
  );
}

function OutRow({ order, now, on, onPick }: { order: Order; now: string; on: boolean; onPick: () => void }) {
  const { t } = useErpText();
  const { dishes } = useCounts();
  const words = useOrderWords();
  const n = order.lines.filter((x) => x.state !== "cancelled").length;
  return (
    <li>
      <button type="button" aria-pressed={on} onClick={onPick} className={cn("flex min-h-18 w-full items-center gap-4 px-4 py-3 text-start outline-none hover:bg-accent/50 focus-visible:ring-[3px] focus-visible:ring-ring/40 focus-visible:ring-inset", on && "bg-primary/6")}>
        <b className="num min-w-10 text-2xl">{order.number}</b>
        <span className="min-w-0 flex-1"><strong className="block font-semibold wrap-break-word"><bdi>{order.call_out ?? dishes(n)}</bdi></strong>
          <small className="block text-muted-foreground">{beside(order.call_out && dishes(n), words.since(order.opened_at, now))}</small></span>
        {order.handed_over && !order.paid ? <span className="rounded-md bg-warning-loud px-2 py-0.5 font-semibold text-warning-ink">{t("عليه")} <b className="num">{plain(order.total)}</b></span> : <>
          <span className={cn("rounded-md px-2 py-0.5 text-sm font-semibold", order.state === "ready" && "bg-success/12 text-success-ink")}>{order.state === "ready" ? t("جاهز") : t("بيتجهز")}</span>
          {order.paid ? <span className="text-sm font-semibold">{t("مدفوع")}</span> : <span className="num font-bold">{plain(order.total)}</span>}
        </>}
      </button>
    </li>
  );
}

const panel = "flex flex-col gap-4 rounded-xl border border-border bg-card p-4 max-lg:hidden lg:h-[calc(100dvh-7.5rem)]";

function FreeTable({ table, branch, onOpen }: { table: HallTable; branch: string; onOpen: () => void }) {
  const { t, tf } = useErpText();
  const [people, setMany] = useState<number | null>(null);
  return (
    <aside aria-label={tf("ترابيزة {name}", { name: table.name })} className={panel}>
      <header className="border-b border-border pb-3"><h2 className="text-xl font-bold">{tf("ترابيزة {name}", { name: table.name })}</h2><p className="text-sm text-muted-foreground">{t("فاضية")}</p></header>
      <div role="radiogroup" aria-label={t("كام فرد؟")} className="flex-1">
        <h3 className="mb-3 font-semibold">{t("كام فرد؟")}</h3>
        <div className="grid grid-cols-4 gap-2">
          {[1, 2, 3, 4, 5, 6, 7, 8].map((n) => (
            <button key={n} type="button" role="radio" aria-checked={people === n} onClick={() => setMany(people === n ? null : n)}
                    className={cn("num h-14 rounded-lg border-2 text-lg font-bold", people === n ? "border-primary bg-primary/8 text-primary" : "border-input hover:border-primary/50")}>{n}</button>
          ))}
        </div>
      </div>
      <button type="button" className={cn(mainButton, filled)} onClick={() => { setPeople(branch, table.id, people); onOpen(); }}>{t("افتح الطلب")}</button>
    </aside>
  );
}

function OrderPanel({ order, now, branch, onAdd, onPay }: { order: Order; now: string; branch: string; onAdd: () => void; onPay: (split: boolean) => void }) {
  const { t, tf } = useErpText();
  const words = useOrderWords();
  const { toast } = useToast();
  const qc = useQueryClient();
  const mayCancel = useAuth((s) => s.can("restaurant:cancel"));
  const pays = useMayPay();
  const [cancelling, setCancelling] = useState<OrderLine | null>(null);
  const fresh = () => qc.invalidateQueries({ queryKey: liveKeys.orders(branch) });
  const give = useGive(branch, order);
  const newest = useNewest(branch);
  const owed = useOwedBack({ order, onNewest: newest, onDone: (said) => { toast("success", said); void fresh(); } });
  const since = words.since(order.opened_at, now);
  const sub = beside(order.people && words.people(order.people), order.waiter && tf("الويتر {name}", { name: order.waiter }), since);
  return (
    <aside aria-label={words.title(order)} className={panel}>
      <header className="border-b border-border pb-3"><h2 className="text-xl font-bold">{words.title(order)}</h2><p className="text-sm text-muted-foreground">{sub}</p></header>
      <div className="-mt-4 min-h-0 flex-1 overflow-y-auto">{owed.box ?? <Shares order={order} onNewest={newest} />}<SentLines lines={order.lines} shares={order.shares} onCancel={mayCancel && !order.paid ? setCancelling : undefined} othersCan={!mayCancel && !order.paid} /></div>
      {!order.paid && (!owed.box || order.discount) && <BillDiscount before={order.before} discount={order.discount} old={pays ? order.bill_old : null} onGive={give} />}
      {(!pays || order.paid) && <p className="flex items-baseline justify-between text-lg font-bold"><span>{order.paid ? t("مدفوع") : t("الإجمالي")}</span><span className="num text-2xl">{plain(order.total)}</span></p>}
      {order.kind !== "table" && <SentCallOut key={order.call_out} order={order} branch={branch} />}
      {!order.paid && <div className="flex gap-2">
        <Button type="button" variant="outline" className="h-11 flex-1" onClick={onAdd}><Plus className="size-5" />{t("ضيف للطلب")}</Button>
        {pays && <PrintBill order={order} onAsked={fresh} className="h-11 flex-1" />}
      </div>}
      {owed.button ?? <NextStep order={order} onPay={onPay} onDone={(said) => { toast("success", said); void fresh(); }} />}
      {cancelling && <CancelLine order={order} line={cancelling} onDone={fresh} onClose={() => setCancelling(null)} />}
    </aside>
  );
}

function Hall({ branch, branchName, tables }: { branch: string; branchName: string | null; tables: boolean }) {
  const { t } = useErpText();
  const navigate = useNavigate();
  const { tenantTo } = useTenantNav();
  const came = (useLocation().state as { pick?: string } | null)?.pick ?? null;
  const setsUp = useAuth((s) => s.can("restaurant:setup"));
  const [pick, setPick] = useState(came);
  const [tab, setTab] = useState<string | null>(null);
  /** The order being paid: once it is, it leaves the list and stays here until it has been read. */
  const [paying, setPaying] = useState<{ order: Order; split: boolean } | null>(null);
  const qc = useQueryClient();
  const words = useOrderWords();
  const owing = useOwing();
  const fresh = () => void qc.invalidateQueries({ queryKey: liveKeys.orders(branch) });
  const halls = useHalls(branch, tables);
  const live = useOrders(branch);
  const failed = [halls, live].find((q) => q.isError && !q.data);
  if (failed) return <ErrorBox message={(failed.error as Error).message} onRetry={() => void failed.refetch()} />;
  if (!live.data || (tables && !halls.data)) return <Skeleton className="h-96 w-full rounded-xl" />;

  const { now, orders } = live.data;
  const rooms = halls.data?.halls ?? [];
  const out = orders.filter((o) => o.kind !== "table");
  const first = rooms.find((h) => h.tables.some((x) => x.id === came))?.id ?? (out.some((o) => o.id === came) ? OUT : rooms[0]?.id);
  const at = tab ?? first ?? OUT;
  const hall = rooms.find((h) => h.id === at);
  const orderOf = (table: string) => orders.find((o) => o.table_id === table);
  const picked = orders.find((o) => o.id === pick || (pick && o.table_id === pick));
  const free = !picked && rooms.flatMap((h) => h.tables).find((x) => x.id === pick);
  const go = (tab: string) => { setTab(tab); setPick(null); setPaying(null); };
  const to = (kind: string, id?: string) => navigate(tenantTo(`/restaurant/orders/${kind}${id ? `/${id}` : ""}`));
  const press = (kind: "table" | "order", id: string) => {
    if (!wide()) return to(kind, id);
    setPaying(null);
    setPick(id);
  };
  const owes = paying && (orders.find((o) => o.id === paying.order.id && !o.paid) ?? paying.order);
  const taking = { title: paying ? words.title(paying.order) : "", branch, onBack: () => setPaying(null), onPaid: fresh, onChanged: fresh, onClose: () => { setPaying(null); setPick(null); } };
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_24rem]">
      <section aria-label={tables ? t("صالة المطعم") : t("الطلبات")} className="flex min-w-0 flex-col rounded-xl border border-border bg-card max-lg:min-h-[calc(100dvh-7rem)] lg:h-[calc(100dvh-7.5rem)] lg:overflow-hidden">
        {!live.reachable && <Stale said="مفيش نت. اللي قدامك لحد {time}." now={now} />}
        {rooms.length > 0 ? (
          <div className="border-b border-border p-2 lg:p-3">
            <Tabs label={t("صالة المطعم")}>
              {rooms.map((h) => <Tab key={h.id} on={at === h.id} onPick={() => go(h.id)}><bdi>{h.name}</bdi></Tab>)}
              <Tab on={at === OUT} onPick={() => go(OUT)}>{t("تيك أواي")}{out.length > 0 && <span className="ms-2 opacity-75"><span className="num">{out.length}</span></span>}</Tab>
            </Tabs>
          </div>
        ) : <h1 className="border-b border-border p-4 text-lg font-bold">{t("الطلبات")}</h1>}
        {hall ? (
          hall.tables.length ? (
            <div className="grid flex-1 auto-rows-[7.25rem] grid-cols-3 content-start gap-2.5 overflow-y-auto p-3 lg:auto-rows-[minmax(8.5rem,11rem)] lg:grid-cols-6 lg:gap-4 lg:p-5">
              {hall.tables.map((x) => <Tile key={x.id} table={x} order={orderOf(x.id)} now={now} on={pick === x.id || (!!picked && picked.table_id === x.id)} onPick={() => press("table", x.id)} />)}
            </div>
          ) : <p className="flex-1 p-10 text-center text-muted-foreground">{t("المكان ده لسه مفيهوش ترابيزات.")}</p>
        ) : out.length ? (
          <ul className="flex-1 divide-y divide-border overflow-y-auto">{out.map((o) => <OutRow key={o.id} order={o} now={now} on={pick === o.id} onPick={() => press("order", o.id)} />)}</ul>
        ) : <p className="flex-1 p-10 text-center text-muted-foreground">{t("مفيش طلبات دلوقتي.")}</p>}
        <footer className="flex flex-wrap items-center gap-3 border-t border-border p-3 max-lg:sticky max-lg:bottom-0 max-lg:rounded-b-xl max-lg:bg-card">
          {branchName && <span className="flex-1 text-sm text-muted-foreground max-lg:hidden">{branchName}</span>}
          {tables && !rooms.length && setsUp && <Link to={tenantTo("/restaurant/setup/tables")} className="flex h-11 items-center rounded-lg px-3 font-medium text-primary hover:underline">{t("اعمل ترابيزاتك")}</Link>}
          <Button type="button" variant="outline" className="h-11 px-4 max-lg:flex-1 lg:ms-auto" onClick={() => to("new")}><ShoppingBag className="size-5" />{t("طلب تيك أواي")}</Button>
        </footer>
      </section>
      {paying ? (
        <aside aria-label={words.title(paying.order)} className={panel}>
          {paying.split ? <Split key={paying.order.id} order={owes!} {...taking} /> : <Pay key={paying.order.id} owing={owing.ofOrder(owes!)} {...taking} />}
        </aside>
      ) : picked ? <OrderPanel key={picked.id} onPay={(split) => setPaying({ order: picked, split })} order={picked} now={now} branch={branch} onAdd={() => (picked.table_id ? to("table", picked.table_id) : to("order", picked.id))} />
        : free ? <FreeTable key={free.id} table={free} branch={branch} onOpen={() => to("table", free.id)} />
        : <Idle>{hall ? t("دوس على ترابيزة تشوف طلبها، أو تفتح لها طلب.") : t("دوس على طلب تشوف اللي فيه.")}</Idle>}
    </div>
  );
}

export default function HallPage() {
  const { t } = useErpText();
  const { branchId, branchName, warehouses, noBranch } = useBranch();
  const screens = useRoleScreens();
  const tables = useFeature("restaurant.tables", branchId);
  if (noBranch) return <ErrorBox message={t("محدش حدد لك فرع. اطلبه من المدير.")} />;
  if (!branchId || screens.isPending) return <Skeleton className="h-96 w-full rounded-xl" />;
  return <Hall key={branchId} branch={branchId} branchName={warehouses.length > 1 ? branchName : null} tables={tables} />;
}
