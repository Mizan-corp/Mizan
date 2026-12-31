// Money never goes into no account (finance/services/accounts.py, `check`). Where a way of paying has none to go into, whoever runs
// the money adds one by its name, there, and goes on; anybody else is told who to ask.
import { useId, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button, Input } from "@/components/ui";
import { api, isUnreachable } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { useOwnBranches } from "./BranchNote";

const WORDS = {
  bank: {
    none: "مفيش حساب بنكي لسه تدخل فيه الفلوس.", ask: "اطلب من المدير يضيف حساب بنكي.", open: "ضيف حساب بنكي",
    name: "اسم الحساب البنكي", example: "مثلًا: بنك مصر", add: "ضيفه وكمّل", empty: "اكتب اسم الحساب.",
  },
  wallet: {
    none: "مفيش محفظة لسه تدخل فيها الفلوس.", ask: "اطلب من المدير يضيف محفظة.", open: "ضيف محفظة",
    name: "اسم المحفظة", example: "مثلًا: فودافون كاش", add: "ضيفها وكمّل", empty: "اكتب اسم المحفظة.",
  },
} as const;
const NO_ANSWER = "مفيش رد، والإضافة محتاجة نت. جرّب تاني.";

addErpStrings({
  [WORDS.bank.none]: "There is no bank account yet for this money.", [WORDS.bank.ask]: "Ask your manager to add a bank account.",
  [WORDS.bank.open]: "Add a bank account", [WORDS.bank.name]: "Bank account name", [WORDS.bank.example]: "For example: Banque Misr",
  [WORDS.bank.add]: "Add and continue", [WORDS.bank.empty]: "Write the account’s name.",
  [WORDS.wallet.none]: "There is no wallet yet for this money.", [WORDS.wallet.ask]: "Ask your manager to add a wallet.",
  [WORDS.wallet.open]: "Add a wallet", [WORDS.wallet.name]: "Wallet name", [WORDS.wallet.example]: "For example: Vodafone Cash",
  [WORDS.wallet.add]: "Add and continue", [WORDS.wallet.empty]: "Write the wallet’s name.",
  [NO_ANSWER]: "No answer. Adding needs a connection; try again.",
});

/** The lists every screen offers accounts from, the till's own copies too. */
const LISTS = ["safes", "wallets", "pos-banks", "pos-wallets"];

/** `folded`: beside ways that can be used, so it asks for no name until it is pressed. The form's accounts are read again once one is
 * added: being the only one, it is already chosen. */
export function AddAccount({ kind, branch, folded = false }: { kind: "bank" | "wallet"; branch?: string | null; folded?: boolean }) {
  const { t } = useErpText();
  const lists = useQueryClient();
  const may = useAuth((s) => s.can("finance"));
  const { company, mine } = useOwnBranches();
  const id = useId();
  const [open, setOpen] = useState(!folded);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState("");
  const say = WORDS[kind];

  const add = async () => {
    if (busy) return;
    if (!name.trim()) return setWrong(t(say.empty));
    setBusy(true); setWrong("");
    // Only a general manager makes one for the whole company; anybody else's is their branch's.
    const whose = { name: name.trim(), warehouse_id: company ? null : branch || mine[0]?.id || null };
    try {
      await (kind === "bank" ? api.post("/safes", { ...whose, safe_type: "bank" }) : api.post("/wallets", { ...whose, type: "mobile" }));
      await Promise.all(LISTS.map((list) => lists.invalidateQueries({ queryKey: [list] })));
    } catch (e) {
      setWrong(isUnreachable(e) ? t(NO_ANSWER) : (e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (!may) return <p className="m-0 text-sm">{t(say.none)} {t(say.ask)}</p>;
  return (
    <div className="flex flex-col gap-2 text-sm">
      <p className="m-0">{t(say.none)}{!open && <>{" "}
        <button type="button" className="inline-flex min-h-11 items-center font-semibold text-primary hover:underline" onClick={() => setOpen(true)}>{t(say.open)}</button></>}</p>
      {open && (<>
        <label htmlFor={id} className="font-semibold">{t(say.name)}</label>
        <div className="flex gap-2">
          <Input id={id} value={name} maxLength={128} autoComplete="off" placeholder={t(say.example)} className="h-12 min-w-0 flex-1 text-base"
            aria-invalid={!!wrong || undefined} aria-describedby={wrong ? `${id}-wrong` : undefined} autoFocus={folded}
            onChange={(e) => { setName(e.target.value); setWrong(""); }}
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); void add(); } }} />
          <Button type="button" className="h-12" disabled={busy} onClick={() => void add()}>{t(say.add)}</Button>
        </div>
        {wrong && <p id={`${id}-wrong`} role="alert" className="m-0 font-semibold text-destructive-ink">{wrong}</p>}
      </>)}
    </div>
  );
}
