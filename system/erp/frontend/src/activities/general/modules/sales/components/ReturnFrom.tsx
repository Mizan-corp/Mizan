// A return whose money went into a safe, a bank account or a wallet that can't pay it back now (empty, or stopped): the
// server said so by name, and the person picks where else it comes out of. Nothing is chosen for him. What a place holds
// comes only to who sees balances; for anyone else, one that turned out not to have enough is marked once it was tried.
// A sale paid in several places can ask again. A table paid in shares asks once, for all of it: the question then says what
// comes off the customer's account and what goes back to him.
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, ErrorBox, Modal, Select, Spinner } from "@/components/ui";
import { api } from "@/lib/api";
import { D, moneyEGP } from "@/lib/format";
import { useAuth } from "@/stores/auth";
import { useErpText } from "@app/lib/erpStrings";
import { unbroken } from "@app/lib/unbroken";
import type { OutOf, SaleRow, StuckAccount } from "../api";
import "../salesStrings";

interface Places {
  accounts: { id: string; name: string; kind: "safe" | "bank" | "wallet"; balance: string | null }[];
  drawer: { cash: string | null } | null;
}

const GROUPS = [["safe", "الخزائن"], ["bank", "الحسابات البنكية"], ["wallet", "المحافظ"]] as const;

export function ReturnFrom({ sale, stuck, tried, message, busy, onPick, onClose }: {
  sale: SaleRow; stuck: StuckAccount; tried: string[]; message: string; busy: boolean; onPick: (from: OutOf) => void; onClose: () => void;
}) {
  const { t, tf } = useErpText();
  const movesMoney = useAuth((s) => s.can)("finance");
  const [picked, setPicked] = useState("");
  const places = useQuery({ queryKey: ["return-from", sale.id], queryFn: () => api.get<Places>(`/sales/${sale.id}/return-from`), staleTime: 0 });
  const others = places.data?.accounts.filter((a) => a.id !== stuck.account) ?? [];
  const cannot = (value: string, holds: string | null) => tried.includes(value) || (holds !== null && D(holds).lt(stuck.amount));
  const held = picked === "drawer" ? places.data?.drawer?.cash : others.find((a) => a.id === picked)?.balance;
  const from = cannot(picked, held ?? null) ? "" : picked;
  const none = !!places.data && !others.length && !places.data.drawer;
  const noneHasIt = !!places.data && others.every((a) => cannot(a.id, a.balance)) && (!places.data.drawer || cannot("drawer", places.data.drawer.cash));
  const option = (value: string, name: string, holds: string | null) => {
    const short = cannot(value, holds);
    return (
      <option key={value} value={value} disabled={short}>
        {holds === null ? (short ? tf("{name}، مش كفاية", { name: `\u2068${name}\u2069` }) : name) : tf(short ? "{name}: {amount}، مش كفاية" : "{name}: {amount}", { name: `\u2068${name}\u2069`, amount: moneyEGP(holds) })}
      </option>
    );
  };
  const pick = () => {
    const account = others.find((a) => a.id === from);
    if (from === "drawer") onPick({ method: "cash" });
    else if (account?.kind === "wallet") onPick({ method: "wallet", wallet_id: account.id });
    else if (account) onPick({ method: account.kind === "bank" ? "bank" : "cash", safe_id: account.id });
  };

  return (
    <Modal open onClose={onClose} title={t("المرتجع يطلع منين؟")}>
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); if (from && !busy) pick(); }}>
        <p role="status" className="rounded-lg border border-line bg-muted/40 p-3 text-sm leading-relaxed">{message.replace(/(?<=\d) (?=ج\.م)|(?<=EGP) (?=\d)/g, "\u00a0")}</p>
        {!stuck.account && (
          <dl className="flex flex-col gap-1.5 text-sm">
            {([["ينزل من حساب العميل", stuck.off_account ?? "0"], ["يترجع للعميل", stuck.amount]] as const).map(([name, amount]) => D(amount).gt(0) && (
              <div key={name} className="flex items-center justify-between gap-2">
                <dt>{t(name)}</dt>
                <dd className="num shrink-0 whitespace-nowrap font-semibold">{moneyEGP(amount)}</dd>
              </div>
            ))}
          </dl>
        )}
        {places.isError ? <ErrorBox message={(places.error as Error).message} onRetry={() => places.refetch()} />
          : noneHasIt ? <p className="text-sm leading-relaxed">{none
            ? t(movesMoney ? "مفيش مكان تاني تطلع منه الفلوس دلوقتي. افتح وردية في فرع الفاتورة، أو شغّل خزنة أو محفظة."
              : "مفيش مكان تاني تطلع منه الفلوس دلوقتي. افتح وردية في فرع الفاتورة، أو كلّم المدير.")
            : movesMoney ? unbroken(tf("مفيش مكان تاني فيه {amount} دلوقتي. حوّل فلوس لخزنة أو حساب الأول، وبعدين سجّل المرتجع.", { amount: moneyEGP(stuck.amount) }))
              : t("مفيش مكان تاني فيه كفاية للمرتجع ده دلوقتي. اطلب من المدير يحوّل فلوس لخزنة أو حساب، وبعدين سجّل المرتجع.")}</p>
          : (
            <div>
              <label htmlFor="return-from" className="mb-1.5 block text-xs font-semibold">{t("المكان اللي هتطلع منه *")}</label>
              <Select id="return-from" value={from} onChange={(e) => setPicked(e.target.value)} disabled={!places.data}>
                <option value="">{t(places.data ? "اختار المكان" : "جارٍ التحميل…")}</option>
                {places.data?.drawer && option("drawer", t("درج ورديتك"), places.data.drawer.cash)}
                {GROUPS.map(([kind, label]) => {
                  const these = others.filter((a) => a.kind === kind);
                  return these.length > 0 && <optgroup key={kind} label={t(label)}>{these.map((a) => option(a.id, a.name, a.balance))}</optgroup>;
                })}
              </Select>
              {stuck.account && <p className="mt-2 text-xs leading-relaxed text-muted-foreground">{unbroken(tf("هيطلع منه {amount} لمرتجع الفاتورة {number}. المرتجع بيقول الفلوس دخلت فين وطلعت منين.", { amount: moneyEGP(stuck.amount), number: sale.invoice_number }))}</p>}
            </div>
          )}
        <div className="flex gap-2.5">
          <Button type="submit" variant="danger" className="h-10 flex-1 font-bold" disabled={!from || busy}>{busy ? <Spinner /> : t("تسجيل المرتجع")}</Button>
          <Button type="button" variant="ghost" className="h-10 flex-1 font-medium" onClick={onClose}>{t("رجوع")}</Button>
        </div>
      </form>
    </Modal>
  );
}
