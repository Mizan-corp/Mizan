// Safes, bank accounts and wallets as a form offers them. The server lists the ones the user may use, in order: those of the
// form's branch, then the whole company's, then the other branches' (finance/services/accounts.py, `offered`). Here is only
// how that order is shown.
import { addErpStrings, useErpText } from "@app/lib/erpStrings";
import { called } from "./BranchNote";

/** `warehouse_id` empty is the whole company's; `branch` is its branch's name. `theirs`: the user may take money out of it, not only
 * put it in. `balance` only for who may see it. */
export interface Account { id: string; name: string; safe_type?: string; warehouse_id?: string | null; branch?: string | null; theirs?: boolean; balance?: string | null }

/** The ones to pay from: a branch's people put money into the company's and take none out. */
export const toPayFrom = <T extends Account>(rows: T[] | undefined) => rows?.filter((r) => r.theirs !== false);

const COMPANY = "كل الشركة";
const OTHERS = "فروع تانية";
addErpStrings({ [COMPANY]: "The whole company", [OTHERS]: "Other branches" });

/** The branch's own, then the company's, and no other branch's: what a till or a drawer takes money into. */
export function ofBranch<T extends Account>(rows: T[] | undefined, branch: string | null | undefined): T[] {
  return [...(rows ?? []).filter((r) => r.warehouse_id && r.warehouse_id === branch), ...(rows ?? []).filter((r) => !r.warehouse_id)];
}

/** The branch's cash safe when it has one, "" when it has none or several. */
export function cashSafeOf(rows: Account[] | undefined, branch: string | null | undefined): string {
  const own = (rows ?? []).filter((r) => branch && r.warehouse_id === branch && r.safe_type !== "bank" && r.safe_type !== "person");
  return own.length === 1 ? own[0].id : "";
}

export function useAccountPlaces() {
  const { t, en } = useErpText();
  const nameOf = (branch: string) => (en ? branch : called(branch));
  return {
    /** Whose it is, for its card: «فرع مدينة نصر» or «كل الشركة». */
    whose: (r: Account) => (r.branch ? nameOf(r.branch) : t(COMPANY)),
    /** Safes and wallets together, whose they are: «فرع مدينة نصر», «كل الشركة», «فروع تانية». Where the form has no branch of its
     * own the company's come first, then each branch by its name. Null while every one is the company's: nothing to tell apart. */
    byPlace<T extends Account>(rows: T[], branch?: string | null): { label: string; rows: T[] }[] | null {
      if (!rows.some((r) => r.warehouse_id)) return null;
      const groups = new Map<string, T[]>();
      const rank = (r: T) => (!r.warehouse_id ? 1 : r.warehouse_id === branch ? 0 : 2);
      for (const r of [...rows].sort((a, b) => rank(a) - rank(b))) {
        const label = !r.warehouse_id ? t(COMPANY) : !branch || r.warehouse_id === branch ? nameOf(r.branch ?? "") : t(OTHERS);
        groups.set(label, [...(groups.get(label) ?? []), r]);
      }
      return [...groups].map(([label, of]) => ({ label, rows: of }));
    },
    /** Its name, and its branch's when it is another one's and the name doesn't say it. */
    named: (r: Account, branch?: string | null) =>
      (branch && r.branch && r.warehouse_id !== branch && !r.name.includes(r.branch) ? `\u2068${r.name}\u2069 · \u2068${r.branch}\u2069` : r.name),
  };
}
