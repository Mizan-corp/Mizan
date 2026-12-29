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
import { TenantLink } from "@app/lib/tenant";
import { buttonVariants } from "@/components/kit/button";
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

/** What cancelling a payment nobody took does, or why it can't be. */
interface NeverTaken { shortage: string; corrected_before: boolean; over: string; pays_back: string; left: boolean; unsure: boolean; refusal: string | null }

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
  const never = asks && happened === "never" && can("finance");

  const ways = useQuery({
    queryKey: ["give-back-from"], enabled: gives,
    queryFn: () => api.get<GiveBackFrom>("/customers/payments/give-back-from"),
  });
  const effect = useQuery({
    queryKey: ["never-taken", line.id], enabled: never, staleTime: 0,
    queryFn: () => api.get<NeverTaken>(`/customers/payments/${line.id}/never-taken`),
  });
  const writes = !asks || gives || (never && !!effect.data && !effect.data.refusal);
  const reverse = useMutation({
    mutationFn: () => {
      const [kind, id] = from.split(":");
      return api.post<{ expense_id?: string | null }>(`/customers/payments/${line.id}/reverse`,
        { reason: reason.trim(), ...(never ? { never_taken: true } : gives ? { [kind === "safe" ? "safe_id" : "shift_id"]: id } : {}) });
    },
    onSuccess: (done) => {
      sound.success();
      for (const key of ["customer-ledger", "safes", "wallets", "give-back-from", "never-taken", "expenses", "shift-summary", "shift-txs"]) qc.invalidateQueries({ queryKey: [key] });
      if (done?.expense_id) return;  // what a cashier who left is owed: it stays open, says so, and goes to it
      toast("success", t("اتلغت الدفعة ورجع المبلغ على حساب العميل"));
      onDone();
    },
    onError: () => sound.error(),
  });

  const ready = writes && reason.trim().length >= 3 && (!gives || !!from);
  const amount = { amount: moneyEGP(line.credit) };
  const option = (value: string, name: string, holds: string) => {
    const short = !!ways.data?.strict && D(holds).lt(line.credit);
    return <option key={value} value={value} disabled={short}>{tf(short ? "{name}: {amount}، مش كفاية" : "{name}: {amount}", { name, amount: moneyEGP(holds) })}</option>;
  };
  const refused = never ? effect.data?.refusal : null;
  const said = !asks || !happened ? null
    : !can("finance") ? t(happened === "back" ? "رد دفعة ورديتها اتقفلت محتاج حد معاه صلاحية المالية. اطلب منه يعمله من هنا."
      : "إلغاء دفعة ورديتها اتقفلت محتاج حد معاه صلاحية المالية. اطلب منه يعمله من هنا.")
    : refused ? t(refused)
    : never && effect.data && !D(effect.data.over).isZero()
      ? tf(effect.data.corrected_before ? "الباقي من عجز الوردية {short} بس. لو كمّلت، {over} هيتسجّلوا فلوس زيادة في الدرج."
        : "عجز الوردية كان {short} بس. لو كمّلت، {over} هيتسجّلوا فلوس زيادة في الدرج.",
        { short: moneyEGP(effect.data.shortage), over: moneyEGP(effect.data.over) })
      : null;
  const back = D(effect.data?.pays_back ?? 0);
  const does = never
    ? back.isZero() || effect.data?.left ? "{amount} ترجع على حساب العميل. أرقام الوردية المقفولة ما بتتغيرش."
      : "{amount} ترجع على حساب العميل، ويرجع للكاشير {back} في أول مرتب لسه ما اتعتمدش. أرقام الوردية المقفولة ما بتتغيرش."
    : gives ? "بيتسجّل بتاريخ النهارده، ويرجع {amount} على حساب العميل. أرقام الوردية المقفولة ما بتتغيرش."
    : line.in_drawer && line.method !== "wallet"
      ? "يخرج مبلغ {amount} من درج الوردية المفتوحة، ويعود مستحقاً على العميل. تبقى الدفعة وإلغاؤها في الكشف."
      : "يخرج مبلغ {amount} من الخزنة أو المحفظة التي استلمته، ويعود مستحقاً على العميل. تبقى الدفعة وإلغاؤها في الكشف.";

  const title = en ? "Cancel a payment" : "إلغاء دفعة";
  if (reverse.data?.expense_id) {
    return (
      <Modal open onClose={onDone} title={title}>
        <div className="flex flex-col gap-4">
          <p role="status" className="text-sm leading-relaxed">{tf("اتلغت الدفعة ورجع المبلغ على حساب العميل، واتسجّل للكاشير مصروف مسودة بـ {back}.", { back: moneyEGP(back) })}</p>
          <div className="flex gap-2.5">
            <TenantLink to={`/finance?expense=${reverse.data.expense_id}`} className={buttonVariants({ className: "h-10 flex-1 font-bold" })}>{t("افتح المصروف")}</TenantLink>
            <Button type="button" variant="ghost" className="h-10 flex-1 font-medium" onClick={onDone}>{t("رجوع")}</Button>
          </div>
        </div>
      </Modal>
    );
  }
  return (
    <Modal open onClose={onClose} title={title}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (!reverse.isPending && ready) reverse.mutate(); }}>
        {reverse.isError ? <ErrorBox message={(reverse.error as Error).message} /> : (
          <>
            {asks && (
              <fieldset className="flex flex-col gap-2">
                <legend className="mb-3 text-xs font-semibold [word-spacing:0.15em]">{tf("وردية الدفعة دي اتقفلت. حصل إيه في الـ {amount}؟", amount)}</legend>
                {([["back", "الفلوس رجعت للعميل"], ["never", "الفلوس ما اتاخدتش أصلًا"]] as const).map(([value, label]) => (
                  <label key={value} className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border border-line px-3 py-2 text-sm has-checked:border-primary has-checked:bg-primary/5">
                    <input type="radio" name="happened" className="size-4 shrink-0 accent-primary" checked={happened === value} onChange={() => setHappened(value)} />
                    {t(label)}
                  </label>
                ))}
              </fieldset>
            )}
            {said && <p role="status" className="rounded-lg border border-line bg-muted/40 p-3 text-sm leading-relaxed">{said}</p>}
            {never && (effect.isPending ? <p className="flex min-h-11 items-center"><Spinner /></p>
              : effect.isError && <ErrorBox message={(effect.error as Error).message} onRetry={() => effect.refetch()} />)}
            {writes && (
              <>
                <p className="text-xs text-muted-foreground leading-relaxed">
                  {tf(does, { ...amount, back: moneyEGP(back) })}
                </p>
                {never && effect.data?.unsure && (
                  <p className="rounded-lg border border-line bg-muted/40 p-3 text-sm leading-relaxed">
                    {tf("مش واضح أنهي خصم في المرتبات بتاع الوردية دي، فالكاشير مش هيرجعله حاجة لوحدها. راجع خصوماته، ولو العجز ده اتخصم منه، سجّله مكافأة بـ {back}.", { back: moneyEGP(D(line.credit).minus(effect.data.over)) })}
                  </p>
                )}
                {never && effect.data?.left && (
                  <p className="text-xs text-muted-foreground leading-relaxed">
                    {tf("الكاشير ساب الشغل. الـ {back} اللي ليه هتتسجّل مصروف مسودة باسمه، ولما تسلّمهاله اعتمد المصروف من الخزنة اللي طلعت منها.", { back: moneyEGP(back) })}
                  </p>
                )}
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
          {!reverse.isError && writes && (
            <Button type="submit" variant="danger" className="h-10 flex-1 font-bold" disabled={reverse.isPending || !ready}>
              {reverse.isPending ? <Spinner /> : t(gives ? "سجّل رجوع الفلوس" : "إلغاء الدفعة")}
            </Button>
          )}
          <Button key={reverse.isError ? "refused" : "asked"} type="button" autoFocus={reverse.isError} variant={reverse.isError || !writes ? "outline" : "ghost"}
                  className="h-10 flex-1 font-medium" onClick={onClose}>{t("رجوع")}</Button>
        </div>
      </form>
    </Modal>
  );
}
