// Undoing a customer's payment, from his statement. One in a safe, a wallet or an open drawer goes back out of there. Once the
// shift that took it is closed, its drawer was counted with the money in it: what became of the money is asked first.
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button, ErrorBox, Input, Modal, Select, Spinner, useToast } from "@/components/ui";
import { api } from "@/lib/api";
import { D, moneyEGP } from "@/lib/format";
import { sound } from "@/lib/sound";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import "../contactsStrings";

export interface PaymentLine {
  id: string;
  credit: number;
  method: string | null;
  /** It went into a cashier's drawer; `shift_closed`: that shift is closed since. */
  in_drawer: boolean;
  shift_closed: boolean;
}

interface GiveBackFrom {
  strict: boolean;
  safes: { id: string; name: string; balance: string }[];
  drawers: { id: string; branch: string | null; cashier: string | null; cash: string }[];
}

type Happened = "back" | "never";

export function ReversePaymentDialog({ line, onClose, onDone }: { line: PaymentLine; onClose: () => void; onDone: () => void }) {
  const { t, tf, en } = useErpText();
  const can = useAuth((s) => s.can);
  const { toast } = useToast();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const [happened, setHappened] = useState<Happened | "">("");
  const [from, setFrom] = useState("");
  const asks = line.in_drawer && line.shift_closed && line.method !== "wallet";
  const gives = asks && happened === "back" && can("finance");

  const ways = useQuery({
    queryKey: ["give-back-from"], enabled: gives,
    queryFn: () => api.get<GiveBackFrom>("/customers/payments/give-back-from"),
  });
  const reverse = useMutation({
    mutationFn: () => {
      const [kind, id] = from.split(":");
      return api.post(`/customers/payments/${line.id}/reverse`,
        { reason: reason.trim(), ...(gives ? { [kind === "safe" ? "safe_id" : "shift_id"]: id } : {}) });
    },
    onSuccess: () => {
      sound.success();
      toast("success", t("اتلغت الدفعة ورجع المبلغ على حساب العميل"));
      for (const key of ["customer-ledger", "safes", "wallets", "give-back-from", "shift-summary", "shift-txs"]) qc.invalidateQueries({ queryKey: [key] });
      onDone();
    },
    onError: () => sound.error(),
  });

  const ready = reason.trim().length >= 3 && (!gives || !!from);
  const amount = { amount: moneyEGP(line.credit) };
  const option = (value: string, name: string, holds: string) => {
    const short = !!ways.data?.strict && D(holds).lt(line.credit);
    return <option key={value} value={value} disabled={short}>{tf(short ? "{name}: {amount}، مش كفاية" : "{name}: {amount}", { name, amount: moneyEGP(holds) })}</option>;
  };
  const said = !asks ? null
    : happened === "never" ? t("الوردية اتقفلت والدفعة دي محسوبة فيها، فإلغاؤها هيغيّر عجز الكاشير ومرتبه. ميزان لسه ما بيعملش ده. سيبها زي ما هي، وما تعدّلش رصيد العميل بإيدك عشان الربح ما يطلعش غلط.")
    : happened === "back" && !gives ? t("رد دفعة ورديتها اتقفلت محتاج حد معاه صلاحية المالية. اطلب منه يعمله من هنا.") : null;

  return (
    <Modal open onClose={onClose} title={en ? "Cancel a payment" : "إلغاء دفعة"}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!reverse.isPending && ready) reverse.mutate(); }}>
        {reverse.isError ? <ErrorBox message={(reverse.error as Error).message} /> : (
          <>
            {asks && (
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-3 text-xs font-semibold [word-spacing:0.15em]">{tf("وردية الدفعة دي اتقفلت. حصل إيه في الـ {amount}؟", amount)}</legend>
                {([["back", "الفلوس رجعت للعميل"], ["never", "الفلوس ما اتاخدتش أصلًا"]] as const).map(([value, label]) => (
                  <label key={value} className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border border-line px-3 text-sm has-checked:border-primary has-checked:bg-primary/5">
                    <input type="radio" name="happened" className="size-4 accent-primary" checked={happened === value} onChange={() => setHappened(value)} />
                    {t(label)}
                  </label>
                ))}
              </fieldset>
            )}
            {said && <p role="status" className="rounded-lg border border-line bg-muted/40 p-3 text-sm leading-relaxed">{said}</p>}
            {(!asks || gives) && (
              <>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  {tf(gives ? "بيتسجّل بتاريخ النهارده، ويرجع {amount} على حساب العميل. أرقام الوردية المقفولة ما بتتغيرش."
                    : line.in_drawer && line.method !== "wallet"
                    ? "يخرج مبلغ {amount} من درج الوردية المفتوحة، ويعود مستحقاً على العميل. تبقى الدفعة وإلغاؤها في الكشف."
                    : "يخرج مبلغ {amount} من الخزنة أو المحفظة التي استلمته، ويعود مستحقاً على العميل. تبقى الدفعة وإلغاؤها في الكشف.", amount)}
                </p>
                {gives && (ways.isError ? <ErrorBox message={(ways.error as Error).message} onRetry={() => ways.refetch()} /> : (
                  <div>
                    <label htmlFor="give-from" className="mb-1.5 block text-xs font-semibold">{t("طلعت منين؟ *")}</label>
                    <Select id="give-from" value={from} onChange={(e) => setFrom(e.target.value)} disabled={!ways.data}>
                      <option value="">{t(ways.data ? "اختار الخزنة أو الدرج" : "جارٍ التحميل…")}</option>
                      {!!ways.data?.safes.length && (
                        <optgroup label={t("الخزائن")}>{ways.data.safes.map((s) => option(`safe:${s.id}`, s.name, s.balance))}</optgroup>
                      )}
                      {!!ways.data?.drawers.length && (
                        <optgroup label={t("أدراج مفتوحة")}>
                          {ways.data.drawers.map((d) => option(`drawer:${d.id}`, [d.branch, d.cashier].filter(Boolean).join(" · "), d.cash))}
                        </optgroup>
                      )}
                    </Select>
                  </div>
                ))}
                <div>
                  <label htmlFor="reverse-reason" className="mb-1.5 block text-xs font-semibold">{t("السبب *")}</label>
                  <Input id="reverse-reason" autoFocus={!asks} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
                </div>
              </>
            )}
          </>
        )}
        <div className="flex gap-2.5">
          {!reverse.isError && (!asks || gives) && (
            <Button type="submit" variant="danger" className="h-10 flex-1 font-bold" disabled={reverse.isPending || !ready}>
              {reverse.isPending ? <Spinner /> : t(gives ? "سجّل رجوع الفلوس" : "إلغاء الدفعة")}
            </Button>
          )}
          <Button key={reverse.isError ? "refused" : "asked"} type="button" autoFocus={reverse.isError} variant={reverse.isError || said ? "outline" : "ghost"}
                  className="h-10 flex-1 font-medium" onClick={onClose}>{t("رجوع")}</Button>
        </div>
      </form>
    </Modal>
  );
}
