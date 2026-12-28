/**
 * Website tab orders section (user decision 2026-11-25 17:33): site-origin orders are
 * managed from the Website module instead of the suspended storefront module. The
 * records stay in the storefront tables; this is a read/lifecycle surface over
 * /site/orders. No public commerce route is revived by this panel.
 */
import { Fragment, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { historyStart, writeWhen } from "@app/framework/stages";
import { ChevronDown, RefreshCw } from "lucide-react";
import { ListState } from "@/components/app/shared";
import type { MessageLang } from "@app/components/CustomerMessages";
import type { Consent } from "@app/components/MessageConsent";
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
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { moneyText, type MoneyLang } from "@app/platform/site/money";
import "@app/framework/stageStrings";
import "./websiteStrings";
import {
  needsWarehouse,
  orderErrorText,
  warehouseFix,
  type StockWarehouseChoice,
  type WarehouseFix,
} from "@app/platform/site/simple/orderWarehouse";
import { WAITING } from "@app/lib/waiting";
import { LIVE, listStatus } from "./api";
import OrderMessages from "./OrderMessages";
import { createSiteOrdersClient, type OrderStage, type SiteOrder, type SiteOrdersList, type StageHistory } from "./siteOrders";
import { ORDER_STATUS_LABELS, stageLabel } from "./stageNames";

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

/** An order's stage in the screen's language: as the workspace names it (#516), or, for an answer
 * without stages, its fixed name from the catalogue. */
export function statusLabel(status: string, stages?: readonly OrderStage[], lang: "ar" | "en" = getUILang()): string {
  return stages?.some((s) => s.id === status) ? stageLabel(stages, status, lang) : t(ORDER_STATUS_LABELS[status] ?? status);
}

function PaymentBadge({ state }: { state: string }) {
  return (
    <Badge variant={state === "paid" ? "default" : "secondary"}>{t(PAYMENT_STATUS_LABELS[state] ?? state)}</Badge>
  );
}

/** A date in one of the tab's lists, in Cairo's time: "26 Dec 2026, 4:38 AM", «26 ديسمبر 2026، 4:38 ص». */
export function orderDate(iso: string | null, lang: MoneyLang = getUILang()): string {
  return writeWhen(iso, lang === "en" ? "en" : "ar", "short") || "—";
}

/** A name the owner gave in both languages, in the screen's: the English one when there is one. */
export function named(ar: string, en: string | null | undefined, lang: MoneyLang = getUILang()): string {
  return (lang === "en" && en) || ar;
}

/** How the order reaches the customer and its fee (ADR-020 P2-D4), or that it is still to be agreed: an order with no zone and no fee. */
export function deliveryLine(o: Pick<SiteOrder, "delivery_type" | "zone_name" | "zone_name_en" | "delivery_fee">): string {
  if (o.delivery_type === "pickup") return t("استلام من المحل");
  if (o.delivery_type === "dine_in") return "";
  if (!o.zone_name) return Number(o.delivery_fee) > 0 ? `${t("التوصيل")}: ${money(o.delivery_fee)}` : t("التوصيل: اتفق عليه مع العميل");
  return tf("توصيل لـ «{zone}»: {fee}", {
    zone: named(o.zone_name, o.zone_name_en),
    fee: Number(o.delivery_fee) > 0 ? money(o.delivery_fee) : t("مجاني"),
  });
}

/** An order's money as the shop writes it, in the screen's language: «265 ج.م», "265.50 EGP" (sf5). */
export function money(amount: string | number, lang: MoneyLang = getUILang()): string {
  return moneyText(amount, lang);
}

/** An order's details: what was ordered, where it goes, the customer's note and every stage move
 * with who made it and the team's note (Wirya trial of #488, sf5). */
function OrderDetails({ order, history, stageName, lang, firstStage, onRetry, onConsent, onOpened }: {
  order: SiteOrder;
  history: StageHistory | "loading" | "error";
  stageName: (id: string) => string;
  lang: "ar" | "en";
  firstStage?: string;
  onRetry: () => void;
  onConsent: (agreed: boolean) => Promise<Consent>;
  onOpened: (message: string, lang: MessageLang) => Promise<unknown>;
}) {
  const where = [deliveryLine(order), order.delivery_address].filter(Boolean);
  const moves = typeof history === "object" ? history.items : null;
  // An order older than the stage history has no moves from before it (one placed before #497 has
  // none at all): say where it is and when the history starts, never that it hasn't moved.
  const zone = typeof history === "object" ? history.time_zone : null;
  const startsOn = typeof history === "object" && history.older ? historyStart(history.since, lang, zone) : "";
  const before = startsOn ? tf("سجل المراحل بيبدأ من {date}", { date: startsOn }) : "";
  return (
    <div role="region" aria-label={tf("تفاصيل الطلب {order}", { order: order.order_number })}
      className="grid gap-4 py-1 text-sm md:grid-cols-2">
      <div className="flex flex-col gap-3">
        <div>
          <h3 className="m-0 mb-1 text-xs font-semibold text-muted-foreground">{t("المنتجات")}</h3>
          <ul className="m-0 flex list-none flex-col gap-1 p-0">
            {order.items.map((i, n) => (
              <li key={n} className="flex flex-wrap items-baseline gap-x-3">
                <span dir="auto">{`${named(i.product_name, i.product_name_en, lang)} × ${i.quantity}`}</span>
                <span className="text-muted-foreground">{money(i.total_price, lang)}</span>
                {i.notes && <span className="basis-full text-xs text-muted-foreground" dir="auto">{i.notes}</span>}
              </li>
            ))}
          </ul>
        </div>
        {where.length > 0 && (
          <div>
            <h3 className="m-0 mb-1 text-xs font-semibold text-muted-foreground">{t("العنوان")}</h3>
            {where.map((w) => <p key={w} className="m-0" dir="auto">{w}</p>)}
          </div>
        )}
        {order.notes && (
          <div>
            <h3 className="m-0 mb-1 text-xs font-semibold text-muted-foreground">{t("ملاحظة العميل")}</h3>
            <p className="website-order-note m-0 whitespace-pre-line" dir="auto">{order.notes}</p>
          </div>
        )}
        {order.messages && <OrderMessages messages={order.messages} onConsent={onConsent} onOpened={onOpened} />}
      </div>
      <div>
        <h3 className="m-0 mb-1 text-xs font-semibold text-muted-foreground">{t("سجل المراحل")}</h3>
        {history === "loading" && <p className="m-0 text-muted-foreground">{t("بنجيب السجل…")}</p>}
        {history === "error" && (
          <p className="m-0 text-destructive">
            {t("مقدرناش نجيب السجل.")}{" "}
            <Button type="button" variant="link" size="sm" className="h-auto p-0" onClick={onRetry}>{t("جرّب تاني")}</Button>
          </p>
        )}
        {moves && !moves.length && (before || order.status !== firstStage ? (
          <p className="m-0 flex flex-col gap-0.5">
            <span className="font-medium">{t("دلوقتي:")} <bdi>{stageName(order.status)}</bdi></span>
            <span className="text-xs text-muted-foreground">{before || t("مفيش تحركات متسجلة")}</span>
          </p>
        ) : <p className="m-0 text-muted-foreground">{t("لسه متحركش من مرحلته الأولى")}</p>)}
        {moves && moves.length > 0 && (
          <ol aria-label={t("سجل المراحل")} className="m-0 flex list-none flex-col gap-2 p-0">
            {moves.map((h, n) => (
              <li key={n} className="flex flex-col gap-0.5 border-s-2 border-border ps-3">
                {/* Each stage's name is isolated so the arrow points the way the move went in both languages. */}
                <span className="font-medium" dir={lang === "en" ? "ltr" : "rtl"}>
                  {h.from && <><bdi>{stageName(h.from)}</bdi>{lang === "en" ? " → " : " ← "}</>}
                  <bdi>{stageName(h.to)}</bdi>
                </span>
                {h.internal_note && <span dir="auto">{h.internal_note}</span>}
                {h.public_note && <span dir="auto">{tf("اتقال للعميل: {note}", { note: h.public_note })}</span>}
                {/* When it moved, written like the line saying where the history starts (sf10). */}
                <span className="text-xs text-muted-foreground">{[h.user_name, historyStart(h.at, lang, zone)].filter(Boolean).join(" · ")}</span>
              </li>
            ))}
          </ol>
        )}
        {moves && moves.length > 0 && before && <p className="m-0 mt-2 text-xs text-muted-foreground">{before}</p>}
      </div>
    </div>
  );
}

const LIST = ["website", "orders", "list"];

/** `asked`: the order a notification opens the screen on; its details open once it is listed. */
export default function WebsiteOrders({ apiBase, asked }: { apiBase: string; asked?: string | null }) {
  const api = createSiteOrdersClient({ baseUrl: apiBase });
  const qc = useQueryClient();
  const list = useQuery({ queryKey: LIST, queryFn: api.listOrders, ...LIVE });
  const orders = list.data?.items;
  const statuses = list.data?.statuses ?? [];
  // The workspace's stages (ERP-GAPS G3): their names as the owner set them in Settings › Stages.
  const stages = list.data?.stages ?? [];
  const status = listStatus(list);
  const [savingId, setSavingId] = useState<string | null>(null);

  // A refused change says why, next to the order (round 6: it snapped back silently), and an
  // order that needs a warehouse first offers to make the shop's first one or to pick one.
  const [problem, setProblem] = useState<{ id: string; text: string } | null>(null);
  const [fix, setFix] = useState<{ order: SiteOrder; next: string; fix: WarehouseFix } | null>(null);
  const [picked, setPicked] = useState("");

  // Moving an order back a stage asks why first (the stage rules need a note).
  const [back, setBack] = useState<{ order: SiteOrder; next: string; note: string } | null>(null);
  // Cancelling asks first too, as the Studio does, with an optional reason for the stage history
  // (Wirya trial of #488, sf5: the list's dropdown cancelled at once).
  const [cancel, setCancel] = useState<{ order: SiteOrder; next: string; note: string } | null>(null);
  // The order whose details are open, and its stage history.
  const [openId, setOpenId] = useState<string | null>(null);
  const historyQuery = useQuery({
    queryKey: ["website", "orders", "history", openId],
    queryFn: () => api.history(openId!),
    enabled: openId !== null,
    ...LIVE,
  });
  // One look for each order asked for: a list loaded before it arrived is loaded once more.
  const sought = useRef<{ id: string; reloaded: boolean; done: boolean } | null>(null);
  useEffect(() => {
    if (!asked || !orders || list.isFetching) return;
    if (sought.current?.id !== asked) sought.current = { id: asked, reloaded: false, done: false };
    const look = sought.current;
    if (look.done) return;
    if (orders.some((o) => o.id === asked)) {
      look.done = true;
      setOpenId(asked);
      requestAnimationFrame(() => document.getElementById(`order-${asked}`)?.scrollIntoView?.({ block: "start" }));
    } else if (!look.reloaded) {
      look.reloaded = true;
      void list.refetch();
    }
  }, [asked, orders, list]);
  const historyStatus = listStatus(historyQuery);
  const history = historyStatus === "ready" ? historyQuery.data! : historyStatus;
  // In the screen's language: a stage renamed in Settings › Stages has its English name too.
  const lang = useUILang();
  const stageName = (id: string) => statusLabel(id, stages, lang);
  // The order's stage and where it may go, in the stages' own order.
  const choices = (o: SiteOrder) => {
    if (!o.moves) return statuses;
    const at = (id: string) => stages.findIndex((s) => s.id === id);
    return [o.status, ...o.moves.map((m) => m.id)].sort((a, b) => at(a) - at(b));
  };

  const applyStatus = async (order: SiteOrder, next: string, note?: string) => {
    const out = note ? await api.updateStatus(order.id, next, { internal_note: note }) : await api.updateStatus(order.id, next);
    qc.setQueryData<SiteOrdersList>(LIST, (old) => old && {
      ...old,
      items: old.items.map((o) =>
        o.id === order.id ? { ...o, status: out.status, payment_status: out.payment_status, moves: out.moves ?? o.moves, messages: out.messages ?? o.messages } : o,
      ),
    });
    setFix(null);
    setBack(null);
    setCancel(null);
    void qc.invalidateQueries({ queryKey: ["website", "orders", "history", order.id] });
    void qc.invalidateQueries({ queryKey: WAITING });
  };

  const isCancel = (order: SiteOrder, next: string) => {
    const move = order.moves?.find((m) => m.id === next);
    return move ? move.how === "cancel" : stages.find((s) => s.id === next)?.kind === "cancelled" || next === "cancelled";
  };

  const changeStatus = async (order: SiteOrder, next: string, note?: string, confirmed = false) => {
    if (next === order.status) return;
    if (!confirmed && isCancel(order, next)) {
      setProblem(null);
      setBack(null);
      setCancel({ order, next, note: "" });
      return;
    }
    if (!note && order.moves?.find((m) => m.id === next)?.how === "back") {
      setProblem(null);
      setCancel(null);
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

  // The step that asks before a move (a reason to go back, a confirmation to cancel) opens under its
  // order's row, where the dropdown was changed, not above a long list.
  const asking = (o: SiteOrder) => {
    if (back?.order.id === o.id) {
      return (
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
      );
    }
    if (cancel?.order.id === o.id) {
      return (
        <form role="group" aria-label={t("الغِ الطلب")} className="flex flex-col gap-2 rounded-lg border border-destructive/40 bg-card p-3 text-sm"
          onSubmit={(e) => { e.preventDefault(); void changeStatus(cancel.order, cancel.next, cancel.note.trim() || undefined, true); }}>
          <p className="m-0">
            <b dir="ltr">{cancel.order.order_number}</b> · <span>{t("تلغي الطلب ده؟ لو البضاعة كانت طلعت من المخزن هترجع له.")}</span>
          </p>
          <label className="flex flex-col gap-1">
            <span>{t("سبب الإلغاء (اختياري)")}</span>
            <input className="website-order-status" maxLength={1000} autoFocus value={cancel.note}
              onChange={(e) => setCancel({ ...cancel, note: e.target.value })} />
          </label>
          <div className="flex gap-2">
            <Button type="submit" variant="destructive" disabled={savingId === cancel.order.id}>{t("أيوه، الغيه")}</Button>
            <Button type="button" variant="ghost" onClick={() => setCancel(null)}>{t("لأ")}</Button>
          </div>
        </form>
      );
    }
    return null;
  };

  return (
    <section aria-label={t("طلبات الموقع")} className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-lg font-semibold">{t("الطلبات")}</h2>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => void list.refetch()}
          disabled={list.isFetching}
        >
          <RefreshCw data-icon="inline-start" />
          {t("تحديث")}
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
      {problem && (
        <p role="alert" className="m-0 rounded-lg bg-destructive/10 p-3 text-sm text-destructive">
          <b dir="ltr">{orders?.find((o) => o.id === problem.id)?.order_number}</b> · {problem.text}
        </p>
      )}
      <ListState
        status={status}
        isEmpty={status === "ready" && !orders?.length}
        onRetry={() => void list.refetch()}
        emptyTitle={t("لسه مفيش طلبات")}
        emptyDescription={t("أول ما عميل يطلب من الموقع، الطلب هيظهر هنا.")}
      >
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t("الطلب")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("العميل")}</TableHead>
              <TableHead className="hidden sm:table-cell">{t("الإجمالي")}</TableHead>
              <TableHead className="hidden md:table-cell">{t("الدفع")}</TableHead>
              <TableHead className="hidden md:table-cell">{t("التاريخ")}</TableHead>
              <TableHead className="text-end">{t("الحالة")}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(orders ?? []).map((o) => (
              <Fragment key={o.id}>
              <TableRow id={`order-${o.id}`} className="scroll-mt-20">
                {/* On a phone the order is one cell (number, customer, total, date) beside its
                    status, never a sideways scroll that hides who ordered; the columns are for
                    wider screens (like the products list, #425). */}
                <TableCell className="w-full whitespace-normal sm:w-auto">
                  <span className="block font-medium"><bdi dir="ltr">{o.order_number}</bdi></span>
                  {o.notes && (
                    <span className="website-order-note mt-1 block text-sm" dir="auto">
                      <span className="text-muted-foreground">{t("ملاحظة العميل")}: </span>
                      <span dir="auto">{o.notes}</span>
                    </span>
                  )}
                  <span className="mt-1 flex flex-col gap-0.5 text-sm sm:hidden" data-testid="order-phone-summary">
                    <span className="font-medium">{o.customer_name}</span>
                    <span className="self-start text-muted-foreground" dir="ltr">{o.customer_phone}</span>
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold">{money(o.total_amount, lang)}</span>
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
                    <span>{money(o.total_amount, lang)}</span>
                    {deliveryLine(o) && <span className="text-muted-foreground text-xs">{deliveryLine(o)}</span>}
                  </div>
                </TableCell>
                <TableCell className="hidden md:table-cell">
                  <div className="flex items-center gap-2">
                    <span>{t(PAYMENT_LABELS[o.payment_method] ?? o.payment_method)}</span>
                    <PaymentBadge state={o.payment_status} />
                  </div>
                </TableCell>
                <TableCell className="hidden md:table-cell">{orderDate(o.created_at)}</TableCell>
                <TableCell className="text-end">
                  <div className="flex flex-col items-end gap-1">
                  <select
                    aria-label={tf("حالة الطلب {order}", { order: o.order_number })}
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
                  <Button type="button" variant="ghost" size="sm" aria-expanded={openId === o.id}
                    aria-label={tf("تفاصيل الطلب {order}", { order: o.order_number })} onClick={() => setOpenId(openId === o.id ? null : o.id)}>
                    {openId === o.id ? t("اقفل") : t("التفاصيل")}
                    <ChevronDown data-icon="inline-end" className={openId === o.id ? "rotate-180" : undefined} />
                  </Button>
                  </div>
                </TableCell>
              </TableRow>
              {asking(o) && (
                <TableRow className="hover:bg-transparent">
                  <TableCell colSpan={6} className="whitespace-normal">{asking(o)}</TableCell>
                </TableRow>
              )}
              {openId === o.id && (
                <TableRow className="hover:bg-transparent">
                  <TableCell colSpan={6} className="whitespace-normal bg-card">
                    <OrderDetails order={o} history={history} stageName={stageName} lang={lang} firstStage={stages[0]?.id}
                      onRetry={() => void historyQuery.refetch()} onConsent={(agreed) => api.setConsent(o.id, agreed)}
                      onOpened={(message, inLang) => api.messageOpened(o.id, message, inLang)} />
                  </TableCell>
                </TableRow>
              )}
              </Fragment>
            ))}
          </TableBody>
        </Table>
      </ListState>
    </section>
  );
}
