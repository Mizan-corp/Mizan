import { useState } from "react";
import { Wallet } from "lucide-react";
import { D, readAmount } from "@/lib/format";
import { AmountInput } from "@app/components/AmountInput";
import { useBranch } from "@app/components/AppShell";
import type { Invoice } from "../types";
import type { ClinicActions } from "../useClinicActions";
import { ClinicModal, ModalActions } from "./ClinicModal";
import MoneyTo, { OtherWay, useMoneyTo } from "./MoneyTo";
import { labelClass } from "./formStyles";

/** A payment on a bill: how much, and where the money goes. */
export default function PayInvoiceDialog({ invoice, pay, onClose }: { invoice: Invoice; pay: ClinicActions["payInvoice"]; onClose: () => void }) {
  const left = D(invoice.patient_amount).minus(invoice.paid_amount).toDecimalPlaces(2);
  const { branchId } = useBranch();
  const to = useMoneyTo(invoice.warehouse_id ?? branchId);
  const [typed, setTyped] = useState(left.toString());
  const [busy, setBusy] = useState(false);
  const amount = readAmount(typed, 2);
  const tooMuch = !!amount?.gt(left);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy || !amount?.gt(0) || tooMuch || !to.ready) return;
    setBusy(true);
    const paid = await pay(invoice, amount.toNumber(), to.fields);
    setBusy(false);
    if (paid) onClose();
  };
  return (
    <ClinicModal title="تسجيل دفع" icon={<Wallet className="size-4" />} subtitle={invoice.invoice_ref} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <div>
          <label htmlFor="pay-amount" className={labelClass}>المبلغ للدفع (المتبقي: {left.toFixed(2)})</label>
          <AmountInput id="pay-amount" required positive value={typed} onChange={setTyped} />
          {tooMuch && <p role="alert" className="mt-1 text-xs text-destructive-ink">أكتر من الباقي.</p>}
        </div>
        <div>
          <MoneyTo id="pay-to" to={to} />
          <OtherWay to={to} className="-mx-3 h-11 text-primary" />
        </div>
        <ModalActions onCancel={onClose} submitLabel="تسجيل دفع" busy={busy || !amount?.gt(0) || tooMuch || !to.ready} />
      </form>
    </ClinicModal>
  );
}
