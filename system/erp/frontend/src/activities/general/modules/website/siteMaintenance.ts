// Client for the Website tab's maintenance API (/site/maintenance,
// app/platform/site/maintenance.py). Repair tracking is website-side (G11): the merchant
// books a device that arrived by phone or in person, moves it along the fixed repair
// ladder and cancels wrong records. Editing the booking and deleting stay out of v1
// (docs/studio-maintenance-tracking-design.md, D3).
import { SiteApiError, siteRequestHeaders } from "@app/platform/site/studio/sitePages";

export type MaintenanceRequest = {
  id: string;
  tracking_code: string;
  customer_name: string;
  customer_phone: string;
  device_label: string;
  fault: string;
  step: number;
  step_key: string;
  public_note: string | null;
  internal_note: string | null;
  cancelled: boolean;
  created_at: string | null;
  updated_at: string | null;
};

export type MaintenanceList = {
  items: MaintenanceRequest[];
  steps: string[];
};

export type MaintenanceFilter = {
  /** "all", a step index as a string, or "cancelled". */
  step?: string;
  search?: string;
};

export type MaintenanceDraft = {
  customer_name: string;
  customer_phone: string;
  device_label: string;
  fault: string;
};

export type MaintenanceStepChange = {
  step: number;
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

function listPath({ step, search }: MaintenanceFilter): string {
  const params = new URLSearchParams();
  if (step && step !== "all") params.set("step", step);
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
    setStep: (requestId: string, change: MaintenanceStepChange) =>
      request<MaintenanceWriteResult>(baseUrl, "POST", `/site/maintenance/${requestId}/step`, change),
    cancel: (requestId: string) =>
      request<MaintenanceWriteResult>(baseUrl, "POST", `/site/maintenance/${requestId}/cancel`, {}),
  };
}
