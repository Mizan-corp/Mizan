import { useEffect, useRef } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { moneyEGP } from "@/lib/format";
import { Select } from "@/components/ui";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { type Account, cashSafeOf, toPayFrom, useAccountPlaces } from "./accounts";

addErpStrings({
  "— اختار الخزنة أو البنك أو المحفظة —": "— Choose the safe, bank or wallet —",
  "الخزائن": "Safes",
  "الحسابات البنكية": "Bank accounts",
  "المحافظ": "Wallets",
  "فلوس مع أشخاص": "Cash with people",
  "مفيش خزنة تبع فرعك تصرف منها. اللي ماسك فلوس الفرع يضيفها من «الإدارة المالية».": "Your branch has no safe to pay from. Whoever runs the branch's money adds one in Finance.",
});

/** Where a payment's money comes from or goes to (ADR-014 D4): a safe — a bank account is a safe of
 * type bank — or a payment wallet. The value is "safe:<id>", "wallet:<id>" or "" (none chosen). */
interface SafeRow extends Account { safe_type: string }

/** What a way of paying goes into: cash into a safe, a card into a bank account. The server refuses the rest (finance/services/accounts.py). */
export type SourceKind = "cash" | "bank" | "wallet";
const isOf = (kinds: readonly SourceKind[] | undefined, kind: SourceKind) => !kinds || kinds.includes(kind);
/** The safes of these kinds, and the people's, which a form asks for by itself (`people`). */
const safesOf = (rows: SafeRow[] | undefined, kinds?: readonly SourceKind[]) =>
  rows?.filter((s) => s.safe_type === "person" || isOf(kinds, s.safe_type === "bank" ? "bank" : "cash"));

/** The balance is sent only to who may see it. The name is isolated: an Arabic one would pull the
 * balance away from its currency on an English page. */
const withBalance = (name: string, balance?: string | null) => (balance != null ? `\u2068${name}\u2069 — ${moneyEGP(balance)}` : name);

export function sourceFields(value: string): { safe_id: string | null; wallet_id: string | null } {
  const [kind, id] = value.split(":");
  return { safe_id: kind === "safe" ? id : null, wallet_id: kind === "wallet" ? id : null };
}

/** What is asked for, as the query's key: the finance page's own where the form has no branch. While another branch's order loads
 * the list stays, so what was chosen doesn't look as if it weren't. */
const asked = (branch?: string | null, people?: boolean) => (branch || people ? [{ ...(people && { people }), ...(branch && { branch }) }] : []);
const sent = (branch?: string | null, people?: boolean) => (branch || people ? { ...(people && { people: "true" }), ...(branch && { branch }) } : undefined);
const useSafes = (branch?: string | null, people?: boolean) =>
  useQuery({ queryKey: ["safes", ...asked(branch, people)], queryFn: () => api.get<SafeRow[]>("/safes", sent(branch, people)), placeholderData: keepPreviousData });
const useWallets = (branch?: string | null) =>
  useQuery({ queryKey: ["wallets", ...asked(branch)], queryFn: () => api.get<Account[]>("/wallets", sent(branch)), placeholderData: keepPreviousData });

/** The accounts (of `kinds`) a form of this branch offers, as values; undefined until they are here, and `failed` when they can't be.
 * `into`: money comes into them, and isn't paid from them. */
export function useSources(branch?: string | null, kinds?: readonly SourceKind[], into?: boolean): { values?: string[]; failed: boolean } {
  const safes = useSafes(branch), wallets = useWallets(branch);
  const theirs = <T extends Account>(rows: T[] | undefined) => (into ? rows : toPayFrom(rows));
  const inSafes = !kinds || kinds.some((k) => k !== "wallet"), inWallets = isOf(kinds, "wallet"); // the other list isn't waited for
  const listed = inSafes ? theirs(safesOf(safes.data, kinds)) : [], phones = inWallets ? theirs(wallets.data) : [];
  return {
    values: listed && phones && [...listed.map((s) => `safe:${s.id}`), ...phones.map((w) => `wallet:${w.id}`)],
    failed: (inSafes && safes.isError) || (inWallets && wallets.isError),
  };
}

/** The one place the shop keeps money in (of `kinds`), so that nobody is asked to choose from a single choice; "" when there are more or none. */
export function useOnlySource(branch?: string | null, kinds?: readonly SourceKind[], into?: boolean): string {
  const { values } = useSources(branch, kinds, into);
  return values?.length === 1 ? values[0] : "";
}

/** What the chosen safe or wallet holds; undefined when none is chosen or the user may not see it. */
export function useSourceBalance(value: string, branch?: string | null): string | null | undefined {
  const safes = useSafes(branch).data, wallets = useWallets(branch).data;
  const [kind, id] = value.split(":");
  return (kind === "wallet" ? wallets : safes)?.find((s) => s.id === id)?.balance;
}

export function PaySourceSelect({
  id,
  value,
  onChange,
  emptyLabel,
  className,
  people,
  kinds,
  into,
  branch,
  "aria-describedby": describedBy,
}: {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  emptyLabel?: string;
  className?: string;
  /** Also whoever holds the shop's cash by name, for what they can spend from it. */
  people?: boolean;
  /** Only these are offered; every kind when left out. A choice of another kind is let go when they change. */
  kinds?: readonly SourceKind[];
  /** Money comes into it: the company's accounts are offered to a branch's people too. */
  into?: boolean;
  /** The branch the form is about: its accounts come first, and its one cash safe is already chosen where the form has no other
   * place to start on (`emptyLabel`). */
  branch?: string | null;
  "aria-describedby"?: string;
}) {
  const { t, lang } = useErpText();
  const { byPlace, named } = useAccountPlaces();
  const safes = useSafes(branch, people);
  const wallets = useWallets(branch);
  const listed = safesOf(safes.data, kinds) ?? [], itsWallets = isOf(kinds, "wallet") ? wallets.data ?? [] : [];
  const offered = into ? listed : toPayFrom(listed) ?? [], phones = into ? itsWallets : toPayFrom(itsWallets) ?? [];
  const cash = offered.filter((s) => s.safe_type !== "bank" && s.safe_type !== "person");
  const held = offered.filter((s) => s.safe_type === "person" && (Number(s.balance) > 0 || value === `safe:${s.id}`));
  const banks = offered.filter((s) => s.safe_type === "bank");
  const kind = (r: Account) => (phones.includes(r) ? "wallet" : "safe");
  const group = (label: string, rows: Account[]) => !!rows.length && (
    <optgroup key={label} label={label}>
      {rows.map((r) => <option key={r.id} value={`${kind(r)}:${r.id}`} lang={lang(r.name)}>{withBalance(named(r, branch), r.balance)}</option>)}
    </optgroup>
  );
  const places = byPlace([...cash, ...banks, ...phones], branch);

  const own = emptyLabel === undefined ? cashSafeOf(offered, branch) : "";
  const begun = useRef("");
  useEffect(() => {
    if (!own || value || begun.current === own) return;
    begun.current = own;
    onChange(`safe:${own}`);
  }, [own, value, onChange]);

  const [chosen, chosenId] = value.split(":");
  const other = chosen === "wallet" ? !isOf(kinds, "wallet") : !!safes.data?.some((s) => s.id === chosenId) && !listed.some((s) => s.id === chosenId);
  useEffect(() => { if (other) onChange(""); }, [other, value, onChange]);

  // The shop has some and none is of their branch: an empty list would look broken.
  const none = !offered.length && !phones.length && !!(listed.length || itsWallets.length);
  return (
    <>
    <Select id={id} aria-describedby={describedBy} className={className} value={value} onChange={(e) => onChange(e.target.value)} disabled={safes.isLoading || wallets.isLoading}>
      <option value="">{emptyLabel ?? t("— اختار الخزنة أو البنك أو المحفظة —")}</option>
      {places ? places.map((p) => group(p.label, p.rows)) : (
        <>
          {group(t("الخزائن"), cash)}
          {group(t("الحسابات البنكية"), banks)}
        </>
      )}
      {group(t("فلوس مع أشخاص"), held)}
      {!places && group(t("المحافظ"), phones)}
    </Select>
    {none && <p className="mt-1 text-xs text-muted-foreground">{t("مفيش خزنة تبع فرعك تصرف منها. اللي ماسك فلوس الفرع يضيفها من «الإدارة المالية».")}</p>}
    </>
  );
}
