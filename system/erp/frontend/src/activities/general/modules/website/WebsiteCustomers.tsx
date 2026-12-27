/**
 * Website tab customers section (storefront accounts, docs/storefront-accounts-design.md
 * slice 2b). Two things the merchant needs while sign-in is being built out: the
 * one-time codes it has to read to the visitor (the merchant-visible sender is the
 * only one enabled until a WhatsApp number exists, D3a/D5), and the site's
 * customers with their orders. The plaintext code appears here only while it is
 * unused and unexpired; the server filters that, the panel never widens it.
 *
 * «احذف الحساب» deletes a visitor account after a confirmation: its sessions, codes,
 * addresses and wishlist go; its orders stay with the name and phone they recorded
 * (app/platform/site/customer_delete.py).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw, Trash2 } from "lucide-react";
import { ListState } from "@/components/app/shared";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/kit/alert-dialog";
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
import { money, orderDate, statusLabel } from "./WebsiteOrders";
import { getUILang, useUILang } from "@app/platform/site/studio/uiStrings";
import { t, tf } from "@app/platform/site/simple/simpleStrings";
import { inLang } from "./websiteStrings";
import {
  createSiteCustomersClient,
  type PendingCode,
  type SendCeiling,
  type SenderStatus,
  type SiteCustomerRow,
} from "./siteCustomers";
import type { OrderStage, SiteOrder } from "./siteOrders";

function remainingLabel(code: PendingCode, elapsedSeconds: number): string {
  const left = Math.max(0, code.seconds_left - elapsedSeconds);
  if (left === 0) return t("انتهى");
  return `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
}

export default function WebsiteCustomers({ apiBase }: { apiBase: string }) {
  useUILang();
  const [codes, setCodes] = useState<PendingCode[]>([]);
  const [customers, setCustomers] = useState<SiteCustomerRow[]>([]);
  const [status, setStatus] = useState<"loading" | "error" | "ready">("loading");
  const [loadedAt, setLoadedAt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [openId, setOpenId] = useState<string | null>(null);
  const [orders, setOrders] = useState<SiteOrder[] | null>(null);
  // The workspace's stages, so each order reads as the orders list names it (ERP-GAPS G3).
  const [stages, setStages] = useState<OrderStage[]>([]);
  const [ordersStatus, setOrdersStatus] = useState<"loading" | "error" | "ready">("ready");
  const [sender, setSender] = useState<SenderStatus | null>(null);
  const [ceiling, setCeiling] = useState<SendCeiling | null>(null);
  // The account the merchant asked to delete, while the dialog asks first.
  const [deleting, setDeleting] = useState<SiteCustomerRow | null>(null);
  const [deleteState, setDeleteState] = useState<"idle" | "busy" | "error">("idle");
  const [deletedPhone, setDeletedPhone] = useState<string | null>(null);
  const api = useMemo(() => createSiteCustomersClient({ baseUrl: apiBase }), [apiBase]);

  const load = useCallback(async () => {
    setStatus("loading");
    setOpenId(null);
    setOrders(null);
    try {
      const [pending, list, senderInfo] = await Promise.all([
        api.listPendingCodes(),
        api.listCustomers(),
        // The sender line is informative: a gateway that is down must not take
        // the panel down with it.
        api.senderStatus().catch(() => null),
      ]);
      setCodes(pending.items);
      setCeiling(pending.ceiling ?? null);
      setCustomers(list.items);
      setSender(senderInfo);
      setLoadedAt(Date.now());
      setNow(Date.now());
      setStatus("ready");
    } catch {
      setCodes([]);
      setCustomers([]);
      setStatus("error");
    }
  }, [api]);

  useEffect(() => {
    void load();
  }, [load]);

  // A code lives five minutes. A slow tick keeps the countdown honest without
  // re-fetching; the server decides what is still valid, the panel only shows it.
  useEffect(() => {
    if (status !== "ready" || codes.length === 0) return;
    const id = window.setInterval(() => setNow(Date.now()), 15000);
    return () => window.clearInterval(id);
  }, [status, codes.length]);

  const elapsed = loadedAt ? Math.max(0, Math.floor((now - loadedAt) / 1000)) : 0;

  const toggleOrders = useCallback(
    async (customer: SiteCustomerRow) => {
      if (openId === customer.id) {
        setOpenId(null);
        setOrders(null);
        setOrdersStatus("ready");
        return;
      }
      setOpenId(customer.id);
      setOrders(null);
      setOrdersStatus("loading");
      try {
        const res = await api.customerOrders(customer.id);
        setOrders(res.items);
        setStages(res.stages ?? []);
        setOrdersStatus("ready");
      } catch {
        setOrdersStatus("error");
      }
    },
    [api, openId],
  );

  const confirmDelete = useCallback(async () => {
    if (!deleting) return;
    setDeleteState("busy");
    try {
      await api.deleteCustomer(deleting.id);
      setCustomers((list) => list.filter((c) => c.id !== deleting.id));
      setCodes((list) => list.filter((c) => c.phone_e164 !== deleting.phone_e164));
      if (openId === deleting.id) {
        setOpenId(null);
        setOrders(null);
      }
      setDeletedPhone(deleting.phone_e164);
      setDeleting(null);
      setDeleteState("idle");
    } catch {
      setDeleteState("error");
    }
  }, [api, deleting, openId]);

  const isEmpty = status === "ready" && codes.length === 0 && customers.length === 0;

  return (
    <section aria-label={t("حسابات العملاء")} className="flex flex-col gap-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h2 className="text-lg font-semibold">{t("حسابات العملاء")}</h2>
          <p className="text-muted-foreground text-sm">
            {t("دخول العميل بالموبايل وكود لمرة واحدة. الأكواد تحت بتتقرا للعميل بنفسك - ده المسار المؤقت لحد ما إرسال واتساب يشتغل.")}
          </p>
        </div>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={() => void load()}
          disabled={status === "loading"}
        >
          <RefreshCw data-icon="inline-start" />
          {t("تحديث")}
        </Button>
      </div>

      {sender ? (
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={sender.ready ? "success" : "warning"}>
            {t(sender.channel === "whatsapp"
              ? sender.ready
                ? "واتساب متصل"
                : "واتساب مش متصل - الأكواد هنا بس"
              : "المسار المؤقت: الأكواد بتظهر هنا")}
          </Badge>
          {sender.channel === "whatsapp" && !sender.ready && sender.state ? (
            <span className="text-muted-foreground text-xs" dir="ltr">
              {sender.state}
            </span>
          ) : null}
        </div>
      ) : null}

      {ceiling ? (
        <p className={ceiling.active ? "text-warning-ink text-sm font-medium" : "text-muted-foreground text-sm"}>
          {inLang(
            `الإرسال وصل لحده (${ceiling.limit} كود في الساعة) ${orderDate(ceiling.reached_at)}، و${ceiling.kept} كود استنوا هنا من غير ما يتبعتوا. `,
            `Sending reached its limit (${ceiling.limit} codes an hour) on ${orderDate(ceiling.reached_at)}; ${ceiling.kept} waited here instead of being sent. `,
          )}
          {ceiling.active
            ? inLang(
                `اقرا الأكواد اللي تحت للعملاء بنفسك. الإرسال هيرجع ${orderDate(ceiling.resumes_at)}.`,
                `Read the codes below to the customers yourself. Sending goes on again on ${orderDate(ceiling.resumes_at)}.`,
              )
            : inLang("الإرسال رجع شغال.", "Sending is on again.")}
        </p>
      ) : null}

      {deletedPhone ? (
        <p role="status" className="text-sm">
          {inLang("اتمسح حساب ", "Deleted the account of ")}
          <bdi dir="ltr">{deletedPhone}</bdi>
          {inLang(". طلباته فاضلة في الطلبات.", ". Its orders stay in Orders.")}
        </p>
      ) : null}

      <ListState
        status={status}
        isEmpty={isEmpty}
        onRetry={() => void load()}
        emptyTitle={t("لسه مفيش حسابات عملاء")}
        emptyDescription={t("لما عميل يطلب كود دخول، الكود هيظهر هنا تقراه له، وبعد ما يدخل هيظهر في قايمة العملاء.")}
      >
        {codes.length > 0 ? (
          <div className="flex flex-col gap-2">
            <div className="flex items-center gap-2">
              <h3 className="text-base font-semibold">{t("أكواد الدخول المستنية")}</h3>
              <Badge variant="warning">{t("مؤقت")}</Badge>
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{inLang("الموبايل", "Mobile")}</TableHead>
                  <TableHead>{t("الكود")}</TableHead>
                  <TableHead>{t("باقي")}</TableHead>
                  <TableHead>{t("محاولات")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {codes.map((code) => (
                  <TableRow key={code.id}>
                    <TableCell>
                      <div className="flex flex-col">
                        <span dir="ltr">{code.phone_e164}</span>
                        {code.customer_name ? (
                          <span className="text-muted-foreground text-sm">{code.customer_name}</span>
                        ) : null}
                      </div>
                    </TableCell>
                    <TableCell>
                      <span dir="ltr" className="font-mono text-lg tracking-widest">
                        {code.code}
                      </span>
                    </TableCell>
                    <TableCell>{remainingLabel(code, elapsed)}</TableCell>
                    <TableCell>{code.attempts}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : null}

        {customers.length > 0 ? (
          <div className="mt-4 flex flex-col gap-2">
            <h3 className="text-base font-semibold">{t("العملاء")}</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t("العميل")}</TableHead>
                  <TableHead>{inLang("الموبايل", "Mobile")}</TableHead>
                  <TableHead>{t("الطلبات")}</TableHead>
                  <TableHead className="hidden sm:table-cell">{t("آخر طلب")}</TableHead>
                  <TableHead className="text-end">{t("تفاصيل")}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {customers.map((customer) => (
                  <CustomerRows
                    key={customer.id}
                    customer={customer}
                    open={openId === customer.id}
                    orders={openId === customer.id ? orders : null}
                    stages={stages}
                    ordersStatus={ordersStatus}
                    onToggle={() => void toggleOrders(customer)}
                    onDelete={() => {
                      setDeleteState("idle");
                      setDeleting(customer);
                    }}
                  />
                ))}
              </TableBody>
            </Table>
          </div>
        ) : null}
      </ListState>

      <AlertDialog
        open={deleting !== null}
        onOpenChange={(open) => {
          if (!open && deleteState !== "busy") setDeleting(null);
        }}
      >
        <AlertDialogContent dir={getUILang() === "en" ? "ltr" : "rtl"} className="text-start">
          <AlertDialogHeader>
            <AlertDialogTitle>{inLang("تحذف حساب العميل ده؟", "Delete this customer account?")}</AlertDialogTitle>
            <AlertDialogDescription>
              <bdi dir="ltr">{deleting?.phone_e164}</bdi>
              {deleting?.name ? <> · {deleting.name}</> : null}
              <br />
              {inLang(
                "هيتمسح الحساب وجلسات الدخول والأكواد والعناوين والمحفوظات، والعميل هيخرج من الموقع. الطلبات هتفضل بالاسم والرقم اللي اتسجلوا عليها، والحذف مالوش رجوع.",
                "The account, its sign-ins, codes, addresses and saved products are deleted, and the customer is signed out. Orders stay with the name and phone they were placed under. This can't be undone.",
              )}
            </AlertDialogDescription>
          </AlertDialogHeader>
          {deleteState === "error" ? (
            <p role="alert" className="text-destructive-ink text-sm">
              {inLang("تعذّر حذف الحساب. جرّب تاني.", "Couldn't delete the account. Try again.")}
            </p>
          ) : null}
          <AlertDialogFooter>
            <AlertDialogCancel disabled={deleteState === "busy"}>{inLang("إلغاء", "Cancel")}</AlertDialogCancel>
            <Button
              type="button"
              variant="destructive"
              disabled={deleteState === "busy"}
              onClick={() => void confirmDelete()}
            >
              {deleteState === "busy" ? inLang("بيتمسح...", "Deleting...") : inLang("احذف الحساب", "Delete account")}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </section>
  );
}

function CustomerRows({
  customer,
  open,
  orders,
  stages,
  ordersStatus,
  onToggle,
  onDelete,
}: {
  customer: SiteCustomerRow;
  open: boolean;
  orders: SiteOrder[] | null;
  stages: OrderStage[];
  ordersStatus: "loading" | "error" | "ready";
  onToggle: () => void;
  onDelete: () => void;
}) {
  const lang = useUILang();
  return (
    <>
      <TableRow>
        <TableCell className="whitespace-normal">{customer.name ?? "—"}</TableCell>
        <TableCell dir="ltr">{customer.phone_e164}</TableCell>
        <TableCell>{customer.orders_count}</TableCell>
        <TableCell className="hidden sm:table-cell">{orderDate(customer.last_order_at)}</TableCell>
        <TableCell className="text-end">
          {/* On a phone the two stack, the delete is its icon and the last order's date is left to the
              opened list, so neither button leaves the screen. */}
          <div className="inline-flex flex-col items-end gap-1 sm:flex-row sm:items-center">
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label={tf("طلبات {phone}", { phone: customer.phone_e164 })}
              onClick={onToggle}
            >
              {t(open ? "إخفاء" : "الطلبات")}
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              aria-label={inLang(`احذف حساب ${customer.phone_e164}`, `Delete the account of ${customer.phone_e164}`)}
              onClick={onDelete}
            >
              <Trash2 data-icon="inline-start" />
              <span className="hidden sm:inline">{inLang("احذف الحساب", "Delete account")}</span>
            </Button>
          </div>
        </TableCell>
      </TableRow>
      {open ? (
        <TableRow>
          <TableCell colSpan={5}>
            {ordersStatus === "loading" ? (
              <span className="text-muted-foreground text-sm">{t("بيتحمّل الطلبات...")}</span>
            ) : ordersStatus === "error" ? (
              <span className="text-destructive-ink text-sm">{t("تعذّر تحميل طلبات العميل")}</span>
            ) : orders && orders.length > 0 ? (
              <ul className="flex flex-col gap-1 text-sm">
                {orders.map((order) => (
                  <li key={order.id} className="flex flex-wrap items-center gap-3">
                    <span dir="ltr" className="font-mono">
                      {order.order_number}
                    </span>
                    <span className="text-muted-foreground">{orderDate(order.created_at)}</span>
                    <span>{money(order.total_amount, lang)}</span>
                    <Badge variant="secondary">{statusLabel(order.status, stages, lang)}</Badge>
                  </li>
                ))}
              </ul>
            ) : (
              <span className="text-muted-foreground text-sm">{t("مفيش طلبات على الرقم ده")}</span>
            )}
          </TableCell>
        </TableRow>
      ) : null}
    </>
  );
}
