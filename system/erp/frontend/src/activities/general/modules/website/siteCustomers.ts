// Client for the Website tab's customers API (/site/customers,
// app/platform/site/customers.py): the pending one-time codes the merchant reads
// out while the merchant-visible sender is the only one enabled, the workspace's
// customers, one customer's orders, and deleting an account.
import { siteJsonRequest, type OrderStage, type SiteOrder } from "./siteOrders";

export type PendingCode = {
  id: string;
  phone_e164: string;
  code: string;
  customer_name: string | null;
  attempts: number;
  created_at: string | null;
  expires_at: string;
  seconds_left: number;
};

export type PendingCodesList = {
  items: PendingCode[];
  interim: boolean;
  /** When the hour's ceiling on sent codes was last reached, in the past day (send_ceiling.py). */
  ceiling?: SendCeiling | null;
};

export type SendCeiling = {
  limit: number;
  reached_at: string;
  /** Codes that waited here instead of being sent, that hour. */
  kept: number;
  resumes_at: string;
  active: boolean;
};

export type SiteCustomerRow = {
  id: string;
  phone_e164: string;
  name: string | null;
  verified_at: string | null;
  last_seen_at: string | null;
  created_at: string | null;
  orders_count: number;
  last_order_at: string | null;
};

export type SiteCustomersList = {
  items: SiteCustomerRow[];
  page: number;
  page_size: number;
};

export type SiteCustomerOrders = {
  items: SiteOrder[];
  /** The workspace's website order stages, with the names it gave them (ERP-GAPS G3). */
  stages?: OrderStage[];
};

export type SenderStatus = {
  channel: "whatsapp" | "merchant_visible";
  state: string | null;
  ready: boolean;
};

export function createSiteCustomersClient({ baseUrl }: { baseUrl: string }) {
  return {
    listPendingCodes: () =>
      siteJsonRequest<PendingCodesList>(baseUrl, "GET", "/site/customers/pending-codes"),
    listCustomers: () =>
      siteJsonRequest<SiteCustomersList>(baseUrl, "GET", "/site/customers"),
    customerOrders: (customerId: string) =>
      siteJsonRequest<SiteCustomerOrders>(baseUrl, "GET", `/site/customers/${customerId}/orders`),
    senderStatus: () => siteJsonRequest<SenderStatus>(baseUrl, "GET", "/site/customers/sender"),
    /** Removes the account, its sessions, codes, addresses and wishlist; its orders and carts stay. */
    deleteCustomer: (customerId: string) =>
      siteJsonRequest<{ deleted: true }>(baseUrl, "DELETE", `/site/customers/${customerId}`),
  };
}
