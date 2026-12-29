// Goods that arrived without a supplier and weren't paid in full (before that was refused): what is left of them goes on
// the account of the supplier chosen here.
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { moneyEGP } from "@/lib/format";
import { Button, ErrorBox, Modal, Spinner, useToast } from "@/components/ui";
import { useErpText } from "@app/lib/erpStrings";
import type { PurchaseDetail } from "../api";
import { SupplierField, useSupplierChoice } from "./SupplierField";

export function ChooseSupplierModal({ order, onClose }: { order: PurchaseDetail; onClose: () => void }) {
  const { t, tf } = useErpText();
  const { toast } = useToast();
  const qc = useQueryClient();
  const choice = useSupplierChoice();
  const put = useMutation({
    mutationFn: async () => api.post<{ supplier_name: string; added: string }>(`/purchases/${order.id}/supplier`, { supplier_id: await choice.save() }),
    onSuccess: (r) => {
      toast("success", tf("اتسجل {amount} على حساب {name}", { amount: moneyEGP(r.added), name: r.supplier_name }));
      for (const k of ["purchases", "suppliers"]) qc.invalidateQueries({ queryKey: [k] });
      onClose();
    },
  });
  return (
    <Modal open onClose={onClose} title={t("مورد البضاعة دي مين؟")}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (choice.ready && !put.isPending) put.mutate(); }}>
        <p className="text-sm text-muted">{tf("الباقي {amount} هيتسجل على حسابه بتاريخ النهارده.", { amount: moneyEGP(order.owed_to_nobody) })}</p>
        <SupplierField choice={choice} />
        {put.isError && <ErrorBox message={(put.error as Error).message} />}
        <Button type="submit" className="h-11 w-full font-bold" disabled={!choice.ready || put.isPending}>
          {put.isPending ? <Spinner /> : t("سجّل على حسابه")}
        </Button>
      </form>
    </Modal>
  );
}
