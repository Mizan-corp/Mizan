// Client for the Website tab's orders API (/site/orders, app/platform/site/orders.py).
// siteJsonRequest is the module's shared fetch helper: siteCustomers.ts uses it too.
// Site-origin orders are managed here while the records stay in the storefront
// module's tables; the suspended public commerce routes are untouched.
import { SiteApiError, siteRequestHeaders } from "@app/platform/site/studio/sitePages";
import { stockWarehouseCalls } from "@app/platform/site/simple/orderWarehouse";

/** Money is the API's exact decimal text ("265.00"), never a float (sf5). */
export type SiteOrderItem = {
  product_name: string;
  /** The product's English name when the order was placed (E1-06); null when it had none. */
  product_name_en?: string | null;
  unit_price: string;
  quantity: number;
  total_price: string;
  notes: string | null;
};

export type SiteOrder = {
  id: string;
  order_number: string;
  customer_name: string;
  customer_phone: string;
  customer_email: string | null;
  delivery_type: string;
  delivery_address: string | null;
  /** The delivery zone chosen at checkout, as it was named then (ADR-020 P2-D4). */
  zone_name?: string | null;
  zone_name_en?: string | null;
  table_number: string | null;
  notes: string | null;
  subtotal: string;
  delivery_fee: string;
  discount_amount: string;
  coupon_code: string | null;
  total_amount: string;
  status: string;
  /** Where the order may move (its stages' rules, ERP-GAPS G3); a "back" move needs a note. */
  moves?: OrderMove[];
  payment_method: string;
  payment_status: string;
  created_at: string | null;
  items: SiteOrderItem[];
};

export type OrderMove = { id: string; how: "forward" | "back" | "cancel" };

/** A stage of the workspace's website orders, named as the workspace names it. */
export type OrderStage = {
  id: string;
  name: string;
  name_en: string | null;
  kind: "open" | "active" | "waiting" | "done" | "cancelled";
  hidden: boolean;
};

export type SiteOrdersList = {
  items: SiteOrder[];
  page: number;
  page_size: number;
  statuses: string[];
  stages?: OrderStage[];
};

export type StatusResult = { ok: boolean; status: string; payment_status: string; moves?: OrderMove[] };

/** One move in an order's stage history (GET /site/orders/{id}/history), newest first. */
export type StageEvent = {
  to: string;
  from: string | null;
  name: string;
  name_en: string | null;
  public_note: string | null;
  internal_note?: string | null;
  user_name?: string | null;
  at: string | null;
};

/** An order's stage history: its moves, when this database began recording moves (`since`) and
 * whether the order is older than that (`older`), so its moves before it aren't listed. */
/** `time_zone`: the workspace's, which `since` is read in. */
export type StageHistory = { items: StageEvent[]; since?: string | null; older?: boolean; time_zone?: string | null };

export async function siteJsonRequest<T>(baseUrl: string, method: string, path: string, body?: unknown): Promise<T> {
  const headers = siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === "undefined" ? "" : document.cookie);
  const response = await fetch(`${baseUrl}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = "";
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && typeof (data as { detail?: unknown }).detail === "string") {
        detail = (data as { detail: string }).detail;
      }
    } catch { /* non-JSON error body: keep the generic message */ }
    throw new SiteApiError(response.status, detail);
  }
  return (await response.json()) as T;
}

export function createSiteOrdersClient({ baseUrl }: { baseUrl: string }) {
  return {
    listOrders: () => siteJsonRequest<SiteOrdersList>(baseUrl, "GET", "/site/orders"),
    updateStatus: (orderId: string, status: string, notes?: { note?: string; internal_note?: string }) =>
      siteJsonRequest<StatusResult>(baseUrl, "POST", `/site/orders/${orderId}/status`, { status, ...notes }),
    history: (orderId: string) => siteJsonRequest<StageHistory>(baseUrl, "GET", `/site/orders/${orderId}/history`),
    ...stockWarehouseCalls(<T>(method: string, path: string, body?: unknown) => siteJsonRequest<T>(baseUrl, method, path, body)),
  };
}
