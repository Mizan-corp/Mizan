// Stock entered by hand (INV-9): a count of what is on the shelf, adjustments, damage (with its reason),
// opening stock (its own permission). Whoever may send goods to a branch does it from the transfers; the form here
// is for who only has the stock permission. Adjustments and damage post to
// the ledger (stock.adjusted); purchases, sales and returns only come from their documents.
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeftRight, ClipboardEdit, X } from "lucide-react";
import { api } from "@/lib/api";
import { qty as fq } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useBranch } from "@app/components/AppShell";
import { Button, Card, Empty, ErrorBox, Input, Select, Spinner, useToast } from "@/components/ui";
import { AmountInput } from "@app/components/AmountInput";
import { type Paged, type ProductRow, STOCK_KEYS, saveCount, useWarehouses } from "../api";
import { InventoryHeader } from "../components/InventoryHeader";
import { ToTransfers } from "../transfers/ToTransfers";
import { MovementsList } from "../components/MovementsList";
import { ProductPicker } from "../components/ProductPicker";
import { HAND_MOVEMENTS, NO_QUANTITY, type HandMovement, handMovementIssues, readAmount } from "../lib";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { useTenantNav } from "@app/lib/tenant";
import { unitName } from "@app/lib/unitName";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { useWriteOnce } from "@app/lib/writeOnce";
import "../inventoryStrings";

/** What the branch has of a product: null when it hasn't counted it (or it is a service), undefined until known. */
function useAvailable(productId: string | undefined, warehouseId: string): number | null | undefined {
  const balance = useQuery({
    queryKey: ["stock", "available", productId, warehouseId],
    queryFn: () => api.post<Record<string, number>>(`/stock/balance/bulk?warehouse_id=${warehouseId}`, [productId]),
    enabled: !!productId && !!warehouseId,
  });
  return productId && balance.data ? balance.data[productId] ?? null : undefined;
}

function PickedProduct({ product, onClear, available }: { product: ProductRow; onClear: () => void; available?: number | null }) {
  const { t, en, named, lang } = useErpText();
  const name = named(product.name, product.name_en), unit = unitName(product.unit, en);
  return (
    <div className="flex items-center justify-between gap-2 rounded-lg border border-line bg-elevated/40 px-3 py-2 text-sm">
      <span className="min-w-0 truncate font-semibold" lang={lang(name)}>{name}</span>
      <span className="flex shrink-0 items-center gap-2 text-xs text-muted">
        {available === null && <span>{t(NO_QUANTITY[product.kind === "service" ? "service" : "uncounted"])}</span>}
        {available != null && <span>{t("المتاح")} <bdi><span className="num font-bold text-ink">{fq(available)}</span> <span lang={lang(unit)}>{unit}</span></bdi></span>}
        <button type="button" className="grid place-items-center rounded p-1 hover:bg-elevated pointer-coarse:-me-2 pointer-coarse:size-11" onClick={onClear} aria-label={t("تغيير الصنف")}><X className="size-3.5" /></button>
      </span>
    </div>
  );
}

export default function AdjustmentsPage() {
  const { t } = useErpText();
  const can = useAuth((s) => s.can);
  const warehouses = useWarehouses();
  const { branchId } = useBranch();
  const [wid, setWid] = useState("");
  const branch = wid || branchId || warehouses.data?.[0]?.id || "";
  return (
    <div className="flex flex-col gap-6">
      <InventoryHeader title={t("التسويات")} subtitle={t("عدّ صنف واحد، وتسوية الرصيد والتالف والرصيد الافتتاحي يدوياً بسبب مكتوب")} />
      {warehouses.isError ? (
        <ErrorBox message={(warehouses.error as Error).message} onRetry={() => warehouses.refetch()} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-2">
          <AdjustmentForm canOpening={can("inventory:opening")} />
          {(warehouses.data?.length ?? 0) > 1 && (can("operations") ? <ToTransfers /> : <TransferForm />)}
        </div>
      )}
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-base font-bold">{t("آخر حركات المخزن")}</h2>
          <Select className="w-52 pointer-coarse:h-11" value={branch} onChange={(e) => setWid(e.target.value)} aria-label={t("المخزن")}>
            {(warehouses.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </Select>
        </div>
        {branch && <MovementsList key={branch} wid={branch} size={20} />}
      </section>
    </div>
  );
}

function AdjustmentForm({ canOpening }: { canOpening: boolean }) {
  const can = useAuth((s) => s.can);
  const { tenantTo } = useTenantNav();
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf } = useErpText();
  const warehouses = useWarehouses();
  const empty = { type: "count" as HandMovement, warehouse_id: "", qty: "", unit_cost: "", note: "", batch: "", expiry: "" };
  const [f, setF] = useState(empty);
  const [product, setProduct] = useState<ProductRow | null>(null);
  // "?count=<product>&branch=<branch>": what a sale left short is counted here.
  const [asked, setAsked] = useSearchParams();
  const toCount = asked.get("count"), itsBranch = asked.get("branch") ?? "";
  const named = useQuery({ queryKey: ["products", "one", toCount], queryFn: () => api.get<Paged<ProductRow>>("/products", { ids: toCount! }), enabled: !!toCount }).data?.items[0];
  useEffect(() => {
    if (!named) return;
    setProduct(named);
    setF((was) => ({ ...was, type: "count", warehouse_id: itsBranch }));
    setAsked({}, { replace: true });
  }, [named, itsBranch, setAsked]);
  const { branchId } = useBranch();
  const warehouseId = f.warehouse_id || branchId || warehouses.data?.[0]?.id || "";
  const available = useAvailable(product?.id, warehouseId);
  const inbound = f.type === "adjustment_in" || f.type === "opening_stock";
  // More or less than what? The server refuses it too.
  const uncounted = available === null && (f.type === "adjustment_in" || f.type === "adjustment_out");
  const types = HAND_MOVEMENTS.filter((m) => m.type !== "opening_stock" || canOpening);
  const issues = handMovementIssues({ type: f.type, product_id: product?.id ?? "", warehouse_id: warehouseId, qty: f.qty, unit: product?.unit, unit_cost: f.unit_cost, note: f.note });

  const send = useWriteOnce({
    mutationFn: async (_: void, once) => {
      if (f.type === "count") {
        const [line] = (await saveCount({
          warehouse_id: warehouseId, note: f.note.trim() || null,
          items: [{ product_id: product!.id, qty: readAmount(f.qty)!.toString(),
                    ...(f.unit_cost.trim() ? { unit_cost: readAmount(f.unit_cost, 2)!.toString() } : {}) }],
        })).items;
        if (line.status === "needs_approval") {
          throw new Error(line.before === null
            ? tf("كتبت {counted}، وده أقل من المسجل. محتاج اعتماد المدير، ولسه ما اتحفظش.", { counted: fq(line.counted) })
            : tf("المسجل {before} والموجود {counted}. الفرق ده محتاج اعتماد المدير، ولسه ما اتحفظش.",
                             { before: fq(line.before), counted: fq(line.counted) }));
        }
        return;
      }
      await once.post("/stock/movements", {
      product_id: product!.id,
      warehouse_id: warehouseId,
      movement_type: f.type,
      qty: readAmount(f.qty)!.toString(),
      ...(inbound && f.unit_cost.trim() ? { unit_cost: readAmount(f.unit_cost, 2)!.toString() } : {}),
      note: f.note.trim() || null,
      batch_number: inbound && f.batch.trim() ? f.batch.trim() : null,
      expiry_date: inbound && f.expiry ? f.expiry : null,
      });
    },
    onSuccess: () => {
      toast("success", f.type === "count" ? t("اتحفظ الجرد") : t("سُجّلت الحركة"));
      setF({ ...empty, type: f.type, warehouse_id: f.warehouse_id });
      setProduct(null);
      for (const k of STOCK_KEYS) qc.invalidateQueries({ queryKey: [k] });
    },
  });

  return (
    <Card className="flex flex-col gap-4 p-4">
      <p className="flex items-center gap-2 font-bold"><ClipboardEdit className="size-5" /> {t("عدّ أو تسوية أو تالف")}</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="adj-type" className="mb-1 block text-xs font-semibold text-muted">{t("نوع الحركة")}</label>
          <Select id="adj-type" className="pointer-coarse:h-11" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value as HandMovement })}>
            {types.map((m) => <option key={m.type} value={m.type}>{t(m.label)}</option>)}
          </Select>
        </div>
        <div>
          <label htmlFor="adj-wh" className="mb-1 block text-xs font-semibold text-muted">{t("المخزن")}</label>
          <Select id="adj-wh" className="pointer-coarse:h-11" value={warehouseId} onChange={(e) => setF({ ...f, warehouse_id: e.target.value })}>
            {(warehouses.data ?? []).map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
          </Select>
        </div>
      </div>
      <div className="grid gap-1 text-[11px] text-muted">
        <p>{t(HAND_MOVEMENTS.find((m) => m.type === f.type)?.hint ?? "")}</p>
        {f.type === "count" && can("inventory:count|inventory:approve_count") && (
          <p>{t("هتعدّ أكتر من صنف؟")} <Link to={tenantTo("/inventory/stocktakes")} className="inline-flex items-center font-semibold text-primary underline underline-offset-2 pointer-coarse:min-h-11">{t("ابدأ جرد")}</Link></p>
        )}
      </div>
      {product
        ? <PickedProduct product={product} onClear={() => setProduct(null)} available={available} />
        : <ProductPicker id="adj-product" onPick={setProduct} />}
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="adj-qty" className="mb-1 block text-xs font-semibold text-muted">{f.type === "count" ? t("الموجود") : t("الكمية")} *</label>
          <AmountInput id="adj-qty" places={3} positive={f.type !== "count"} value={f.qty} onChange={(qty) => setF({ ...f, qty })}
                       aria-invalid={readsTwoWays(f.qty, product?.unit) || undefined} />
          {product && readsTwoWays(f.qty, product.unit) && (
            <TwoReadings typed={f.qty} unit={product.unit} className="mt-1.5" onPick={(qty) => setF({ ...f, qty })} />
          )}
        </div>
        {(inbound || f.type === "count") && (
          <div>
            <label htmlFor="adj-cost" className="mb-1 block text-xs font-semibold text-muted">{t("تكلفة الوحدة (فارغة: متوسط التكلفة)")}</label>
            <AmountInput id="adj-cost" value={f.unit_cost} onChange={(unit_cost) => setF({ ...f, unit_cost })} />
          </div>
        )}
        {inbound && (
          <>
            <div>
              <label htmlFor="adj-batch" className="mb-1 block text-xs font-semibold text-muted">{t("رقم التشغيلة (اختياري)")}</label>
              <Input id="adj-batch" className="code pointer-coarse:h-11" dir="ltr" maxLength={64} value={f.batch} onChange={(e) => setF({ ...f, batch: e.target.value })} />
            </div>
            <div>
              <label htmlFor="adj-expiry" className="mb-1 block text-xs font-semibold text-muted">{t("تاريخ الصلاحية")}</label>
              <Input id="adj-expiry" className="pointer-coarse:h-11" type="date" value={f.expiry} onChange={(e) => setF({ ...f, expiry: e.target.value })} />
            </div>
          </>
        )}
      </div>
      <div>
        <label htmlFor="adj-note" className="mb-1 block text-xs font-semibold text-muted">
          {f.type === "damage" || f.type === "adjustment_out" ? <>{t("السبب")} *</> : t("السبب (اختياري)")}
        </label>
        <Input id="adj-note" className="pointer-coarse:h-11" maxLength={1000} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })}
               placeholder={f.type === "damage" ? t("مثال: كسر أثناء النقل") : t("مثال: فرق جرد نهاية الشهر")} />
      </div>
      {send.isError && <ErrorBox message={(send.error as Error).message} />}
      {uncounted && <p className="text-xs text-destructive">{t("الصنف ده لسه ما اتجردش في المخزن ده، فمفيش رصيد يتعدّل. اختار «عدّ صنف واحد» واكتب الموجود.")}</p>}
      {issues.length > 0 && (f.qty || product) && <p className="text-xs text-muted">{tf("ناقص: {what}", { what: issues.map((x) => t(x)).join(t("، ")) })}</p>}
      <Button className="h-10 w-full font-bold pointer-coarse:h-11" disabled={issues.length > 0 || uncounted || send.isPending} onClick={() => send.mutate()}>
        {send.isPending ? <Spinner /> : f.type === "count" ? t("احفظ الجرد") : t("تسجيل الحركة")}
      </Button>
    </Card>
  );
}

function TransferForm() {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t } = useErpText();
  const warehouses = useWarehouses();
  const list = warehouses.data ?? [];
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [qtyText, setQty] = useState("");
  const [note, setNote] = useState("");
  const [product, setProduct] = useState<ProductRow | null>(null);
  const { branchId } = useBranch();
  const source = from || branchId || list[0]?.id || "";
  const target = to || list.find((w) => w.id !== source)?.id || "";
  const available = useAvailable(product?.id, source);
  const q = readQuantity(qtyText, product?.unit);
  const same = !!source && source === target;
  const ready = !!product && !!q && q.gt(0) && !same && !!target && available !== null;

  const send = useWriteOnce({
    mutationFn: (_: void, once) => once.post<{ detail: string }>("/stock/transfer", {
      product_id: product!.id, from_warehouse_id: source, to_warehouse_id: target, qty: q!.toString(), note: note.trim() || null,
    }),
    onSuccess: () => {
      toast("success", t("تم التحويل"));
      setQty(""); setNote(""); setProduct(null);
      for (const k of STOCK_KEYS) qc.invalidateQueries({ queryKey: [k] });
    },
  });

  return (
    <Card className="flex flex-col gap-4 p-4">
      <p className="flex items-center gap-2 font-bold"><ArrowLeftRight className="size-5" /> {t("تحويل بين الفروع")}</p>
      {list.length < 2 ? (
        <Empty text={t("يلزم فرعان على الأقل")} hint={t("أضف مخزناً أو فرعاً آخر من «الفروع والمخازن» لتنقل البضاعة بينهما.")} />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="tr-from" className="mb-1 block text-xs font-semibold text-muted">{t("من فرع")}</label>
              <Select id="tr-from" className="pointer-coarse:h-11" value={source} onChange={(e) => setFrom(e.target.value)}>
                {list.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </Select>
            </div>
            <div>
              <label htmlFor="tr-to" className="mb-1 block text-xs font-semibold text-muted">{t("لفرع")}</label>
              <Select id="tr-to" className="pointer-coarse:h-11" value={target} onChange={(e) => setTo(e.target.value)}>
                {list.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
              </Select>
            </div>
          </div>
          {same && <p className="text-xs text-destructive">{t("اختر مخزناً آخر للوجهة.")}</p>}
          {product
            ? <PickedProduct product={product} onClear={() => setProduct(null)} available={available} />
            : <ProductPicker id="tr-product" onPick={setProduct} />}
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="tr-qty" className="mb-1 block text-xs font-semibold text-muted">{t("الكمية")} *</label>
              <AmountInput id="tr-qty" places={3} positive value={qtyText} onChange={setQty} aria-invalid={readsTwoWays(qtyText, product?.unit) || undefined} />
              {product && readsTwoWays(qtyText, product.unit) && <TwoReadings typed={qtyText} unit={product.unit} className="mt-1.5" onPick={setQty} />}
            </div>
            <div>
              <label htmlFor="tr-note" className="mb-1 block text-xs font-semibold text-muted">{t("ملاحظة")}</label>
              <Input id="tr-note" className="pointer-coarse:h-11" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
          </div>
          {available === null && product?.kind !== "service" && <p className="text-xs text-destructive">{t("الصنف ده لسه ما اتجردش في الفرع اللي هتحوّل منه. اجرده الأول.")}</p>}
          <p className="text-[11px] text-muted">{t("التحويل لا يغيّر قيمة المخزون في الدفاتر.")}</p>
          {send.isError && <ErrorBox message={(send.error as Error).message} />}
          <Button className="h-10 w-full font-bold pointer-coarse:h-11" disabled={!ready || send.isPending} onClick={() => send.mutate()}>
            {send.isPending ? <Spinner /> : t("تحويل")}
          </Button>
        </>
      )}
    </Card>
  );
}
