/**
 * Website tab orders section (user decision 2026-11-25 17:33): site-origin orders are
 * managed from the Website module instead of the suspended storefront module. The
 * records stay in the storefront tables; this is a read/lifecycle surface over
 * /site/orders. No public commerce route is revived by this panel.
 */
import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { ListState } from "@/components/app/shared";
import { Badge } from "@/components/kit/badge";
import { Button } from "@/components/kit/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/kit/table";
import { SiteApiError } from "@app/platform/site/studio/sitePages";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import "./stageStrings";
import {
  needsWarehouse,
  orderErrorText,
  warehouseFix,
  type StockWarehouseChoice,
  type WarehouseFix,
} from "@app/platform/site/simple/orderWarehouse";
import { createSiteOrdersClient, type OrderStage, type SiteOrder } from "./siteOrders";

export const ORDER_STATUS_LABELS: Record<string, string> = {
  pending: "جديد",
  confirmed: "مؤكد",
  preparing: "بيتحضّر",
  out_for_delivery: "في الطريق",
  completed: "مكتمل",
  cancelled: "ملغي",
};

const PAYMENT_LABELS: Record<string, string> = {
  cod: "عند الاستلام",
  fawry: "فوري",
  instapay: "إنستاباي",
};

// Where the money stands, apart from the order's status (E1-01): the four states the server keeps.
export const PAYMENT_STATUS_LABELS: Record<string, string> = {
  unpaid: "غير مدفوع",
  awaiting_payment: "مستني الدفع",
  paid: "مدفوع",
  refunded: "اترجع",
};

function statusLabel(status: string): string {
  return ORDER_STATUS_LABELS[status] ?? status;
}

function PaymentBadge({ state }: { state: string }) {
  return (
    <Badge variant={state === "paid" ? "default" : "secondary"}>{PAYMENT_STATUS_LABELS[state] ?? state}</Badge>
  );
}

export function orderDate(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("ar-EG", { dateStyle: "medium", timeStyle: "short" });
}

/** How the order reaches the customer and its fee (ADR-020 P2-D4); "" for orders placed before zones. */
export function deliveryLine(o: Pick<SiteOrder, "delivery_type" | "zone_name" | "delivery_fee">): string {
  if (o.delivery_type === "pickup") return "استلام من المحل";
  if (!o.zone_name) return "";
  return `توصيل لـ «${o.zone_name}»: ${o.delivery_fee > 0 ? money(o.delivery_fee) : "مجاني"}`;
}

export function money(amount: number): string {
  return `${amount.toLocaleString("ar-EG", { maximumFractionDigits: 2 })} ج.م`;
}

export default function WebsiteOrders({ apiBase }: { apiBase: string }) {
  const [orders, setOrders] = useState<SiteOrder[] | null>(null);
  const [statuses, setStatuses] = useState<string[]>([]);
  // The workspace's stages (ERP-GAPS G3): their names as the owner set them in Settings › Stages.
  const [stages, setStages] = useState<OrderStage[]>([]);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [savingId, setSavingId] = useState<string | null>(null);
  const api = createSiteOrdersClient({ baseUrl: apiBase });

  const load = useCallback(async () => {
    setStatus("loading");
    try {
      const out = await api.listOrders();
      setOrders(out.items);
      setStatuses(out.statuses);
      setStages(out.stages ?? []);
      setStatus("ready");
    } catch {
      setOrders(null);
      setStatus("error");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiBase]);

  useEffect(() => {
    void load();
  }, [load]);

  // A refused change says why, next to the order (round 6: it snapped back silently), and an
  // order that needs a warehouse first offers to make the shop's first one or to pick one.
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const [fix, setFix] = useState<{ order: SiteOrder; next: string; fix: WarehouseFix } | null>(null);
  const [picked, setPicked] = useState("");

  // Moving an order back a stage asks why first (the stage rules need a note).
  const [back, setBack] = useState<{ order: SiteOrder; next: string; note: string } | null>(null);
  const stageName = (id: string) => stages.find((s) => s.id === id)?.name ?? statusLabel(id);
  // The order's stage and where it may go, in the stages' own order.
  const choices = (o: SiteOrder) => {
    if (!o.moves) return statuses;
    const at = (id: string) => stages.findIndex((s) => s.id === id);
    return [o.status, ...o.moves.map((m) => m.id)].sort((a, b) => at(a) - at(b));
  };

  const applyStatus = async (order: SiteOrder, next: string, note?: string) => {
    const out = note ? await api.updateStatus(order.id, next, { internal_note: note }) : await api.updateStatus(order.id, next);
    setOrders((prev) =>
      (prev ?? []).map((o) =>
        o.id === order.id ? { ...o, status: out.status, payment_status: out.payment_status, moves: out.moves ?? o.moves } : o,
      ),
    );
    setFix(null);
    setBack(null);
  };

  const changeStatus = async (order: SiteOrder, next: string, note?: string) => {
    if (next === order.status) return;
    if (!note && order.moves?.find((m) => m.id === next)?.how === "back") {
      setProblem(null);
      setBack({ order, next, note: "" });
      return;
    }
    setSavingId(order.id);
    setProblem(null);
    setFix(null);
    try {
      await applyStatus(order, next, note);
    } catch (e) {
      if (needsWarehouse(e)) {
        try {
          const options = warehouseFix(await api.stockWarehouse());
          setPicked(options.kind === "pick" ? options.options[0]?.id ?? "" : "");
          setFix({ order, next, fix: options });
        } catch (e2) {
          setProblem({ id: order.id, text: orderErrorText(e2) });
        }
      } else {
        setProblem({ id: order.id, text: orderErrorText(e) });
      }
    } finally {
      setSavingId(null);
    }
  };

  const chooseWarehouse = async (choice: StockWarehouseChoice) => {
    if (!fix) return;
    const { order, next } = fix;
    setSavingId(order.id);
    setProblem(null);
    try {
      await api.setStockWarehouse(choice);
    } catch (e) {
      setProblem({ id: order.id, text: e instanceof SiteApiError && e.status !== 409 ? orderErrorText(e) : t("مقدرناش نجهّز المخزن. جرّب تاني.") });
      setSavingId(null);
      return;
    }
    try {
      await applyStatus(order, next);
    } catch (e) {
      setProblem({ id: order.id, text: orderErrorText(e) });
    } finally {
      setSavingId(null);
    }
  };

  return (
    <section aria-label="طلبات الموقع" className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">الطلبات</h2>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => void load()}
          disabled={status === "loading"}
        >
          <RefreshCw data-icon="inline-start" />
          تحديث
        </Button>
      </div>
      {fix && (
        <div role="group" aria-label={t("المخزن")} className="flex flex-col gap-2 rounded-lg border border-border bg-card p-3 text-sm">
          <p className="m-0">
            <b dir="ltr">{fix.order.order_number}</b> · {fix.fix.text}
          </p>
          {fix.fix.kind === "create" && (
            <Button type="button" className="self-start" disabled={savingId === fix.order.id}
              onClick={() => fix.fix.kind === "create" && void chooseWarehouse({ create: true, name: fix.fix.name })}>
              {fix.fix.label}
            </Button>
          )}
          {fix.fix.kind === "pick" && (
            <div className="flex flex-wrap items-center gap-2">
              <select aria-label={t("المخزن")} className="website-order-status" value={picked} onChange={(e) => setPicked(e.target.value)}>
                {fix.fix.options.map((w) => (
                  <option key={w.id} value={w.id}>{w.name}</option>
                ))}
              </select>
              <Button type="button" disabled={!picked || savingId === fix.order.id}
                onClick={() => void chooseWarehouse({ warehouse_id: picked })}>
                {t("استخدمه وكمّل")}
              </Button>
            </div>
          )}
        </div>
      )}
      {back && (
        <form role="group" aria-label={t("سبب الرجوع")} className="flex flex-col gap-2 rounded-lg border border-border bg-card p-3 text-sm"
          onSubmit={(e) => { e.preventDefault(); if (back.note.trim()) void changeStatus(back.order, back.next, back.note.trim()); }}>
          <label className="flex flex-col gap-1">
            <span>{tf("رجوع {order} من «{from}» لـ «{to}»: اكتب السبب",
              { order: back.order.order_number, from: stageName(back.order.status), to: stageName(back.next) })}</span>
            <input className="website-order-status" required maxLength={1000} autoFocus value={back.note}
              onChange={(e) => setBack({ ...back, note: e.target.value })} />
          </label>
          <div className="flex gap-2">
            <Button type="submit" disabled={!back.note.trim() || savingId === back.order.id}>{t("رجّعه")}</Button>
            <Button type="button" variant="ghost" onClick={() => setBack(null)}>{t("إلغاء")}</Button>
          </div>
        </form>
      )}
      {problem && (
        <p role="alert" className="m-0 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">
          <b dir="ltr">{orders?.find((o) => o.id === problem.id)?.order_number}</b> · {problem.text}
        </p>
      )}
      <ListState
        status={status}
        isEmpty={status === "ready" && !orders?.length}
        onRetry={() => void load()}
        emptyTitle="لسه مفيش طلبات"
        emptyDescription="أول ما عميل يطلب من الموقع، الطلب هيظهر هنا."
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>الطلب</TableHead>
              <TableHead className="hidden sm:table-cell">العميل</TableHead>
              <TableHead className="hidden sm:table-cell">الإجمالي</TableHead>
              <TableHead className="hidden md:table-cell">الدفع</TableHead>
              <TableHead className="hidden md:table-cell">التاريخ</TableHead>
              <TableHead className="text-end">الحالة</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(orders ?? []).map((o) => (
              <TableRow key={o.id}>
                {/* On a phone the order is one cell (number, customer, total, date) beside its
                    status, never a sideways scroll that hides who ordered; the columns are for
                    wider screens (like the products list, #425). */}
                <TableCell className="w-full whitespace-normal sm:w-auto">
                  <span className="block font-medium"><bdi dir="ltr">{o.order_number}</bdi></span>
                  <span className="mt-1 flex flex-col gap-0.5 text-sm sm:hidden" data-testid="order-phone-summary">
                    <span className="font-medium">{o.customer_name}</span>
                    <span className="self-start text-muted-foreground" dir="ltr">{o.customer_phone}</span>
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{money(o.total_amount)}</span>
                      {deliveryLine(o) && <span className="text-xs text-muted-foreground">{deliveryLine(o)}</span>}
                      <PaymentBadge state={o.payment_status} />
                    </span>
                    <span className="text-xs text-muted-foreground">{orderDate(o.created_at)}</span>
                  </span>
                </TableCell>
                <TableCell className="hidden sm:table-cell">
                  <div className="flex flex-col">
                    <span>{o.customer_name}</span>
                    <span className="text-muted-foreground text-sm" dir="ltr">
                      {o.customer_phone}
                    </span>
                  </div>
                </TableCell>
                <TableCell className="hidden sm:table-cell">
                  <div className="flex flex-col">
                    <span>{money(o.total_amount)}</span>
                    {deliveryLine(o) && <span className="text-muted-foreground text-xs">{deliveryLine(o)}</span>}
                  </div>
                </TableCell>
                <TableCell className="hidden md:table-cell">
                  <div className="flex items-center gap-2">
                    <span>{PAYMENT_LABELS[o.payment_method] ?? o.payment_method}</span>
                    <PaymentBadge state={o.payment_status} />
                  </div>
                </TableCell>
                <TableCell className="hidden md:table-cell">{orderDate(o.created_at)}</TableCell>
                <TableCell className="text-end">
                  <select
                    aria-label={`حالة الطلب ${o.order_number}`}
                    className="website-order-status"
                    value={o.status}
                    disabled={savingId === o.id}
                    onChange={(e) => void changeStatus(o, e.target.value)}
                  >
                    {choices(o).map((s) => (
                      <option key={s} value={s}>
                        {stageName(s)}
                      </option>
                    ))}
                  </select>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </ListState>
    </section>
  );
}
