// The price of goods that arrived before it was known: a box for each, and what stays empty goes on waiting.
import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { D, moneyEGP, qty as fq } from "@/lib/format";
import { readAmount } from "@/lib/number";
import { Button, ErrorBox, Input, Modal, Spinner, useToast } from "@/components/ui";
import { QtyUnit } from "@app/components/QtyUnit";
import { useErpText } from "@app/lib/erpStrings";
import { useWriteOnce } from "@app/lib/writeOnce";
import "../orderStrings";
import type { PurchaseDetail } from "../api";

export function PriceModal({ order, onClose }: { order: PurchaseDetail | null; onClose: () => void }) {
  const { t, tf, named, lang } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [typed, setTyped] = useState<Record<string, string>>({});
  const [inclusive, setInclusive] = useState<boolean | null>(null);
  const vat = useQuery({ queryKey: ["settings", "vat"], queryFn: () => api.get<{ vat_registered: boolean; prices_include_vat: boolean }>("/settings/vat"), enabled: !!order });
  const lines = order?.waiting ?? [];
  const read = (id: string) => readAmount(typed[id] ?? "", 2);
  const priced = lines.filter((l) => (typed[l.id] ?? "").trim());
  const wrong = priced.filter((l) => read(l.id) === null);
  const total = priced.reduce((sum, l) => sum.plus(D(l.qty).times(read(l.id) ?? D(0))), D(0));
  const save = useWriteOnce({
    mutationFn: async (_: void, once) => once.post<{ receipt_number: string }>(`/purchases/${order!.id}/prices`, {
      items: priced.map((l) => ({ item_id: l.id, unit_cost: read(l.id)!.toString() })),
      ...(vat.data?.vat_registered ? { prices_include_vat: inclusive ?? vat.data.prices_include_vat } : {}),
    }),
    onSuccess: (r) => {
      toast("success", tf("السعر اتسجل {number}", { number: r.receipt_number }));
      for (const k of ["purchases", "purchase", "suppliers", "stock", "products"]) qc.invalidateQueries({ queryKey: [k] });
      onClose();
    },
  });
  useEffect(() => { setTyped({}); setInclusive(order?.prices_include_vat ?? null); save.reset(); }, [order]); // eslint-disable-line react-hooks/exhaustive-deps
  const issue = wrong.length ? tf("تكلفة «{name}» غير صحيحة", { name: named(wrong[0].product_name, wrong[0].product_name_en) }) : !priced.length ? t("اكتب سعر صنف واحد على الأقل") : "";
  return (
    <Modal open={!!order} onClose={onClose} title={tf("سعر البضاعة — {number}", { number: order?.po_number ?? "" })}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!issue && !save.isPending) save.mutate(); }}>
        <p className="text-xs text-muted">{t("اكتب سعر الوحدة من فاتورة المورد، أو 0 لو ببلاش. اللي تسيبه فاضي يفضل مستني سعره. القيمة تتسجل على حساب المورد بتاريخ النهارده، وتكلفة اللي اتباع منها تتظبط.")}</p>
        <ul role="list" className="rounded-xl border border-line">
          {lines.map((l) => {
            const name = named(l.product_name, l.product_name_en), cost = read(l.id);
            return (
              <li key={l.id} className="flex items-start justify-between gap-3 border-b border-line/60 p-3 last:border-0">
                <div className="min-w-0">
                  <p className="font-semibold"><bdi lang={lang(name)}>{name}</bdi></p>
                  <p className="text-[13px] text-muted"><span lang={lang(l.unit)}><QtyUnit qty={fq(l.qty)} unit={l.unit} /></span> · <span className="num" dir="ltr">{l.receipt_number}</span></p>
                  <p className="text-[13px] text-muted">{tf("محسوبة بـ {cost} للوحدة", { cost: moneyEGP(l.held_cost) })}</p>
                </div>
                <div className="flex w-32 shrink-0 flex-col gap-1">
                  <Input className="num h-11 w-full sm:h-9" inputMode="decimal" aria-label={tf("سعر {name}", { name })} value={typed[l.id] ?? ""}
                         aria-invalid={wrong.includes(l) || undefined} onChange={(e) => setTyped((x) => ({ ...x, [l.id]: e.target.value }))} />
                  {cost?.isZero() && <span className="text-xs text-muted">{t("ببلاش (هدية من المورد)")}</span>}
                </div>
              </li>
            );
          })}
        </ul>
        <div className="flex items-center justify-between text-sm">
          <span className="font-semibold text-muted">{t(vat.data?.vat_registered ? "القيمة على حساب المورد (قبل حساب الضريبة)" : "القيمة على حساب المورد")}</span>
          <span className="num text-lg font-black">{moneyEGP(total)}</span>
        </div>
        {vat.data?.vat_registered && (
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={inclusive ?? vat.data.prices_include_vat} onChange={(e) => setInclusive(e.target.checked)} />
            {t("التكلفة شاملة ضريبة القيمة المضافة (تُسجَّل ضريبة مدخلات، والمخزون بالتكلفة قبل الضريبة)")}
          </label>
        )}
        {issue && <p id="pr-missing" className="text-[13px] font-medium text-foreground">{issue}</p>}
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <Button type="submit" className="h-11 w-full font-bold" aria-describedby={issue ? "pr-missing" : undefined} disabled={!!issue || save.isPending}>
          {save.isPending ? <Spinner /> : t("سجّل السعر")}
        </Button>
      </form>
    </Modal>
  );
}
