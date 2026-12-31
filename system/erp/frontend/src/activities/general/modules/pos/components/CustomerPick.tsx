import { Search, UserPlus } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";

import { Button, ErrorBox, Input, Spinner } from "@/components/ui";
import { api, isUnreachable } from "@/lib/api";
import { D, latinDigits, moneyEGP } from "@/lib/format";
import { useHasKeys } from "@/lib/keyboard";
import { useAuth } from "@/stores/auth";
import { useConnection } from "@app/lib/connection";
import { useErpText } from "@app/lib/erpStrings";
import { FOUND, type PayCustomer, useCustomersPast, useKeepCustomers } from "../customers";
import { Name } from "./Name";
import "../payStrings";

/** Letters that are typed either way: «أحمد» is found by «احمد», «مكتبه» by «مكتبة». */
const plain = (s: string) => latinDigits(s).toLowerCase().replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه");

export function findCustomers<C extends PayCustomer>(list: C[], typed: string): C[] {
  const words = plain(typed).split(/\s+/).filter(Boolean);
  // A number however either is spaced, with the country's code or without: as the server looks for it.
  const typedNumber = plain(typed).replace(/[\s().-]/g, ""), number = /^\+?\d+$/.test(typedNumber) && typedNumber.replace("+", "").slice(-10);
  return list.filter((c) => words.every((w) => plain(c.name).includes(w)) || (number && latinDigits(c.phone ?? "").replace(/\D/g, "").includes(number)));
}

/** Whose account: name or phone, and what he owes or has. Who may add customers adds one here, chosen at once. */
export function CustomerPick({ customers, failed, onRetry, picked, onPick, onBack }: {
  /** Undefined while they load, or when they couldn't (`failed`). */
  customers?: PayCustomer[]; failed?: string; onRetry: () => void; picked: string | null; onPick: (c: PayCustomer | null) => void;
  /** Not in a sheet, which has its own title and way back. */
  onBack?: () => void;
}) {
  const { t } = useErpText();
  const keys = useHasKeys();
  const mayAdd = useAuth((s) => s.can)("customers"), reachable = useConnection((s) => s.reachable);
  const [typed, setTyped] = useState("");
  const [adding, setAdding] = useState(false);
  const here = findCustomers(customers ?? [], typed);
  const past = useCustomersPast(typed, customers), keep = useKeepCustomers();
  const found = [...here, ...past.found.filter((c) => !here.some((x) => x.id === c.id))];
  const pick = async (c: PayCustomer) => { if (!here.includes(c)) await keep([c]); onPick(c); };
  const box = `flex min-w-0 flex-1 flex-col gap-2 ${keys ? "min-h-0" : "min-h-[75svh]" /* the box stays above a phone's keyboard */}`;
  if (adding) return <div className={box}><NewCustomer typed={typed} onDone={async (c) => { await keep([c]); onPick(c); }} onBack={() => setAdding(false)} /></div>;
  return (
    <div className={box}>
      {onBack && <Heading onBack={onBack}>{t("اختار العميل")}</Heading>}
      <div className="relative">
        <Search className="pointer-events-none absolute inset-y-0 start-3 my-auto size-5 text-muted-foreground" aria-hidden />
        <Input
          autoFocus={keys} value={typed} onChange={(e) => setTyped(e.target.value)} aria-label={t("اسم العميل أو رقمه")} placeholder={t("اسم العميل أو رقمه")}
          className="h-12 ps-10 text-base"
          onKeyDown={(e) => {
            if (e.key === "Enter" && typed.trim() && found.length === 1 && !past.waiting) { e.preventDefault(); void pick(found[0]); }
            if (e.key === "Escape" && onBack) { e.stopPropagation(); onBack(); }
          }}
        />
      </div>
      {mayAdd && (reachable ? (
        <button type="button" onClick={() => setAdding(true)} className="flex min-h-12 flex-none items-center gap-3 rounded-lg px-1 text-start font-semibold text-primary hover:bg-muted/60">
          <UserPlus className="size-5 shrink-0" aria-hidden />{t("ضيف عميل جديد")}</button>
      ) : <p className="px-1 text-sm text-muted-foreground">{t("عشان تضيف عميل جديد محتاج نت.")}</p>)}
      <ul className="min-h-0 flex-1 divide-y divide-line overflow-y-auto">
        {picked && !typed && <li><button type="button" className="min-h-12 w-full px-1 text-start font-semibold text-primary" onClick={() => onPick(null)}>{t("من غير عميل")}</button></li>}
        {found.map((c) => (
          <li key={c.id}>
            <One c={c} picked={c.id === picked} onPick={() => void pick(c)} />
          </li>
        ))}
        {!customers || past.waiting ? <li className="grid place-items-center py-6">{failed && !customers ? <ErrorBox message={failed} onRetry={onRetry} /> : <Spinner />}</li>
          : past.unsure ? <li className="py-6 text-center text-sm text-muted-foreground">{t(found.length ? "دول المحفوظين على الجهاز بس. الباقي محتاج نت." : "مش من المحفوظين على الجهاز، والباقي محتاج نت.")}</li>
            : !found.length ? <li className="py-6 text-center text-sm text-muted-foreground">{t(typed.trim() ? "مفيش عميل بالاسم ده." : "مفيش عملاء متسجّلين لسه.")}</li>
              : past.more && (!typed.trim() || past.found.length >= FOUND) && <li className="py-6 text-center text-sm text-muted-foreground">{t("فيه عملاء تاني. اكتب الاسم أو الرقم.")}</li>}
      </ul>
    </div>
  );
}

const Heading = ({ children, onBack, busy }: { children: ReactNode; onBack: () => void; busy?: boolean }) => {
  const { t } = useErpText();
  return (
    <div className="flex items-center justify-between gap-3">
      <h3 className="font-bold">{children}</h3>
      <button type="button" disabled={busy} className="-me-2 min-h-11 px-2 font-semibold text-primary hover:underline" onClick={onBack}>{t("ارجع")}</button>
    </div>
  );
};

function One({ c, picked = false, stopped = false, onPick }: { c: PayCustomer; picked?: boolean; stopped?: boolean; onPick: () => void }) {
  const words = useErpText();
  return (
    <button type="button" aria-current={picked ? "true" : undefined} disabled={stopped} onClick={onPick}
      className="flex min-h-14 w-full items-center justify-between gap-3 rounded-lg px-1 py-2 text-start hover:bg-muted/60 disabled:hover:bg-transparent aria-[current]:bg-primary/8">
      <span className="min-w-0"><b className="font-semibold"><Name>{c.name}</Name></b>{c.phone && <small className="num text-muted-foreground">{c.phone}</small>}</span>
      {stopped ? <span className="shrink-0 text-sm font-semibold text-warning-ink">{words.t("حسابه موقوف")}</span> : <Standing balance={c.balance} say={words} />}
    </button>
  );
}

interface Known { phone: string | null; wrong: { ar: string; en: string } | null; customers: (PayCustomer & { is_active: boolean })[] }

/** A customer the shop hasn't got, from what was typed to find him. One it has by this number is offered, never made twice;
 * with no number, one of the same name is asked about first. */
function NewCustomer({ typed, onDone, onBack }: { typed: string; onDone: (c: PayCustomer) => Promise<void>; onBack: () => void }) {
  const { t, en } = useErpText();
  const number = /^[\d٠-٩۰-۹+\s()-]+$/.test(typed.trim());
  const [name, setName] = useState(number ? "" : typed.trim());
  const [phone, setPhone] = useState(number ? latinDigits(typed.trim()) : "");
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<{ name?: string; phone?: string; both?: string }>({});
  const [known, setKnown] = useState<Known["customers"]>([]);
  const nameBox = useRef<HTMLInputElement>(null), phoneBox = useRef<HTMLInputElement>(null);
  const again = () => { setWrong({}); setKnown([]); };

  const add = async () => {
    if (busy) return;
    if (!name.trim()) { setWrong({ name: t("اكتب اسم العميل.") }); nameBox.current?.focus(); return; }
    setBusy(true); setWrong({});
    try {
      const asked = known.length > 0 && !phone.trim(); // another of the same name, said so
      const has = asked ? null : await api.get<Known>("/customers/known", phone.trim() ? { phone: phone.trim() } : { name: name.trim() }, { timeoutMs: 8000 });
      if (has?.wrong) { setWrong({ phone: has.wrong[en ? "en" : "ar"] }); phoneBox.current?.focus(); return; }
      if (has?.customers.length) { setKnown(has.customers); return; }
      await onDone(await api.post<PayCustomer>("/customers", { name: name.trim(), phone: has?.phone ?? null }, { timeoutMs: 15_000 }));
    } catch (e) {
      setWrong({ both: isUnreachable(e) ? t("مفيش رد، وإضافة عميل محتاجة نت. جرّب تاني.") : (e as Error).message });
    } finally {
      setBusy(false);
    }
  };

  const field = "h-12 rounded-xl text-lg", box = "flex flex-col gap-1.5 font-semibold", says = "font-semibold text-destructive-ink";
  return (
    <form noValidate autoComplete="off" className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-px text-base" onSubmit={(e) => { e.preventDefault(); void add(); }}
      onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); onBack(); } }}>
      <Heading onBack={onBack} busy={busy}>{t("عميل جديد")}</Heading>
      <label className={box}>{t("الاسم")}
        <Input ref={nameBox} autoFocus={!name} value={name} maxLength={128} autoComplete="off" spellCheck={false} aria-invalid={!!wrong.name || undefined} className={field}
          onChange={(e) => { setName(e.target.value); again(); }}
          onKeyDown={(e) => { if (e.key === "Enter" && !phone.trim()) { e.preventDefault(); phoneBox.current?.focus(); } }} /></label>
      {wrong.name && <p role="alert" className={says}>{wrong.name}</p>}
      <label className={box}>{t("رقم التليفون (لو معاك)")}
        <Input ref={phoneBox} autoFocus={!!name} value={phone} dir="ltr" inputMode="tel" maxLength={32} autoComplete="off" aria-invalid={!!wrong.phone || undefined} className={`num ${field}`}
          onChange={(e) => { setPhone(latinDigits(e.target.value)); again(); }} /></label>
      {wrong.phone && <p role="alert" className={says}>{wrong.phone}</p>}
      {known.length > 0 && (
        <div role="status" className="rounded-xl border border-line px-3 pt-2.5 pb-1">
          <p className="font-semibold">{t(phone.trim() ? "الرقم ده متسجّل عندك. اختاره:" : "الاسم ده متسجّل عندك. لو هو، اختاره:")}</p>
          {known.map((c) => <One key={c.id} c={c} stopped={!c.is_active} onPick={() => void onDone(c)} />)}
          {known.some((c) => !c.is_active) && <p className="pb-2 text-sm text-muted-foreground">{t("الحساب الموقوف بيتشغّل من «العملاء» الأول.")}</p>}
        </div>
      )}
      {wrong.both && <p role="alert" className={says}>{wrong.both}</p>}
      {!(known.length && phone.trim()) && <Button type="submit" disabled={busy} className="h-12 flex-none text-base">{busy ? <Spinner /> : t(known.length ? "ده عميل تاني، ضيفه" : "ضيفه واختاره")}</Button>}
    </form>
  );
}

/** «عليه 50 ج.م» for a debt, «ليه 50 ج.م» for money of his. */
export function Standing({ balance, say: { t, tf } }: { balance: string; say: Pick<ReturnType<typeof useErpText>, "t" | "tf"> }) {
  const b = D(balance);
  if (b.isZero()) return <span className="shrink-0 text-sm text-muted-foreground">{t("مفيش عليه")}</span>;
  return <span className={`shrink-0 text-sm font-bold tabular-nums ${b.gt(0) ? "" : "text-success-ink"}`}>{tf(b.gt(0) ? "عليه {amount}" : "ليه {amount}", { amount: moneyEGP(b.abs()) })}</span>;
}
