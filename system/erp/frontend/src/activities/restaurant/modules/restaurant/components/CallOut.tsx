// The name or the phone to call when a takeaway is ready. On an order that was sent it can still be put right.
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button, Input, Spinner, useToast } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import { liveKeys, type Order, ordersApi } from "../ordersApi";

export function CallOutBox({ value, onChange, disabled }: { value: string; onChange: (value: string) => void; disabled?: boolean }) {
  const { t } = useErpText();
  const said = t("الاسم أو الموبايل (اختياري)");
  return <Input className="h-11 w-full min-w-0 text-base" maxLength={60} autoComplete="off" enterKeyHint="done" placeholder={said} aria-label={said} disabled={disabled} value={value} onChange={(e) => onChange(e.target.value)} />;
}

export function SentCallOut({ order, branch }: { order: Order; branch: string }) {
  const { t } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const [value, setValue] = useState(order.call_out ?? "");
  const save = useMutation({
    mutationFn: () => ordersApi.callOut(order.id, value.trim() || null),
    onSuccess: async (now) => { setValue(now.call_out ?? ""); toast("success", t("اتحفظ")); await qc.invalidateQueries({ queryKey: liveKeys.orders(branch) }); },
    onError: (e) => toast("error", (e as Error).message),
  });
  const changed = value.trim() !== (order.call_out ?? "");
  return (
    <form className="flex shrink-0 gap-2" onSubmit={(e) => { e.preventDefault(); if (changed && !save.isPending) save.mutate(); }}>
      <CallOutBox value={value} onChange={setValue} disabled={save.isPending} />
      {changed && <Button type="submit" variant="outline" className="h-11 px-4" disabled={save.isPending}>{save.isPending && <Spinner />}{t("احفظ")}</Button>}
    </form>
  );
}
