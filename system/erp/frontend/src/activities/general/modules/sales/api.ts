// Sales & Invoicing: the types of the sales API (historical URLs under /sales), used by its screens.

export interface SaleItemRow {
  id: string;
  product_id: string;
  product_name: string;
  qty: number | string;
  unit_price: string | number;
  discount: string | number;
  returned_qty?: number;
  /** Its own price when that isn't what was charged; `price_from`: a service that starts from it. */
  list_price?: string | number | null;
  price_from?: boolean;
}

export interface SaleRow {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  invoice_number: string;
  total: string;
  net_total: string;
  paid_amount: string | null;
  status: string;
  is_credit: boolean;
  created_at: string;
  /** When it reached the server: later than created_at for a sale made without a connection. */
  received_at?: string | null;
  /** When it was written, if it was a quotation or a draft first: created_at is when it was confirmed. */
  drafted_at?: string | null;
  /** The id its till gave it; its temporary number comes from it. */
  local_id?: string | null;
  customer_id: string | null;
  customer_name: string | null;
  created_by_name?: string | null;
  warehouse_id: string;
  payment_method: string | null;
  wallet_id?: string | null;
  sale_mode: string;
  notes?: string | null;
  discount_amount?: string | number;
  /** The part of discount_amount that is piastres let go. */
  rounding_amount?: string | number;
  return_of?: string | null;
  returns_total?: string | number | null;
  /** VAT stored on the document (ADR-014 D6). */
  tax_amount?: string | number | null;
  /** Where it was sold; a website order's invoice names the order and has its delivery fee, part of net_total. */
  source?: SaleSource;
  order_id?: string | null;
  order_number?: string | null;
  delivery_fee?: string | number | null;
  /** The part of paid_amount that was held for the customer before this bill; on a return, what is held for him again. */
  paid_before?: string | number;
  /** That money, of a table that is over: a return pays it out, from a place that is asked for. */
  paid_in_shares?: boolean;
  items?: SaleItemRow[];
}

export type SaleSource = "till" | "website" | "phone";

/** Why a return asks where its money comes out of, as the server's refusal says it: the safe, bank account or wallet that can't
 *  pay its share; or, with no `account`, a bill paid in shares, and what of the return comes off the customer's account. */
export interface StuckAccount { account?: string; amount: string; off_account?: string }

/** Where a return's money comes out of; cash with no safe named: the drawer of the person's own shift. */
export interface OutOf { method: "cash" | "wallet" | "bank"; safe_id?: string; wallet_id?: string }

/** What went into `account` comes out of this place instead. */
export interface PaidFrom extends OutOf { account: string }

export interface SaleReturnRef { id: string; invoice_number: string; net_total: number; created_at: string | null }

export interface SaleDetail extends SaleRow {
  items?: SaleItemRow[];
  returns?: SaleReturnRef[];
  return_of_number?: string | null;
  /** Set when a manager sent it from the till of a cashier whose access had been stopped. */
  sent_by_name?: string | null;
  sold_by_name?: string | null;
  remaining?: number;
  /** How it was paid, or given back, and the wallet, safe or bank account that has it. `of_*`: what a return was paid instead of. */
  paid_by?: { method: string; wallet_name: string | null; safe_name: string | null; of_method?: string | null; of_account?: string | null; amount: string }[];
}

/** GET /sales/page: one page of a filter, with the number of documents it matches. */
export interface SalesPage { items: SaleRow[]; total: number; page: number; page_size: number }

/** GET /sales/summary: values net of VAT, returns taken off (as the reports count them). */
export interface SalesSummary {
  net_sales: string;
  /** The delivery fees in net_sales. */
  delivery_sales: string;
  gross_sales: string;
  returns_total: string;
  tax_total: string;
  outstanding: string;
  invoice_count: number;
  returns_count: number;
  cancelled_count: number;
  quotation_count: number;
  draft_count: number;
}

/** GET /sales/orders-without-invoice: a website order that was completed and has no invoice. `by_hand_*`: who said
 * its sale is recorded already, and when. */
export interface OrderWithoutInvoice {
  id: string; order_number: string; customer_name: string; total_amount: string; completed_at: string;
  by_hand_by: string | null; by_hand_at: string | null;
}

/** GET /sales/held: what is held for a module's record that has no bill yet. */
export interface HeldRecord {
  module: string; record: string; held: string; payments: number; since: string; label: string; name: string | null; phone: string | null;
}
/** `total` is money, `count` records. */
export interface HeldPage { items: HeldRecord[]; total: string; count: number; page: number; page_size: number }

/** Where a confirmed quotation's money goes (POST /sales/{id}/confirm-quotation). */
export type Destination = "drawer" | "safe" | "wallet" | "credit";
