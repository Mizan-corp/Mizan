// Batches and expiry (FEFO): this module's API calls (paths under /modules/batches), used by its screens and widgets.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";

export interface ExpiringBatch {
  id: string; product_id: string; product_name: string; warehouse_id: string; warehouse_name: string;
  batch_number: string; expiry_date: string; qty: string; status: string; days_left: number;
}

/** Expired batches with stock, then those expiring within `days`, soonest first. */
export function useExpiringBatches(warehouseId: string | null | undefined, days = 90, enabled = true) {
  return useQuery({
    enabled,
    queryKey: ["batches", "expiring", warehouseId, days],
    queryFn: () => api.get<ExpiringBatch[]>("/modules/batches/expiring", { days, ...(warehouseId ? { warehouse_id: warehouseId } : {}) }),
  });
}

/** Goods in stock with no expiry date: a count finds them so. One row for a medicine in a branch. */
export interface UndatedLot {
  id: string; product_id: string; product_name: string; product_name_en: string | null; barcode: string | null; unit: string;
  warehouse_id: string; warehouse_name: string; batch_number: string | null; qty: string; status: "active" | "quarantined"; is_controlled: boolean;
}
/** `total` medicines and their `pieces`, whatever is searched for; `found`: the rows the search finds. */
export interface Undated { items: UndatedLot[]; found: number; page: number; pages: number; total: number; pieces: string }

export function useUndated({ warehouseId, search = "", page = 1, size = 50, enabled = true }: { warehouseId?: string | null; search?: string; page?: number; size?: number; enabled?: boolean } = {}) {
  return useQuery({
    queryKey: ["batches", "undated", warehouseId ?? null, search, page, size],
    queryFn: () => api.get<Undated>("/modules/batches/undated", { page, page_size: size, ...(search && { search }), ...(warehouseId && { warehouse_id: warehouseId }) }),
    placeholderData: keepPreviousData,
    enabled,
  });
}

/** `qty`: how many of them are of this batch. `seen`: how many the screen showed; the server refuses if that has changed. */
export const writeDate = (lot: UndatedLot, said: { batch_number: string; expiry_date: string; qty: string }) =>
  api.post<{ batch_number: string; expiry_date: string; left: string }>(`/modules/batches/${lot.id}/date`, { ...said, seen: lot.qty });
