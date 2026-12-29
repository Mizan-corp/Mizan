// Client for the Website tab's orders API (/site/orders, app/platform/site/orders.py).
// siteJsonRequest is the module's shared fetch helper: siteCustomers.ts uses it too.
// Site-origin orders are managed here while the records stay in the storefront
// module's tables; the suspended public commerce routes are untouched.
import type { OpenedMessage, ReadyMessages } from "@app/components/CustomerMessages";
import type { Consent } from "@app/components/MessageConsent";
import type { Stage, StageEvent, StageHistory, StageMove } from "@app/framework/stages";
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
  /** What the shop can tell them now, and what they answered to being messaged. */
  messages?: ReadyMessages;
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

/** A stage of the workspace's website orders, and where an order may move from it. */
export type OrderStage = Stage;
export type OrderMove = StageMove;
export type { StageEvent, StageHistory };

export type SiteOrdersList = {
  items: SiteOrder[];
  page: number;
  page_size: number;
  statuses: string[];
  stages?: OrderStage[];
};

export type StatusResult = { ok: boolean; status: string; payment_status: string; moves?: OrderMove[]; messages?: ReadyMessages };

export async function siteJsonRequest<T>(baseUrl: string, method: string, path: string, body?: unknown): Promise<T> {
  const headers = siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === "undefined" ? "" : document.cookie);
  const response = await fetch(`${baseUrl}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = "", detailEn: string | undefined;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && typeof (data as { detail?: unknown }).detail === "string") {
        ({ detail, detail_en: detailEn } = data as { detail: string; detail_en?: string });
      }
    } catch { /* non-JSON error body: keep the generic message */ }
    throw new SiteApiError(response.status, detail, detailEn);
  }
  return (await response.json()) as T;
}

export function createSiteOrdersClient({ baseUrl }: { baseUrl: string }) {
  return {
    listOrders: () => siteJsonRequest<SiteOrdersList>(baseUrl, "GET", "/site/orders"),
    updateStatus: (orderId: string, status: string, notes?: { note?: string; internal_note?: string }) =>
      siteJsonRequest<StatusResult>(baseUrl, "POST", `/site/orders/${orderId}/status`, { status, ...notes }),
    history: (orderId: string) => siteJsonRequest<StageHistory>(baseUrl, "GET", `/site/orders/${orderId}/history`),
    setConsent: (orderId: string, agreed: boolean) => siteJsonRequest<Consent>(baseUrl, "PUT", `/site/orders/${orderId}/consent`, { agreed }),
    messageOpened: (orderId: string, message: string, lang: OpenedMessage["lang"]) =>
      siteJsonRequest<{ ok: boolean }>(baseUrl, "POST", "/customer-messages/opened",
        { record: "website_order", record_id: orderId, message, lang } satisfies OpenedMessage),
    ...stockWarehouseCalls(<T>(method: string, path: string, body?: unknown) => siteJsonRequest<T>(baseUrl, method, path, body)),
  };
}
