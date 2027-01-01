// The bank accounts a till's transfers and cheques go into, kept on the device for when there is no connection.
import { useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import { type Account, ofBranch } from "@app/components/accounts";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { addErpStrings } from "@app/lib/erpStrings";

/** A cheque isn't money yet, and its account counts it all the same. */
export const CHEQUE_IN = "الشيك محسوب في «{name}» من النهارده، ومحدش صرفه لسه.";

addErpStrings({
  [CHEQUE_IN]: "The cheque counts in “{name}” from today, though nobody has cashed it yet.",
  "اختار الحساب البنكي": "Choose the bank account", "الحساب البنكي": "Bank account",
});

/** Its branch's, then the company's. Undefined until they are known on this device: a transfer then names none, and the server puts it
 * in the only one there is, or says which are asked about (finance/services/accounts.py, `into`). */
export function useBanks(branch: string | null | undefined, enabled = true): Account[] | undefined {
  const safes = useQuery({ queryKey: ["pos-banks"], queryFn: () => remembered<Account[]>("/safes"), enabled, ...REMEMBERED }).data;
  return useMemo(() => safes && ofBranch(safes.filter((s) => s.safe_type === "bank"), branch), [safes, branch]);
}

/** The account a transfer or a cheque goes into: the one chosen, while it is offered, or the only one. "" is nobody has said yet. */
export const bankOf = (banks: Account[] | undefined, chosen: string | undefined): string =>
  !banks ? "" : banks.some((b) => b.id === chosen) ? chosen! : banks.length === 1 ? banks[0].id : "";

export const goesToBank = (method: string) => method === "bank" || method === "cheque";
