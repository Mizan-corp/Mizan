// Records what was wasted. Nothing is filled in beforehand: the quantity, its unit, the cost and the
// reason are what the kitchen says (a cost of 0 is allowed, an empty one isn't). The server signs it.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/kit/button";
import { ErrorBox, Input, Modal, Select, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { readAmount } from "@/lib/format";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { useCurrency } from "@app/lib/currency";
import { sound } from "@/lib/sound";

const EMPTY = { item_name: "", qty: "", unit: "", estimated_cost: "", reason: "", notes: "" };
const UNITS = ["كجم", "قطعة", "لتر", "عبوة"];
const REASONS = [
  ["prep_waste", "هادر تحضير وتشغيل"],
  ["expired", "انتهاء صلاحية"],
  ["spoiled", "تلف وسوء تخزين"],
  ["customer_return", "مرتجع من العميل"],
];

export function WasteDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const { toast } = useToast();
  const cur = useCurrency();
  const [f, setF] = useState(EMPTY);
  const set = (patch: Partial<typeof EMPTY>) => setF({ ...f, ...patch });
  const save = useMutation({
    mutationFn: () => api.post("/modules/restaurant/waste", { ...f, qty: readAmount(f.qty)?.toNumber(), estimated_cost: readAmount(f.estimated_cost, 2)?.toNumber(), notes: f.notes || null }),
    onSuccess: () => {
      sound.success();
      toast("success", `سُجّل هادر ${f.item_name}`);
      void qc.invalidateQueries({ queryKey: ["restaurant-waste"] });
      setF(EMPTY);
      onClose();
    },
    onError: () => sound.error(),
  });
  const unread = !!amountProblem(f.qty, { places: 3, positive: true }) || !!amountProblem(f.estimated_cost);
  const label = "mb-1 block text-xs font-semibold text-foreground";
  return (
    <Modal open={open} onClose={onClose} title="تسجيل هادر أو تالف جديد">
      <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); if (!save.isPending && !unread) save.mutate(); }}>
        <div>
          <label htmlFor="waste-item" className={label}>اسم الصنف أو المادة الأولية *</label>
          <Input id="waste-item" required maxLength={128} placeholder="مثال: طماطم" value={f.item_name} onChange={(e) => set({ item_name: e.target.value })} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="waste-qty" className={label}>الكمية التالفة *</label>
            <AmountInput id="waste-qty" places={3} positive required value={f.qty} onChange={(qty) => set({ qty })} />
          </div>
          <div>
            <label htmlFor="waste-unit" className={label}>الوحدة *</label>
            <Select id="waste-unit" required value={f.unit} onChange={(e) => set({ unit: e.target.value })}>
              <option value="">اختر الوحدة</option>
              {UNITS.map((u) => <option key={u} value={u}>{u}</option>)}
            </Select>
          </div>
          <div>
            <label htmlFor="waste-cost" className={label}>التكلفة ({cur}) *</label>
            <AmountInput id="waste-cost" required value={f.estimated_cost} onChange={(estimated_cost) => set({ estimated_cost })} />
          </div>
          <div>
            <label htmlFor="waste-reason" className={label}>سبب التلف *</label>
            <Select id="waste-reason" required value={f.reason} onChange={(e) => set({ reason: e.target.value })}>
              <option value="">اختر السبب</option>
              {REASONS.map(([id, text]) => <option key={id} value={id}>{text}</option>)}
            </Select>
          </div>
        </div>
        <div>
          <label htmlFor="waste-notes" className={label}>ملاحظات</label>
          <Input id="waste-notes" maxLength={256} value={f.notes} onChange={(e) => set({ notes: e.target.value })} />
        </div>
        {save.isError && <ErrorBox message={(save.error as Error).message} />}
        <div className="mt-2 flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={onClose}>إلغاء</Button>
          <Button type="submit" className="font-bold" disabled={save.isPending}>تسجيل الهادر</Button>
        </div>
      </form>
    </Modal>
  );
}
