// A purchase order's form: a new draft (from scratch or from purchase suggestions) or a draft's
// changes (supplier, branch, notes, lines). One line per product.
import type Decimal from "decimal.js";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { api } from "@/lib/api";
import { money, moneyEGP } from "@/lib/format";
import { ResponsiveList } from "@/components/app/list";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { useBranch } from "@app/components/AppShell";
import { PartyPicker } from "@app/components/PartyPicker";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { useWarehouses } from "@activities/general/modules/inventory/api";
import { ProductPicker } from "@activities/general/modules/inventory/components/ProductPicker";
import { readAmount } from "@activities/general/modules/inventory/lib";
import type { PurchaseDetail } from "../api";
import { costBox, orderCost, type OrderLine, orderIssues, orderTotal, priceSays } from "../lib";
import { ORDER_WORDS } from "../orderStrings";
import { Foot, FootTotal } from "./Foot";
import { ProductName } from "./ProductName";

export function OrderForm({ open, order, initialLines, onClose, onSaved }: {
  open: boolean; order?: PurchaseDetail | null; initialLines?: OrderLine[]; onClose: () => void; onSaved?: (id: string) => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf, en, named, lang } = useErpText(ORDER_WORDS);
  const warehouses = useWarehouses();
  const [supplier, setSupplier] = useState<{ id: string; name: string } | null>(null);
  const [warehouseId, setWarehouseId] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<OrderLine[]>([]);

  useEffect(() => {
    if (!open) return;
    setSupplier(order?.supplier_id ? { id: order.supplier_id, name: order.supplier_name ?? "" } : null);
    setWarehouseId(order?.warehouse_id ?? "");
    setNotes(order?.notes ?? "");
    setLines(order
      ? order.items.map((i) => ({ product_id: i.product_id, name: i.product_name, name_en: i.product_name_en, unit: i.unit, qty: String(Number(i.qty_ordered)), unit_cost: orderCost(i.unit_cost) }))
      : initialLines ?? []);
  }, [open, order, initialLines]);

  const { branchId } = useBranch();
  const branch = warehouseId || branchId || warehouses.data?.[0]?.id || "";
  const issues = orderIssues(lines.map((l) => ({ ...l, name: named(l.name, l.name_en) })), tf);
  const save = useMutation({
    mutationFn: () => {
      const items = lines.map((l) => ({ product_id: l.product_id, qty: readQuantity(l.qty, l.unit)!.toString(), unit_cost: readAmount(l.unit_cost, 2)?.toString() ?? null }));
      if (order) {
        return api.put(`/purchases/${order.id}`, {
          supplier_id: supplier?.id ?? null, clear_supplier: !supplier, warehouse_id: branch, notes, items,
        }).then(() => ({ id: order.id }));
      }
      return api.post<{ id: string }>("/purchases", { warehouse_id: branch, supplier_id: supplier?.id ?? null, notes: notes || null, items });
    },
    onSuccess: (r) => {
      toast("success", t(order ? "حُفظ أمر الشراء" : "أُنشئ أمر الشراء"));
      qc.invalidateQueries({ queryKey: ["purchases"] });
      onClose();
      onSaved?.(r.id);
    },
  });

  const set = (idx: number, patch: Partial<OrderLine>) => setLines((ls) => ls.map((x, j) => (j === idx ? { ...x, ...patch } : x)));
  const qty = (l: OrderLine, idx: number, name: string, look: string) => (
    <Input className={`num ${look}`} inputMode="decimal" aria-label={tf("كمية {name}", { name })} value={l.qty} aria-invalid={readsTwoWays(l.qty, l.unit) || undefined}
           onChange={(e) => set(idx, { qty: e.target.value })} />);
  const readings = (l: OrderLine, idx: number, look: string) => readsTwoWays(l.qty, l.unit) && <TwoReadings typed={l.qty} unit={l.unit} className={look} onPick={(q) => set(idx, { qty: q })} />;
  const cost = (l: OrderLine, idx: number, name: string, look: string) => (
    <span className="flex flex-col gap-1">
      <Input className={`num ${look}`} inputMode="decimal" aria-label={tf("تكلفة {name}", { name })} value={l.unit_cost} onChange={(e) => set(idx, { unit_cost: e.target.value })} />
      {priceSays(l.unit_cost) && <span className="text-xs text-muted">{t(priceSays(l.unit_cost)!)}</span>}
    </span>);
  const worth = (l: OrderLine, say: (n: Decimal) => string) => (l.unit_cost.trim() ? say(orderTotal([l])) : "—");
  const remove = (idx: number, name: string, look: string) => (
    <button type="button" className={`text-destructive hover:bg-elevated ${look}`} aria-label={tf("حذف {name}", { name })} onClick={() => setLines((ls) => ls.filter((_, j) => j !== idx))}>
      <X className="size-4" />
    </button>);

  return (
    <Modal open={open} onClose={onClose} title={order ? tf("تعديل {number}", { number: order.po_number }) : t("أمر شراء جديد")} wide>
      <form className="flex flex-col gap-5" onSubmit={(e) => { e.preventDefault(); if (!issues.length && !save.isPending) save.mutate(); }}>
        <div className="grid items-start gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="po-supplier" className="mb-1 block text-xs font-semibold text-muted">{t("المورد")}</label>
            <PartyPicker id="po-supplier" kind="supplier" nobody={t("شراء نقدي بلا مورد")} picked={supplier} onPick={setSupplier} />
          </div>
          <div>
            <label htmlFor="po-warehouse" className="mb-1 block text-xs font-semibold text-muted">{t("يُستلم في")}</label>
            <Select id="po-warehouse" className="h-11 sm:h-9" value={branch} onChange={(e) => setWarehouseId(e.target.value)}>
              {warehouses.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </Select>
          </div>
          <div>
            <label htmlFor="po-notes" className="mb-1 block text-xs font-semibold text-muted">{t("ملاحظات")}</label>
            <Input id="po-notes" className="h-11 sm:h-9" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </div>
        <ProductPicker showCost exclude={lines.map((l) => l.product_id)}
                       onPick={(p) => setLines((ls) => [...ls, { product_id: p.id, name: p.name, name_en: p.name_en, unit: p.unit, qty: "1", unit_cost: costBox(p.cost_price) }])} />
        {!!lines.length && (
          <ResponsiveList tableFrom={600} table={<div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line text-xs text-muted">
                  <th className="p-2 text-start">{t("الصنف")}</th>
                  <th className="p-2 text-start">{t("الكمية")}</th>
                  <th className="p-2 text-start">{t("تكلفة الوحدة")}</th>
                  <th className="p-2 text-end">{t("الإجمالي")}</th>
                  <th className="p-2"><span className="sr-only">{t("حذف")}</span></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l, idx) => { const name = named(l.name, l.name_en); return (
                  <tr key={l.product_id} className="border-b border-line/60 last:border-0">
                    <td className="p-2 font-semibold"><ProductName name={name} lang={lang(name)} /></td>
                    <td className="p-2">{qty(l, idx, name, "w-24")}{readings(l, idx, "mt-1.5 w-24 flex-col items-stretch")}</td>
                    <td className="p-2">{cost(l, idx, name, "w-28")}</td>
                    <td className="num p-2 text-end font-bold">{worth(l, money)}</td>
                    <td className="p-2">{remove(idx, name, "rounded p-1")}</td>
                  </tr>
                ); })}
              </tbody>
            </table>
          </div>}>
            <ul role="list" aria-label={t("الأصناف")} className="rounded-xl border border-line">
              {lines.map((l, idx) => { const name = named(l.name, l.name_en); return (
                <li key={l.product_id} className="flex flex-col gap-2 border-b border-line/60 p-3 last:border-0">
                  <div className="flex items-start justify-between gap-2">
                    <p className="min-w-0 pt-2.5 font-semibold wrap-anywhere"><ProductName name={name} lang={lang(name)} /></p>
                    {remove(idx, name, "-me-2 grid size-11 shrink-0 place-items-center rounded-lg")}
                  </div>
                  <div className="grid grid-cols-2 gap-3 text-[13px] text-muted">
                    <label className="flex min-w-0 flex-col gap-1">{t("الكمية")}{qty(l, idx, name, "h-11 w-full text-foreground")}</label>
                    <label className="flex min-w-0 flex-col gap-1">{t("تكلفة الوحدة")}{cost(l, idx, name, "h-11 w-full text-foreground")}</label>
                  </div>
                  {readings(l, idx, "")}
                  <p className="flex items-baseline justify-between gap-3 pt-1 text-[13px] text-muted">{t("الإجمالي")} <b className="text-[15px] text-foreground">{worth(l, moneyEGP)}</b></p>
                </li>
              ); })}
            </ul>
          </ResponsiveList>
        )}
        <Foot>
          <FootTotal label={t("إجمالي الأمر (قبل الضريبة إن لم تكن التكلفة شاملة)")} className="text-primary sm:border-t sm:border-line/60 sm:pt-3">
            {money(orderTotal(lines))} <span className="text-sm font-normal text-muted">{t("ج.م")}</span>
          </FootTotal>
          {lines.length > 0 && issues.length > 0 && <p className="text-xs text-muted max-sm:line-clamp-2">{issues.join(en ? ", " : "، ")}</p>}
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
          <Button type="submit" className="h-11 w-full font-bold" disabled={!!issues.length || save.isPending}>
            {save.isPending ? <Spinner /> : t(order ? "حفظ التعديل" : "حفظ أمر الشراء (مسودة)")}
          </Button>
        </Foot>
      </form>
    </Modal>
  );
}
