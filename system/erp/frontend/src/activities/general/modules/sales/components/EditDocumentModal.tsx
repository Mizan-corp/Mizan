// Editing a draft or a quotation (nothing taken or paid yet): its customer, lines, discounts and
// notes. Lines are priced by the server at the product's price now, unless the user may sell at
// another price (the POS setting and sales:override_price), who then types it.
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, Trash2 } from "lucide-react";
import { Skeleton } from "@/components/kit/skeleton";
import { AmountInput } from "@app/components/AmountInput";
import { api } from "@/lib/api";
import { moneyEGP, readAmount } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { useDiscountLimit, usePosSettings } from "@activities/general/modules/pos/api";
import { canOverridePrice, listedPrice } from "@activities/general/modules/pos/lib";
import type { SaleDetail } from "../api";
import { editBody, editTotal, type EditLine, lineIssue } from "../lib";
import { useErpText } from "@app/lib/erpStrings";
import "../salesStrings";

interface Customer { id: string; name: string }
interface Product { id: string; name: string; retail_price: string; wholesale_price: string; unit?: string }

export function EditDocumentModal({ docId, onClose }: { docId: string | null; onClose: () => void }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const { t, tf, lang } = useErpText({ "حذف {name}": "Remove {name}" });
  const can = useAuth((s) => s.can);
  const override = canOverridePrice(usePosSettings(), can);
  const discounts = Number(useDiscountLimit()) > 0; // the server holds each role to its maximum
  const [lines, setLines] = useState<EditLine[]>([]);
  const [discount, setDiscount] = useState("0");
  const [notes, setNotes] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [find, setFind] = useState("");

  const doc = useQuery({
    queryKey: ["sale", docId],
    queryFn: () => api.get<SaleDetail>(`/sales/${docId}`),
    enabled: !!docId,
    // A refetch would reset the form being edited.
    refetchOnWindowFocus: false,
  });
  const customers = useQuery({
    queryKey: ["customers", "picker"],
    queryFn: () => api.get<Customer[]>("/customers", { limit: 1000 }),
    enabled: !!docId,
  });
  const products = useQuery({
    queryKey: ["products", "picker", find],
    queryFn: () => api.get<{ items: Product[] }>("/products", { search: find, page_size: 8 }),
    enabled: !!docId && find.trim().length > 0,
  });

  const d = doc.data;
  useEffect(() => {
    if (!d) return;
    setLines((d.items ?? []).map((i) => ({
      product_id: i.product_id, product_name: i.product_name, qty: String(Number(i.qty)),
      unit_price: String(Number(i.unit_price)), discount: String(Number(i.discount ?? 0)),
    })));
    setDiscount(String(Number(d.discount_amount ?? 0)));
    setNotes(d.notes ?? "");
    setCustomerId(d.customer_id ?? "");
    setFind("");
  }, [d]);

  const save = useMutation({
    mutationFn: () => api.put(`/sales/${docId}`, editBody({ lines, discount, notes, customer_id: customerId }, override)),
    onSuccess: () => {
      toast("success", t("حُفظت التعديلات"));
      for (const key of ["sales", "sale", "sales-summary"]) qc.invalidateQueries({ queryKey: [key] });
      onClose();
    },
  });

  const mode = d?.sale_mode === "wholesale" ? "wholesale" : "retail";
  const issue = lines.length ? lines.map((l) => lineIssue(l, tf)).find(Boolean) ?? (discount.trim() && !readAmount(discount, 2) ? t("خصم الفاتورة غير صحيح") : null)
    : t("أضف صنفاً واحداً على الأقل");
  const set = (i: number, patch: Partial<EditLine>) => setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));
  const add = (p: Product) => {
    setLines((ls) => ls.some((l) => l.product_id === p.id)
      ? ls.map((l) => (l.product_id === p.id ? { ...l, qty: readAmount(l.qty)?.plus(1).toString() ?? l.qty } : l))
      : [...ls, { product_id: p.id, product_name: p.name, qty: "1", unit_price: listedPrice(p, mode).toString(), discount: "0" }]);
    setFind("");
  };

  return (
    <Modal open={!!docId} onClose={onClose} title={tf(d?.status === "quotation" ? "تعديل عرض السعر {number}" : "تعديل المسودة {number}", { number: d?.invoice_number ?? "" })} wide>
      {doc.isLoading ? (
        <div className="flex flex-col gap-2"><Skeleton className="h-10 w-full" /><Skeleton className="h-32 w-full" /></div>
      ) : doc.isError ? (
        <ErrorBox message={(doc.error as Error).message} onRetry={() => doc.refetch()} />
      ) : d && (
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            if (!save.isPending && !issue) save.mutate();
          }}
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="edit-customer" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("العميل")}</label>
              <Select id="edit-customer" value={customerId} onChange={(e) => setCustomerId(e.target.value)} disabled={customers.isLoading}>
                <option value="">{t("عميل نقدي")}</option>
                {d.customer_id && !customers.data?.some((c) => c.id === d.customer_id) && (
                  <option value={d.customer_id} lang={lang(d.customer_name)}>{d.customer_name ?? t("العميل الحالي")}</option>
                )}
                {customers.data?.map((c) => <option key={c.id} value={c.id} lang={lang(c.name)}>{c.name}</option>)}
              </Select>
            </div>
            <div>
              <label htmlFor="edit-find" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("إضافة صنف")}</label>
              <div className="relative">
                <Search className="pointer-events-none absolute start-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input id="edit-find" className="ps-8" placeholder={t("اسم الصنف أو الباركود")} value={find} onChange={(e) => setFind(e.target.value)} />
                {find.trim() && (
                  <div className="absolute inset-x-0 top-full z-10 mt-1 max-h-56 overflow-y-auto rounded-lg border border-line bg-card shadow-lg">
                    {products.isLoading ? (
                      <p className="p-3 text-xs text-muted-foreground">{t("جارٍ البحث…")}</p>
                    ) : products.isError ? (
                      <p className="p-3 text-xs text-destructive-ink">{(products.error as Error).message}</p>
                    ) : !products.data?.items.length ? (
                      <p className="p-3 text-xs text-muted-foreground">{t("لا توجد أصناف مطابقة")}</p>
                    ) : products.data.items.map((p) => (
                      <button key={p.id} type="button" onClick={() => add(p)}
                              className="flex w-full items-center justify-between gap-2 px-3 py-2 text-start text-sm hover:bg-muted/60">
                        <span className="truncate" lang={lang(p.name)}>{p.name}</span>
                        <span className="num shrink-0 text-xs text-muted-foreground">{moneyEGP(listedPrice(p, mode))}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="overflow-x-auto rounded-xl border border-line">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-line bg-muted/40 text-xs text-muted-foreground">
                  <th className="p-2 text-start">{t("الصنف")}</th>
                  <th className="p-2 text-start">{t("الكمية")}</th>
                  <th className="p-2 text-start">{t("السعر")}</th>
                  <th className="p-2 text-start">{t("خصم البند")}</th>
                  <th className="p-2" />
                </tr>
              </thead>
              <tbody>
                {lines.map((l, i) => (
                  <tr key={l.product_id} className="border-b border-line/60 last:border-0">
                    <td className="max-w-48 truncate p-2" lang={lang(l.product_name)}>{l.product_name}</td>
                    <td className="p-2">
                      <AmountInput quiet places={3} positive className="h-8 w-20" aria-label={tf("كمية {name}", { name: l.product_name })} value={l.qty}
                             onChange={(qty) => set(i, { qty })} />
                    </td>
                    <td className="p-2">
                      {override ? (
                        <AmountInput quiet className="h-8 w-24" aria-label={tf("سعر {name}", { name: l.product_name })} value={l.unit_price}
                             onChange={(unit_price) => set(i, { unit_price })} />
                      ) : (
                        <span className="num text-xs">{moneyEGP(l.unit_price)}</span>
                      )}
                    </td>
                    <td className="p-2">
                      <AmountInput quiet className="h-8 w-20" aria-label={tf("خصم {name}", { name: l.product_name })} value={l.discount} disabled={!discounts}
                             onChange={(discount) => set(i, { discount })} />
                    </td>
                    <td className="p-2 text-end">
                      <Button type="button" variant="ghost" size="sm" aria-label={tf("حذف {name}", { name: l.product_name })}
                              onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
                        <Trash2 className="size-4 text-destructive" />
                      </Button>
                    </td>
                  </tr>
                ))}
                {!lines.length && (
                  <tr><td colSpan={5} className="p-4 text-center text-xs text-muted-foreground"><Plus className="me-1 inline size-3.5" />{t("ابحث عن صنف لإضافته")}</td></tr>
                )}
              </tbody>
            </table>
          </div>
          {!override && (
            <p className="text-[11px] text-muted-foreground">{t("تُسعَّر الأصناف عند الحفظ بسعرها الحالي في بطاقة الصنف.")}</p>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <div>
              <label htmlFor="edit-discount" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("خصم على الفاتورة")}</label>
              <AmountInput id="edit-discount" value={discount} disabled={!discounts} onChange={setDiscount} />
            </div>
            <div>
              <label htmlFor="edit-notes" className="mb-1 block text-xs font-semibold text-muted-foreground">{t("ملاحظات")}</label>
              <Input id="edit-notes" maxLength={2000} value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
          </div>
          <div className="flex items-center justify-between rounded-xl border border-line bg-secondary/30 p-3 text-sm">
            <span className="text-muted-foreground">{t("الإجمالي التقديري (تُحسب الضريبة عند الحفظ)")}</span>
            <span className="num font-bold">{moneyEGP(editTotal(lines, discount))}</span>
          </div>
          {issue && <p className="text-xs text-destructive-ink">{issue}</p>}
          {save.isError && <ErrorBox message={(save.error as Error).message} />}
          <div className="flex gap-2">
            <Button type="submit" className="h-10 flex-1 font-bold" disabled={save.isPending || !!issue}>
              {save.isPending ? <Spinner /> : t("حفظ التعديلات")}
            </Button>
            <Button type="button" variant="ghost" className="h-10 flex-1" onClick={onClose}>{t("إلغاء")}</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
