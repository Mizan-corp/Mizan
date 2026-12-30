import { Search } from "lucide-react";
import { useState } from "react";

import { ErrorBox, Input, Spinner } from "@/components/ui";
import { D, latinDigits, moneyEGP } from "@/lib/format";
import { useHasKeys } from "@/lib/keyboard";
import { useErpText } from "@app/lib/erpStrings";
import { Name } from "./Name";
import "../payStrings";

export interface PayCustomer { id: string; name: string; phone?: string | null; balance: string; credit_limit?: string | null }

/** Letters that are typed either way: «أحمد» is found by «احمد», «مكتبه» by «مكتبة». */
const plain = (s: string) => latinDigits(s).toLowerCase().replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");

export function findCustomers<C extends PayCustomer>(list: C[], typed: string): C[] {
  const words = plain(typed).split(/\s+/).filter(Boolean);
  const digits = plain(typed).replace(/[\s-]/g, "");
  return list.filter((c) => words.every((w) => plain(c.name).includes(w)) || (/^\d+$/.test(digits) && (c.phone ?? "").replace(/[\s-]/g, "").includes(digits)));
}

/** Whose account: name or phone, and what he owes or has. */
export function CustomerPick({ customers, failed, onRetry, picked, onPick, onBack }: {
  /** Undefined while they load, or when they couldn't (`failed`). */
  customers?: PayCustomer[]; failed?: string; onRetry: () => void; picked: string | null; onPick: (c: PayCustomer | null) => void;
  /** Not in a sheet, which has its own title and way back. */
  onBack?: () => void;
}) {
  const { t, tf } = useErpText();
  const keys = useHasKeys();
  const [typed, setTyped] = useState("");
  const found = findCustomers(customers ?? [], typed);
  return (
    <div className={`flex min-w-0 flex-1 flex-col gap-2 ${keys ? "min-h-0" : "min-h-[75svh]" /* the box stays above a phone's keyboard */}`}>
      {onBack && <div className="flex items-center justify-between gap-3">
        <h3 className="font-bold">{t("اختار العميل")}</h3>
        <button type="button" className="-me-2 min-h-11 px-2 font-semibold text-primary hover:underline" onClick={onBack}>{t("ارجع")}</button>
      </div>}
      <div className="relative">
        <Search className="pointer-events-none absolute inset-y-0 start-3 my-auto size-5 text-muted-foreground" aria-hidden />
        <Input
          autoFocus={keys} value={typed} onChange={(e) => setTyped(e.target.value)} aria-label={t("اسم العميل أو رقمه")} placeholder={t("اسم العميل أو رقمه")}
          className="h-12 ps-10 text-base"
          onKeyDown={(e) => {
            if (e.key === "Enter" && typed.trim() && found.length === 1) { e.preventDefault(); onPick(found[0]); }
            if (e.key === "Escape" && onBack) { e.stopPropagation(); onBack(); }
          }}
        />
      </div>
      <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {picked && !typed && <li><button type="button" className="min-h-12 w-full px-1 text-start font-semibold text-primary" onClick={() => onPick(null)}>{t("من غير عميل")}</button></li>}
        {found.map((c) => (
          <li key={c.id}>
            <button type="button" aria-current={c.id === picked ? "true" : undefined} onClick={() => onPick(c)}
              className="flex min-h-14 w-full items-center justify-between gap-3 rounded-lg px-1 py-2 text-start hover:bg-muted/60 aria-[current]:bg-primary/8">
              <span className="min-w-0"><b className="font-semibold"><Name>{c.name}</Name></b>{c.phone && <small className="num text-muted-foreground">{c.phone}</small>}</span>
              <Standing balance={c.balance} say={{ t, tf }} />
            </button>
          </li>
        ))}
        {!customers ? <li className="grid place-items-center py-6">{failed ? <ErrorBox message={failed} onRetry={onRetry} /> : <Spinner />}</li>
          : !found.length && <li className="py-6 text-center text-sm text-muted-foreground">{t(typed.trim() ? "مفيش عميل بالاسم ده." : "مفيش عملاء متسجّلين لسه.")}</li>}
      </ul>
    </div>
  );
}

/** «عليه 50 ج.م» for a debt, «ليه 50 ج.م» for money of his. */
export function Standing({ balance, say: { t, tf } }: { balance: string; say: Pick<ReturnType<typeof useErpText>, "t" | "tf"> }) {
  const b = D(balance);
  if (b.isZero()) return <span className="shrink-0 text-sm text-muted-foreground">{t("مفيش عليه")}</span>;
  return <span className={`shrink-0 text-sm font-bold tabular-nums ${b.gt(0) ? "" : "text-success-ink"}`}>{tf(b.gt(0) ? "عليه {amount}" : "ليه {amount}", { amount: moneyEGP(b.abs()) })}</span>;
}
