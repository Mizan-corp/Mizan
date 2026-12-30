// A doctor numbers his own pad, so a prescription's number is never refused. When the same doctor's prescription with that number is on
// another invoice, the till says so before the money is taken, and the cashier goes on or corrects it.
import { useRef, useState } from "react";
import { ConfirmDialog } from "@/components/ui";
import { api } from "@/lib/api";
import { date } from "@/lib/format";
import { useErpText } from "@app/lib/erpStrings";
import "./strings";

interface Used { invoice_number: string | null; at: string }

/** The sale isn't held up for the answer: none in this time, and it goes on. The pharmacy's list marks it either way. */
const WAIT_MS = 3000;

export function useUsedNumber() {
  const [used, setUsed] = useState<(Used & { number: string }) | null>(null);
  const answer = useRef<(goOn: boolean) => void>(() => undefined), sure = useRef("");
  return {
    used,
    answer: (goOn: boolean) => { setUsed(null); answer.current(goOn); },
    /** Whether the sale goes on with this number: at once when nothing is typed, and when the cashier has said yes to it. */
    async goesOn(rx: Record<string, string>): Promise<boolean> {
      const number = rx.rx_number?.trim(), doctor = rx.doctor_name?.trim(), key = JSON.stringify([number, doctor]);
      if (!number || !doctor || sure.current === key) return true;
      const found = await api.get<Used | null>("/pharmacy/prescriptions/used", { number, doctor }, { timeoutMs: WAIT_MS }).catch(() => null);
      if (!found) return true;
      const goOn = await new Promise<boolean>((said) => { answer.current = said; setUsed({ ...found, number }); });
      if (goOn) sure.current = key;
      return goOn;
    },
    /** The next patient's prescription is asked about again. */
    forget: () => { sure.current = ""; },
  };
}

export function UsedNumberQuestion({ asked }: { asked: ReturnType<typeof useUsedNumber> }) {
  const { t, tf } = useErpText();
  // Apart from the sentence around it, and on one line: "INV-000007" isn't broken at its hyphen.
  const apart = (s: string) => `\u2068${s.replace(/-/g, "\u2060-\u2060")}\u2069`;
  // What it said stays while the window closes.
  const last = useRef(asked.used);
  if (asked.used) last.current = asked.used;
  const u = last.current;
  return (
    <ConfirmDialog
      open={!!asked.used} danger={false} title={t("رقم الروشتة ده اتكتب قبل كده")}
      message={u ? tf(u.invoice_number ? "الرقم {number} مكتوب لنفس الطبيب على الفاتورة {invoice} بتاريخ {date}." : "الرقم {number} مكتوب لنفس الطبيب على روشتة اتصرفت في العيادة بتاريخ {date}.",
        { number: apart(u.number), invoice: apart(u.invoice_number ?? ""), date: apart(date(u.at)) }) : ""}
      confirmLabel={t("كمّل البيع")} onConfirm={() => asked.answer(true)}
      backLabel={t("صحّح الرقم")} onClose={() => asked.answer(false)}
    />
  );
}
