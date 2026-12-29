// Repair tickets (the repairs module): the calls to /repairs/tickets, which books a device with the
// fields the activity adds, moves it through the workspace's stages and cancels it without deleting.
import type { PhoneRule } from "@app/lib/phone";
import { SiteApiError, siteRequestHeaders } from "@app/platform/site/studio/sitePages";
import type { OpenedMessage, ReadyMessages } from "@app/components/CustomerMessages";
import type { Consent } from "@app/components/MessageConsent";
import type { FieldDef } from "@app/lib/workspace";
import type { Stage, StageHistory, StageMove } from "@app/framework/stages";

export type Ticket = {
  id: string;
  tracking_code: string;
  customer_name: string;
  customer_phone: string;
  device_label: string;
  fault: string;
  /** The request's stage: one of the list's `stages`. */
  stage: string;
  step: number;
  step_key: string;
  /** The values of the repair ticket's fields; a sensitive one is masked for a role without privacy. */
  extra?: Record<string, unknown>;
  /** The price that counts: the last given. */
  price?: TicketPrice | null;
  /** Where it may move from here, and how (forward, back with a note, cancel). */
  moves?: StageMove[];
  public_note: string | null;
  internal_note: string | null;
  cancelled: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type TicketList = {
  items: Ticket[];
  /** The workspace's repair ticket stages, renamed and hidden ones included. */
  stages: Stage[];
  /** The repair ticket's fields (the activity's and the workspace's own). */
  fields?: FieldDef[];
  /** The country's phone rule. */
  phone?: PhoneRule;
  /** The fields the device line is built from when it is left as it is (electronics: brand, model). */
  label_from?: string[];
};

/** One ticket, with what its page needs to show it. */
export type TicketDetail = Omit<TicketList, "items"> & {
  item: Ticket;
  /** Every price given, the last first. */
  prices?: TicketPrice[];
  /** The message that fits it waits for someone to open WhatsApp. */
  message_waiting?: boolean;
};

/** Where an open ticket is: each is in one of them (GET /repairs/tickets/open counts them). */
export type OpenIn = "ready" | "answer" | "workshop";

export type TicketFilter = {
  /** "all" or a stage id. */
  stage?: string;
  now?: OpenIn;
  search?: string;
};

export type TicketDraft = {
  customer_name: string;
  customer_phone: string;
  device_label: string;
  fault: string;
  extra?: Record<string, unknown>;
  /** May the shop message them about it? Left out: they weren't asked. */
  messages_ok?: boolean;
};

export type PriceAnswer = "approved" | "declined";

/** A price given for the repair, and the customer's answer to that exact amount. */
export type TicketPrice = {
  id: string;
  /** Decimal text: "1850.00". */
  amount: string;
  currency: string;
  /** What it covers; the customer reads it. */
  note: string | null;
  state: "asked" | PriceAnswer;
  set_by: string | null;
  set_at: string;
  answered_via: "counter" | "phone" | "site" | null;
  /** Who of the team wrote the answer down; null when the customer answered on the site. */
  answered_by: string | null;
  answered_at: string | null;
};

export type StageChange = {
  stage: string;
  /** Omitted stays as it is; null or blank clears the note (backend rule). */
  public_note: string | null;
  internal_note: string | null;
};

export const PAPERS = ["80mm", "58mm", "A5", "A4"] as const;
export type ReceiptSettings = { terms: string; terms_en: string; paper: (typeof PAPERS)[number] };

export type WriteResult = {
  ok: boolean;
  item: Ticket;
};

async function request<T>(baseUrl: string, method: string, path: string, body?: unknown): Promise<T> {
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

function listPath({ stage, now, search }: TicketFilter): string {
  const params = new URLSearchParams();
  if (stage && stage !== "all") params.set("stage", stage);
  if (now) params.set("now", now);
  const trimmed = search?.trim();
  if (trimmed) params.set("search", trimmed);
  const query = params.toString();
  return query ? `/repairs/tickets?${query}` : "/repairs/tickets";
}

export type RepairsClient = ReturnType<typeof createRepairsClient>;

export function createRepairsClient({ baseUrl }: { baseUrl: string }) {
  return {
    list: (filter: TicketFilter = {}) => request<TicketList>(baseUrl, "GET", listPath(filter)),
    get: (ticketId: string) => request<TicketDetail>(baseUrl, "GET", `/repairs/tickets/${ticketId}`),
    create: (draft: TicketDraft) =>
      request<WriteResult>(baseUrl, "POST", "/repairs/tickets", draft),
    setStage: (ticketId: string, change: StageChange) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/stage`, change),
    cancel: (ticketId: string, internalNote?: string | null) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/cancel`,
        internalNote ? { internal_note: internalNote } : {}),
    history: (ticketId: string) =>
      request<StageHistory>(baseUrl, "GET", `/repairs/tickets/${ticketId}/history`),
    setPrice: (ticketId: string, price: { amount: string; note: string | null; clear_public_note: boolean }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/price`, price),
    answerPrice: (ticketId: string, answer: { price_id: string; answer: PriceAnswer; via: "counter" | "phone" }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/price-answer`, answer),
    messages: (ticketId: string) =>
      request<ReadyMessages>(baseUrl, "GET", `/repairs/tickets/${ticketId}/messages`),
    messageOpened: (ticketId: string, message: string, lang: OpenedMessage["lang"]) =>
      request<{ ok: boolean }>(baseUrl, "POST", "/customer-messages/opened",
        { record: "repair_ticket", record_id: ticketId, message, lang } satisfies OpenedMessage),
    correctCustomer: (ticketId: string, customer: { customer_name: string; customer_phone: string }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/customer`, customer),
    setConsent: (ticketId: string, agreed: boolean) =>
      request<Consent>(baseUrl, "PUT", `/repairs/tickets/${ticketId}/consent`, { agreed }),
    receiptSettings: () => request<ReceiptSettings>(baseUrl, "GET", "/repairs/settings/receipt"),
    saveReceiptSettings: (settings: ReceiptSettings) =>
      request<ReceiptSettings>(baseUrl, "PUT", "/repairs/settings/receipt", settings),
  };
}
