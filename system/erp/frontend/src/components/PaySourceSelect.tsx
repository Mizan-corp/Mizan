import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { moneyEGP } from "@/lib/format";
import { Select } from "@/components/ui";
import { addErpStrings, useErpText } from "@app/lib/erpStrings";

addErpStrings({
  "— اختار الخزنة أو البنك أو المحفظة —": "— Choose the safe, bank or wallet —",
  "الخزائن": "Safes",
  "الحسابات البنكية": "Bank accounts",
  "المحافظ": "Wallets",
  "فلوس مع أشخاص": "Cash with people",
});

/** Where a payment's money comes from or goes to (ADR-014 D4): a safe — a bank account is a safe of
 * type bank — or a payment wallet. The value is "safe:<id>", "wallet:<id>" or "" (none chosen). */
interface SafeRow { id: string; name: string; safe_type: string; balance?: string }
interface WalletRow { id: string; name: string; balance?: string }

/** The balance is sent only to holders of finance or reports. The name is isolated: an Arabic one would pull the
 * balance away from its currency on an English page. */
const withBalance = (name: string, balance?: string) => (balance != null ? `\u2068${name}\u2069 — ${moneyEGP(balance)}` : name);

export function sourceFields(value: string): { safe_id: string | null; wallet_id: string | null } {
  const [kind, id] = value.split(":");
  return { safe_id: kind === "safe" ? id : null, wallet_id: kind === "wallet" ? id : null };
}

const useSafes = (people = false) =>
  useQuery({ queryKey: people ? ["safes", { people }] : ["safes"], queryFn: () => api.get<SafeRow[]>("/safes", people ? { people: "true" } : undefined) });
const useWallets = () => useQuery({ queryKey: ["wallets"], queryFn: () => api.get<WalletRow[]>("/wallets") });

/** The one place the shop keeps money in, so that nobody is asked to choose from a single choice; "" when there are more or none. */
export function useOnlySource(): string {
  const safes = useSafes().data, wallets = useWallets().data;
  if (!safes || !wallets || safes.length + wallets.length !== 1) return "";
  return safes[0] ? `safe:${safes[0].id}` : `wallet:${wallets[0].id}`;
}

/** What the chosen safe or wallet holds; undefined when none is chosen or the user may not see it. */
export function useSourceBalance(value: string): string | undefined {
  const safes = useSafes().data, wallets = useWallets().data;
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
  "aria-describedby": describedBy,
}: {
  id?: string;
  value: string;
  onChange: (value: string) => void;
  emptyLabel?: string;
  className?: string;
  /** Also whoever holds the shop's cash by name, for what they can spend from it. */
  people?: boolean;
  "aria-describedby"?: string;
}) {
  const { t, lang } = useErpText();
  const safes = useSafes(people);
  const wallets = useWallets();
  const cash = (safes.data ?? []).filter((s) => s.safe_type !== "bank" && s.safe_type !== "person");
  const held = (safes.data ?? []).filter((s) => s.safe_type === "person" && (Number(s.balance) > 0 || value === `safe:${s.id}`));
  const banks = (safes.data ?? []).filter((s) => s.safe_type === "bank");

  return (
    <Select id={id} aria-describedby={describedBy} className={className} value={value} onChange={(e) => onChange(e.target.value)} disabled={safes.isLoading || wallets.isLoading}>
      <option value="">{emptyLabel ?? t("— اختار الخزنة أو البنك أو المحفظة —")}</option>
      {!!cash.length && (
        <optgroup label={t("الخزائن")}>
          {cash.map((s) => (
            <option key={s.id} value={`safe:${s.id}`} lang={lang(s.name)}>{withBalance(s.name, s.balance)}</option>
          ))}
        </optgroup>
      )}
      {!!banks.length && (
        <optgroup label={t("الحسابات البنكية")}>
          {banks.map((s) => (
            <option key={s.id} value={`safe:${s.id}`} lang={lang(s.name)}>{withBalance(s.name, s.balance)}</option>
          ))}
        </optgroup>
      )}
      {!!held.length && (
        <optgroup label={t("فلوس مع أشخاص")}>
          {held.map((s) => (
            <option key={s.id} value={`safe:${s.id}`} lang={lang(s.name)}>{withBalance(s.name, s.balance)}</option>
          ))}
        </optgroup>
      )}
      {!!wallets.data?.length && (
        <optgroup label={t("المحافظ")}>
          {wallets.data.map((w) => (
            <option key={w.id} value={`wallet:${w.id}`} lang={lang(w.name)}>{withBalance(w.name, w.balance)}</option>
          ))}
        </optgroup>
      )}
    </Select>
  );
}
