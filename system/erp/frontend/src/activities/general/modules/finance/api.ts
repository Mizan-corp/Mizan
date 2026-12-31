// Accounting & Finance: the shapes this module's screens read. The routes keep their historical
// paths (/safes, /wallets, /expenses, /periods…), not /modules/finance.

/** GET /safes. The balance comes only with the finance or reports permission. */
export interface Safe {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  name: string;
  /** `person`: somebody who holds the shop's cash by name. Only `?people=true` lists them. */
  safe_type: "permanent" | "temporary" | "bank" | "person";
  created_at?: string;
  location?: string | null;
  /** Its branch, and that branch's name; empty: the whole company's. */
  warehouse_id?: string | null;
  branch?: string | null;
  /** They may take money out of it, open it and change it. The company's only takes money from who works in some branches. */
  theirs?: boolean;
  /** Null where it is hidden: what isn't `theirs`. */
  balance?: string | null;
  is_active: boolean;
}

/** GET /wallets. The balance comes only with the finance or reports permission. */
export interface WalletRow {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  name: string;
  type: string;
  phone?: string | null;
  warehouse_id?: string | null;
  branch?: string | null;
  theirs?: boolean;
  balance?: string | null;
  is_active: boolean;
}

/** One month of GET /periods (newest first). */
export interface PeriodMonth {
  month: string;
  status: "open" | "closed";
  current: boolean;
  can_close: boolean;
  /** The open months that closing this one closes too. */
  closes_with: string[];
  /** Deliveries by the end of it whose goods have no price yet. */
  unpriced?: number;
  can_reopen: boolean;
  closed_at: string | null;
  closed_by_name: string | null;
  reopened_at: string | null;
  reopened_by_name: string | null;
  reopen_reason: string | null;
}

export const SAFE_TYPE_LABEL: Record<Exclude<Safe["safe_type"], "person">, string> = {
  permanent: "خزينة دائمة",
  temporary: "خزينة وردية",
  bank: "حساب بنكي",
};

/** A fresh id for one attempt of a money movement: sent as client_id, a retry of the same attempt
 *  (a double click, a lost answer) returns the first result instead of moving the money twice. */
export function newClientId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) return crypto.randomUUID();
  return "10000000-1000-4000-8000-100000000000".replace(/[018]/g, (c) =>
    (Number(c) ^ (Math.random() * 16) >> (Number(c) / 4)).toString(16),
  );
}
