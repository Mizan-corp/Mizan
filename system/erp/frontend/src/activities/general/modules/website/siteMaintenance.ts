// Client for the Website tab's maintenance API (/site/maintenance,
// app/platform/site/maintenance.py). Repair tracking is website-side (G11): the merchant
// books a device that arrived by phone or in person, with the fields the activity adds to a
// repair ticket, moves it through the workspace's repair ticket stages (ERP-GAPS G3) and
// cancels wrong records. Editing the booking and deleting stay out of v1
// (docs/studio-maintenance-tracking-design.md, D3).
import { SiteApiError, siteRequestHeaders } from "@app/platform/site/studio/sitePages";
import type { FieldDef } from "@app/lib/workspace";
import type { OrderMove, OrderStage, StageHistory } from "./siteOrders";

export type MaintenanceRequest = {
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
  /** Where it may move from here, and how (forward, back with a note, cancel). */
  moves?: OrderMove[];
  public_note: string | null;
  internal_note: string | null;
  cancelled: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type MaintenanceList = {
  items: MaintenanceRequest[];
  /** The workspace's repair ticket stages, renamed and hidden ones included. */
  stages: OrderStage[];
  /** The repair ticket's fields (the activity's and the workspace's own). */
  fields?: FieldDef[];
  /** The fields the device line is built from when it is left as it is (electronics: brand, model). */
  label_from?: string[];
};

export type MaintenanceFilter = {
  /** "all" or a stage id. */
  stage?: string;
  search?: string;
};

export type MaintenanceDraft = {
  customer_name: string;
  customer_phone: string;
  device_label: string;
  fault: string;
  extra?: Record<string, unknown>;
};

export type MaintenanceStageChange = {
  stage: string;
  /** Omitted stays as it is; null or blank clears the note (backend rule). */
  public_note: string | null;
  internal_note: string | null;
};

export type MaintenanceWriteResult = {
  ok: boolean;
  item: MaintenanceRequest;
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

function listPath({ stage, search }: MaintenanceFilter): string {
  const params = new URLSearchParams();
  if (stage && stage !== "all") params.set("stage", stage);
  const trimmed = search?.trim();
  if (trimmed) params.set("search", trimmed);
  const query = params.toString();
  return query ? `/site/maintenance?${query}` : "/site/maintenance";
}

export function createSiteMaintenanceClient({ baseUrl }: { baseUrl: string }) {
  return {
    list: (filter: MaintenanceFilter = {}) => request<MaintenanceList>(baseUrl, "GET", listPath(filter)),
    create: (draft: MaintenanceDraft) =>
      request<MaintenanceWriteResult>(baseUrl, "POST", "/site/maintenance", draft),
    setStage: (requestId: string, change: MaintenanceStageChange) =>
      request<MaintenanceWriteResult>(baseUrl, "POST", `/site/maintenance/${requestId}/stage`, change),
    cancel: (requestId: string, internalNote?: string | null) =>
      request<MaintenanceWriteResult>(baseUrl, "POST", `/site/maintenance/${requestId}/cancel`,
        internalNote ? { internal_note: internalNote } : {}),
    history: (requestId: string) =>
      request<StageHistory>(baseUrl, "GET", `/site/maintenance/${requestId}/history`),
  };
}
