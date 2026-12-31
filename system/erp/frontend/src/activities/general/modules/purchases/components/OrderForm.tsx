// A purchase order's form: a new draft (from scratch or from purchase suggestions) or a draft's
// changes (supplier, branch, notes, lines). One line per product.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { useBranch } from "@app/components/AppShell";
import { TwoReadings } from "@app/components/TwoReadings";
import { useErpText } from "@app/lib/erpStrings";
import { readQuantity, readsTwoWays } from "@app/lib/quantity";
import { useWarehouses } from "@activities/general/modules/inventory/api";
import { ProductPicker } from "@activities/general/modules/inventory/components/ProductPicker";
import { readAmount } from "@activities/general/modules/inventory/lib";
import type { PurchaseDetail, Supplier } from "../api";
import { costBox, orderCost, type OrderLine, orderIssues, orderTotal, priceSays } from "../lib";
import { ORDER_WORDS } from "../orderStrings";

export function useSuppliers() {
  return useQuery({
    queryKey: ["suppliers-list"],
    queryFn: async () => {
      const res = await api.get<{ items: Supplier[] } | Supplier[]>("/suppliers", { page_size: 500 });
      return Array.isArray(res) ? res : res.items ?? [];
    },
  });
}

export function OrderForm({ open, order, initialLines, onClose, onSaved }: {
  open: boolean; order?: PurchaseDetail | null; initialLines?: OrderLine[]; onClose: () => void; onSaved?: (id: string) => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf, en, named, lang } = useErpText(ORDER_WORDS);
  const suppliers = useSuppliers();
  const warehouses = useWarehouses();
  const [supplierId, setSupplierId] = useState("");
  const [warehouseId, setWarehouseId] = useState("");
  const [notes, setNotes] = useState("");
  const [lines, setLines] = useState<OrderLine[]>([]);

  useEffect(() => {
    if (!open) return;
    setSupplierId(order?.supplier_id ?? "");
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
          supplier_id: supplierId || null, clear_supplier: !supplierId, warehouse_id: branch, notes, items,
        }).then(() => ({ id: order.id }));
      }
      return api.post<{ id: string }>("/purchases", { warehouse_id: branch, supplier_id: supplierId || null, notes: notes || null, items });
    },
    onSuccess: (r) => {
      toast("success", t(order ? "حُفظ أمر الشراء" : "أُنشئ أمر الشراء"));
      qc.invalidateQueries({ queryKey: ["purchases"] });
      onClose();
      onSaved?.(r.id);
    },
  });

  return (
    <Modal open={open} onClose={onClose} title={order ? tf("تعديل {number}", { number: order.po_number }) : t("أمر شراء جديد")} wide>
      <form className="flex flex-col gap-5" onSubmit={(e) => { e.preventDefault(); if (!issues.length && !save.isPending) save.mutate(); }}>
        <div className="grid gap-3 sm:grid-cols-3">
          <div>
            <label htmlFor="po-supplier" className="mb-1 block text-xs font-semibold text-muted">{t("المورد")}</label>
            <Select id="po-supplier" value={supplierId} onChange={(e) => setSupplierId(e.target.value)}>
              <option value="">{t("— شراء نقدي بلا مورد —")}</option>
              {suppliers.data?.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </Select>
          </div>
          <div>
            <label htmlFor="po-warehouse" className="mb-1 block text-xs font-semibold text-muted">{t("يُستلم في")}</label>
            <Select id="po-warehouse" value={branch} onChange={(e) => setWarehouseId(e.target.value)}>
              {warehouses.data?.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
            </Select>
          </div>
          <div>
            <label htmlFor="po-notes" className="mb-1 block text-xs font-semibold text-muted">{t("ملاحظات")}</label>
            <Input id="po-notes" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>
        </div>
        <ProductPicker showCost exclude={lines.map((l) => l.product_id)}
                       onPick={(p) => setLines((ls) => [...ls, { product_id: p.id, name: p.name, name_en: p.name_en, unit: p.unit, qty: "1", unit_cost: costBox(p.cost_price) }])} />
        {!!lines.length && (
          <div className="overflow-x-auto rounded-xl border border-line">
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
                    <td className="p-2 font-semibold" lang={lang(name)}>{name}</td>
                    <td className="p-2">
                      <Input className="num w-24" inputMode="decimal" aria-label={tf("كمية {name}", { name })} value={l.qty} aria-invalid={readsTwoWays(l.qty, l.unit) || undefined}
                             onChange={(e) => setLines((ls) => ls.map((x, j) => (j === idx ? { ...x, qty: e.target.value } : x)))} />
                      {readsTwoWays(l.qty, l.unit) && (
                        <TwoReadings typed={l.qty} unit={l.unit} className="mt-1.5 w-24 flex-col items-stretch"
                                     onPick={(qty) => setLines((ls) => ls.map((x, j) => (j === idx ? { ...x, qty } : x)))} />
                      )}
                    </td>
                    <td className="p-2">
                      <Input className="num w-28" inputMode="decimal" aria-label={tf("تكلفة {name}", { name })} value={l.unit_cost}
                             onChange={(e) => setLines((ls) => ls.map((x, j) => (j === idx ? { ...x, unit_cost: e.target.value } : x)))} />
                      {priceSays(l.unit_cost) && <div className="mt-1 w-28 text-xs text-muted">{t(priceSays(l.unit_cost)!)}</div>}
                    </td>
                    <td className="num p-2 text-end font-bold">{l.unit_cost.trim() ? money(orderTotal([l])) : "—"}</td>
                    <td className="p-2">
                      <button type="button" className="rounded p-1 text-destructive hover:bg-elevated" aria-label={tf("حذف {name}", { name })}
                              onClick={() => setLines((ls) => ls.filter((_, j) => j !== idx))}>
                        <X className="size-4" />
                      </button>
                    </td>
                  </tr>
                ); })}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex items-center justify-between border-t border-line/60 pt-3">
          <span className="text-sm font-semibold text-muted">{t("إجمالي الأمر (قبل الضريبة إن لم تكن التكلفة شاملة)")}</span>
          <span className="num text-xl font-black text-primary">{money(orderTotal(lines))} <span className="text-sm font-normal text-muted">{t("ج.م")}</span></span>
        </div>
        {lines.length > 0 && issues.length > 0 && <p className="text-xs text-muted">{issues.join(en ? ", " : "، ")}</p>}
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <Button type="submit" className="h-11 w-full font-bold" disabled={!!issues.length || save.isPending}>
          {save.isPending ? <Spinner /> : t(order ? "حفظ التعديل" : "حفظ أمر الشراء (مسودة)")}
        </Button>
      </form>
    </Modal>
  );
}
