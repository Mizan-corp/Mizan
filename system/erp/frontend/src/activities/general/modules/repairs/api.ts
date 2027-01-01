// Repair tickets (the repairs module): the calls to /repairs/tickets, which books a device with the
// fields the activity adds, moves it through the workspace's stages and cancels it without deleting.
import type { PhoneRule } from "@app/lib/phone";
import { SiteApiError, siteRequestHeaders } from "@app/platform/site/studio/sitePages";
import type { OpenedMessage, ReadyMessages } from "@app/components/CustomerMessages";
import type { Consent } from "@app/components/MessageConsent";
import type { FieldDef } from "@app/lib/workspace";
import type { Stage, StageHistory, StageMove } from "@app/framework/stages";

export type Branch = { id: string; name: string };

/** The device sent to another branch, or its missing branch set (`was`: null). */
export type BranchMoved = { was: string | null; now: string; user_name: string | null; at: string };
export type TicketHistory = StageHistory & { branches?: BranchMoved[] };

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
  /** The values of the repair ticket's fields; a sensitive one is masked whoever asks (`openPrivate`). */
  extra?: Record<string, unknown>;
  /** The price that counts: the last given. */
  price?: TicketPrice | null;
  /** Where the device is; none in a shop of one branch, or when nobody was sure of an old ticket's. */
  branch?: Branch | null;
  /** Handed over without the invoice of its agreed price, and why. */
  unbilled?: { reason: string; by: string | null; at: string } | null;
  /** Its warranty, once it is handed over repaired; `until`, the last day it covers, is null when none was given. */
  warranty?: { days: number | null; until: string | null; over: boolean } | null;
  /** The ticket it was handed over on before it came back; `covered` by its warranty on that day. */
  returned?: { id: string; tracking_code: string; covered: boolean } | null;
  /** What a handover starts from; null: the shop has no usual length, and nobody is asked. */
  warranty_days?: number | null;
  /** Where it may move from here, and how (forward, back with a note, cancel). */
  moves?: StageMove[];
  public_note: string | null;
  internal_note: string | null;
  cancelled: boolean;
  created_at: string | null;
  updated_at: string | null;
};

/** A device another branch has, in a shop that keeps each branch to its own tickets. */
export type Elsewhere = { tracking_code: string; device_label: string; stage: string; branch: string };

export type TicketList = {
  items: Ticket[];
  /** The ticket whose whole number was searched for, when it isn't theirs to open. */
  elsewhere?: Elsewhere | null;
  /** The shop's branches, when it has more than one. */
  branches?: Branch[];
  /** The workspace's repair ticket stages, renamed and hidden ones included. */
  stages: Stage[];
  /** The repair ticket's fields (the activity's and the workspace's own). */
  fields?: FieldDef[];
  /** The country's phone rule. */
  phone?: PhoneRule;
  /** The fields the device line is built from when it is left as it is (electronics: brand, model). */
  label_from?: string[];
  /** The fields that are the device's own, the same when it comes back. */
  device_fields?: string[];
  /** One came back under its warranty, so the list may be asked for those. */
  any_returned?: boolean;
};

/** A device handed over before to the same customer, or with the same serial. */
export type EarlierRepair = Pick<Ticket, "id" | "tracking_code" | "device_label" | "warranty"> & { handed_over_on: string };

/** One ticket, with what its page needs to show it. */
export type TicketDetail = Omit<TicketList, "items" | "elsewhere"> & {
  item: Ticket;
  /** Every price given, the last first. */
  prices?: TicketPrice[];
  /** The message that fits it waits for someone to open WhatsApp. */
  message_waiting?: boolean;
  /** Its parts and invoice are there to read. */
  has_bill?: boolean;
  /** The day its warranty runs from. */
  handed_over_on?: string | null;
  /** The tickets its device came back on, the last first. */
  came_back?: { id: string; tracking_code: string; covered: boolean; on: string }[];
  /** The branches whose tickets this person sees, when the shop keeps each to its own. */
  sees?: string[] | null;
};

/** Where an open ticket is: each is in one of them (GET /repairs/tickets/open counts them). */
export type OpenIn = "ready" | "answer" | "workshop";

export type TicketFilter = {
  /** "all" or a stage id. */
  stage?: string;
  now?: OpenIn;
  /** Only those handed over without the invoice of their agreed price. */
  unbilled?: true;
  /** Only those that came back under their warranty. */
  returned?: true;
  branch?: string;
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
  /** The branch taking the device in, in a shop of several. */
  warehouse_id?: string;
  /** The ticket it was handed over on before, when it came back. */
  returned_from?: string;
};

export type PriceAnswer = "approved" | "declined";

/** A price given for the repair, and the customer's answer to that exact amount. */
export type PricePurpose = "repair" | "inspection";
export type TicketPrice = {
  id: string;
  /** Decimal text: "1850.00". */
  amount: string;
  currency: string;
  /** `inspection`: charged though nothing is repaired. */
  purpose: PricePurpose;
  /** How much of a repair's `amount` is the inspection agreed to before it: "0.00" when it was taken off, null without one. */
  inspection: string | null;
  /** What it covers; the customer reads it. */
  note: string | null;
  /** The shop's service it was given for; its invoice names it. */
  offering_id?: string | null;
  state: "asked" | PriceAnswer;
  set_by: string | null;
  set_at: string;
  answered_via: "counter" | "phone" | "site" | null;
  /** Who of the team wrote the answer down; null when the customer answered on the site. */
  answered_by: string | null;
  answered_at: string | null;
};

/** One of the shop's services with a price, as «الخدمات» has it. `price_from`: the price is where it starts. */
export type PricedService = { id: string; name: string; name_en: string | null; price: string; price_from: boolean };

/** A part on the ticket: it left the shelf when it was put on. Amounts are decimal text. */
export type TicketPart = {
  id: string;
  product_id: string;
  name: string;
  name_en: string | null;
  unit: string | null;
  qty: string;
  /** The product's own price; `price` is what the customer pays, never above it. */
  list_price: string;
  price: string;
  total: string;
  added_by: string | null;
  added_at: string;
};

/** What a search for a part finds: its price and what the branch has left, never its cost. */
export type FoundPart = {
  id: string;
  name: string;
  name_en: string | null;
  code: string | null;
  unit: string | null;
  price: string;
  /** null: a service, or not counted in this branch yet. */
  left: string | null;
  service: boolean;
};

export type TicketInvoice = {
  id: string;
  number: string;
  total: string;
  paid: string;
  /** How much of it was held for the ticket before the invoice. */
  paid_before?: string;
  returned: string;
  /** How far it took the customer past his credit limit. */
  over_credit_limit: string | null;
  at: string;
};

/** One payment taken before the invoice; `left`: what no invoice used and nobody gave back. */
export type HeldPayment = {
  id: string;
  amount: string;
  left: string;
  /** `before`: paid before the shop had Mizan, on `paid_on`, into nothing here. */
  method: "cash" | "wallet" | "bank" | "card" | "before";
  paid_on: string | null;
  /** The wallet or bank account it went into, when one was named; `safe_id`: the bank account's. */
  place: string | null;
  safe_id: string | null;
  at: string;
  by: string | null;
  by_id: string | null;
};
/** Where what was paid before Mizan is given back from: no drawer or account here has it. */
export type OutOf = { method: "cash" | "wallet" | "bank" } & PaidInto;
export type HeldMoney = {
  total: string;
  /** Of the price, still to be paid; null with no price to count from, or once it is billed. */
  left: string | null;
  /** How far `total` goes past the price. */
  over: string | null;
  payments: HeldPayment[];
};

/** The ticket's parts and invoice, and what was paid before it. */
export type TicketBill = {
  parts: TicketPart[];
  parts_total: string;
  /** The price less the parts and the inspection in it; `over_by`: how far the parts go past it instead. */
  labour: string | null;
  /** An inspection paid on top of the repair, in the same price. */
  inspection: string | null;
  over_by: string | null;
  /** The branch its parts left from. */
  branch_id: string | null;
  /** New parts can be put on tickets. */
  adds: boolean;
  /** This ticket can have an invoice: also with `adds` off, for the parts it has. */
  bills: boolean;
  can_change: boolean;
  can_bill: boolean;
  invoice: TicketInvoice | null;
  /** These three aren't there from a server before money could be taken first. */
  held?: HeldMoney;
  takes_deposit?: boolean;
  /** Can be billed alone when the repair isn't done. */
  agreed_inspection?: { id: string; amount: string } | null;
};

export type PayMethod = "cash" | "wallet" | "bank" | "card" | "credit";
/** The account the money goes into: a wallet, or the bank account of a transfer or a card. Cash is in the drawer. */
export type PaidInto = { wallet_id: string | null; safe_id: string | null };
export type InvoiceDraft = {
  /** Made for one press of the button: the same request again answers with what the first one recorded. */
  request_id: string;
  price_id: string | null;
  /** `price_id` is the inspection they agreed to: the repair isn't done. */
  inspection_only?: true;
  free_reason: string | null;
  warehouse_id: string | null;
  customer_id: string | null;
  payments: ({ method: PayMethod } & PaidInto)[];
  /** Hand the device over too: the stage it moves to. */
  stage: string | null;
  /** With `stage`, as in StageChange. */
  warranty_days?: number | null;
  /** What it leaves of the money held: given back, or on `customer_id`'s account. Left out, it stays held. */
  rest?: "back" | "account";
  before_from?: OutOf;
};

/** Money taken before the invoice: made for one press of the button, as an invoice's request is. */
export type DepositDraft = { request_id: string; amount: string; method: Exclude<HeldPayment["method"], "before"> } & PaidInto;
export type DepositResult = { payment_id: string; bill: TicketBill };

export type StageChange = {
  stage: string;
  /** Omitted stays as it is; null or blank clears the note (backend rule). */
  public_note: string | null;
  internal_note: string | null;
  /** They were asked (`not_billed`), and this is why it goes with no invoice. */
  unbilled_reason?: string;
  /** The warranty on the repair this hands over; null gives none. Left out: they weren't asked. */
  warranty_days?: number | null;
};

export const PAPERS = ["80mm", "58mm", "A5", "A4"] as const;
export type ReceiptSettings = { terms: string; terms_en: string; paper: (typeof PAPERS)[number] };

export type WriteResult = {
  ok: boolean;
  item: Ticket;
};

export type BilledResult = WriteResult & {
  bill: TicketBill;
  /** This same request was answered before: `payments` are what it recorded then. */
  already_recorded: boolean;
  payments: { method: PayMethod | "held"; amount: string; wallet_id: string | null }[];
};

/** `code`: which refusal it is, when the screen does something about it. */
export class RepairsError extends SiteApiError {
  constructor(status: number, detail: string, readonly code?: string, detailEn = "") {
    super(status, detail, detailEn);
  }
}

async function request<T>(baseUrl: string, method: string, path: string, body?: unknown): Promise<T> {
  const headers = siteRequestHeaders(baseUrl, method, body !== undefined, typeof document === "undefined" ? "" : document.cookie);
  const response = await fetch(`${baseUrl}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = "", detailEn = "", code: string | undefined;
    try {
      const data: unknown = await response.json();
      const { detail: ar, detail_en: en, code: which } = (data ?? {}) as { detail?: unknown; detail_en?: unknown; code?: string };
      code = which;
      if (typeof ar === "string") detail = ar;
      if (typeof en === "string") detailEn = en;
    } catch { /* non-JSON error body: keep the generic message */ }
    throw new RepairsError(response.status, detail, code, detailEn);
  }
  return (await response.json()) as T;
}

function listPath({ stage, now, unbilled, returned, branch, search }: TicketFilter): string {
  const params = new URLSearchParams();
  if (stage && stage !== "all") params.set("stage", stage);
  if (now) params.set("now", now);
  if (unbilled) params.set("unbilled", "true");
  if (returned) params.set("returned", "true");
  if (branch) params.set("branch", branch);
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
    /** One sensitive value, such as the device's password. The activity log keeps who opened it. */
    openPrivate: (ticketId: string, key: string) =>
      request<{ value: string | boolean | string[] }>(baseUrl, "POST", `/repairs/tickets/${ticketId}/private/${encodeURIComponent(key)}`),
    writePrivate: (ticketId: string, key: string, value: unknown) =>
      request<WriteResult>(baseUrl, "PUT", `/repairs/tickets/${ticketId}/private/${encodeURIComponent(key)}`, { value }),
    /** What was repaired before for this phone, or with this serial. */
    earlier: (of: { phone?: string; serial?: string }) => request<EarlierRepair[]>(baseUrl, "GET", `/repairs/tickets/earlier?${new URLSearchParams(of)}`),
    create: (draft: TicketDraft) =>
      request<WriteResult>(baseUrl, "POST", "/repairs/tickets", draft),
    setStage: (ticketId: string, change: StageChange) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/stage`, change),
    /** `held`: what becomes of money held for it, `back` from the shift open in `warehouse_id` now. */
    cancel: (ticketId: string, cancel: { internal_note?: string; held?: "back" | "later"; request_id?: string; warehouse_id?: string | null; before_from?: OutOf } = {}) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/cancel`, cancel),
    history: (ticketId: string) =>
      request<TicketHistory>(baseUrl, "GET", `/repairs/tickets/${ticketId}/history`),
    setWarranty: (ticketId: string, days: number | null) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/warranty`, { days }),
    setPrice: (ticketId: string, price: { amount: string; purpose: PricePurpose; inspection: { price_id: string; off: boolean } | null; note: string | null; offering_id?: string; clear_public_note: boolean }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/price`, price),
    services: () => request<{ items: PricedService[] }>(baseUrl, "GET", "/repairs/tickets/services"),
    answerPrice: (ticketId: string, answer: { price_id: string; answer: PriceAnswer; via: "counter" | "phone" }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/price-answer`, answer),
    messages: (ticketId: string) =>
      request<ReadyMessages>(baseUrl, "GET", `/repairs/tickets/${ticketId}/messages`),
    messageOpened: (ticketId: string, message: string, lang: OpenedMessage["lang"]) =>
      request<{ ok: boolean }>(baseUrl, "POST", "/customer-messages/opened",
        { record: "repair_ticket", record_id: ticketId, message, lang } satisfies OpenedMessage),
    correctCustomer: (ticketId: string, customer: { customer_name: string; customer_phone: string }) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/customer`, customer),
    moveBranch: (ticketId: string, warehouseId: string) =>
      request<WriteResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/branch`, { warehouse_id: warehouseId }),
    setConsent: (ticketId: string, agreed: boolean) =>
      request<Consent>(baseUrl, "PUT", `/repairs/tickets/${ticketId}/consent`, { agreed }),
    bill: (ticketId: string) => request<TicketBill>(baseUrl, "GET", `/repairs/tickets/${ticketId}/bill`),
    findParts: (ticketId: string, warehouseId: string, search: string) =>
      request<FoundPart[]>(baseUrl, "GET", `/repairs/tickets/${ticketId}/parts/search?${new URLSearchParams({ search, warehouse_id: warehouseId })}`),
    addPart: (ticketId: string, part: { id: string; product_id: string; warehouse_id: string; qty: string }) =>
      request<TicketBill>(baseUrl, "POST", `/repairs/tickets/${ticketId}/parts`, part),
    lowerPart: (ticketId: string, partId: string, price: string) =>
      request<TicketBill>(baseUrl, "POST", `/repairs/tickets/${ticketId}/parts/${partId}/price`, { price }),
    removePart: (ticketId: string, partId: string) =>
      request<TicketBill>(baseUrl, "POST", `/repairs/tickets/${ticketId}/parts/${partId}/remove`),
    invoice: (ticketId: string, draft: InvoiceDraft) =>
      request<BilledResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/invoice`, draft),
    takeDeposit: (ticketId: string, draft: DepositDraft & { warehouse_id: string | null }) =>
      request<DepositResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/deposits`, draft),
    correctDeposit: (ticketId: string, paymentId: string, draft: DepositDraft & { reason: string }) =>
      request<DepositResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/deposits/${paymentId}/correct`, draft),
    /** Paid before the shop had Mizan, on `paid_on`. */
    writeBefore: (ticketId: string, draft: { request_id: string; amount: string; paid_on: string; warehouse_id: string | null }) =>
      request<DepositResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/deposits/before`, draft),
    /** With no `amount`, it is taken off: he never paid it. */
    correctBefore: (ticketId: string, paymentId: string, draft: { request_id: string; reason: string; amount?: string; paid_on?: string }) =>
      request<DepositResult>(baseUrl, "POST", `/repairs/tickets/${ticketId}/deposits/before/${paymentId}/correct`, draft),
    giveBack: (ticketId: string, back: { request_id: string; amount: string; before_from?: OutOf; warehouse_id: string | null; reason: string }) =>
      request<TicketBill>(baseUrl, "POST", `/repairs/tickets/${ticketId}/deposits/give-back`, back),
    receiptSettings: () => request<ReceiptSettings>(baseUrl, "GET", "/repairs/settings/receipt"),
    saveReceiptSettings: (settings: ReceiptSettings) =>
      request<ReceiptSettings>(baseUrl, "PUT", "/repairs/settings/receipt", settings),
  };
}
