// Point of Sale (POS): this module's API calls, used by its screens and widgets.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AskedOf } from "@app/components/branchView";
import { useAuth } from "@/stores/auth";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { shiftHere } from "@app/lib/saleSync";
import { type PosSettings, posSettings } from "./lib";

/** `status` and the fields after it are what the sales screen's words for it are made of (sales/lib statusLabel). */
export interface SaleRow {
  id: string; is_demo?: boolean; invoice_number: string; customer_name: string | null; total: string; created_at: string;
  status: string; returns_total?: string | number | null; net_total: string; is_credit: boolean;
  paid_amount?: string | number | null; payment_method?: string | null; warehouse_id?: string;
}

/** The shifts open now in the branches the user reads. */
export function useOpenShifts(enabled: boolean) {
  return useQuery({
    queryKey: ["shift", "open"], enabled,
    queryFn: () => api.get<{ id: string; warehouse_id: string }[]>("/shifts", { open_only: "true", limit: 500 }),
  });
}

/** The user's open shift in a branch, or null. Without a connection: the last one this device knows of, or an error. */
export function useCurrentShift(warehouseId: string | null | undefined) {
  return useQuery({
    queryKey: ["shift", "dash", warehouseId],
    queryFn: () => shiftHere(warehouseId!),
    enabled: !!warehouseId,
    retry: false,
    ...REMEMBERED,
  });
}

export function useRecentSales(limit: number, { branch, ready }: AskedOf) {
  return useQuery({
    queryKey: ["dash", "recent", limit, branch ?? "all"],
    queryFn: async () => {
      const data = await api.get<SaleRow[] | { items: SaleRow[] }>("/sales", { page: 1, page_size: limit, warehouse_id: branch });
      return Array.isArray(data) ? data : data.items ?? [];
    },
    enabled: ready,
  });
}

/** The most the user's role may take off a sale, in percent; "0": no discounts. */
export function useDiscountLimit(): string {
  const role = useAuth((s) => s.user?.acting_role?.id ?? "none");
  const asks = useAuth((s) => s.can("sales|pos|quotations|sales:discount"));
  const q = useQuery({
    enabled: asks,
    queryKey: ["discount-limit", role],
    queryFn: () => remembered<{ percent: string }>("/sales/discount-limit"),
    staleTime: 60_000,
    retry: false,
    ...REMEMBERED,
  });
  return (asks && q.data?.percent) || "0";
}

/** The till's settings (Settings › Till), with their defaults until loaded or when they can't be read.
 * `buyerDetailsFrom`: the total from which the tax authority asks who bought it; null when it asks nothing of this shop. */
export function usePosSettings(): PosSettings & { loaded: boolean; buyerDetailsFrom: string | null } {
  const q = useQuery({
    queryKey: ["module-settings", "pos"],
    queryFn: () => remembered<{ values: Record<string, unknown>; buyer_details_from?: string | null }>("/pos/settings"),
    staleTime: 60_000,
    retry: false,
    ...REMEMBERED,
  });
  return { ...posSettings(q.data?.values), loaded: q.isSuccess, buyerDetailsFrom: q.data?.buyer_details_from ?? null };
}
