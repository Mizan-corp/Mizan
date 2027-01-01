// Inventory & Supply: this module's API shapes and calls, used by its screens and widgets.
// Quantities and money come as strings (Decimal on the server); dates are ISO strings.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { AskedOf } from "@app/components/branchView";

/** A product that needs attention in a branch, by the server's one rule (inventory/services/stock.py):
 * "low" when all branches together are at or below its reorder point (or have run out, with no point);
 * "out_here" when only this branch has none, and "low_here" when only its shelf is at the point: a transfer solves both. */
export interface LowStockRow {
  product_id: string;
  product_name: string;
  name_en: string | null;
  /** This branch's quantity (null: not counted here), and every counted branch's together. */
  current_qty: string | number | null;
  total_qty: string | number;
  reorder_point: string | number;
  unit: string;
  state: "low" | "out_here" | "low_here";
  is_demo?: boolean;
}

export function useLowStock(warehouseId: string | null | undefined) {
  return useQuery({
    queryKey: ["low-stock", warehouseId],
    queryFn: () => api.get<LowStockRow[]>("/stock/low-stock", { warehouse_id: warehouseId! }),
    enabled: !!warehouseId,
  });
}

/** How much is short: `products` in one of the branches at least, `low` of them to buy, and the branches with a short shelf, the most first. */
export interface ShortSummary { products: number; low: number; is_demo: boolean; branches: { id: string; name: string; products: number }[] }

export function useShort({ branch, ready }: AskedOf) {
  return useQuery({ queryKey: ["low-stock", "summary", branch ?? "all"], queryFn: () => api.get<ShortSummary>("/stock/low-stock/summary", { warehouse_id: branch }), enabled: ready });
}

/** name_en is the English site's name (E1-06); none shows the Arabic there. */
export interface Category { id: string; is_demo?: boolean; name: string; name_en?: string | null; code: string | null; image_url?: string | null }
export interface Subcategory { id: string; is_demo?: boolean; name: string; name_en?: string | null; code: string | null; category_id: string }

export interface WarehouseRow {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  code: string;
  name: string;
  warehouse_type: "warehouse" | "showroom" | string;
  is_active?: boolean;
}

export interface ProductRow {
  id: string;
  /** Sample data (backend framework/samples.py). */
  is_demo?: boolean;
  name: string;
  /** The English name (E1-06); English screens show it, the Arabic one where there is none. */
  name_en?: string | null;
  /** Public address segment on the storefront product route; null when unset. */
  slug?: string | null;
  code: string | null;
  barcode: string | null;
  unit: string;
  retail_price: string;
  wholesale_price: string;
  /** null for a user who may not see costs. */
  cost_price: string | null;
  avg_cost?: string | null;
  company: string | null;
  is_active: boolean;
  /** The category the product is filed under (v145); its subcategory, when set, belongs to it. */
  category_id?: string | null;
  subcategory_id: string | null;
  image_url?: string | null;
  stock_status?: string;
  /** A service has no stock at all; `never_count`: the owner chose not to count it. */
  kind?: "stocked" | "service";
  never_count?: boolean;
  /** The service of «الخدمات» it is sold for: its name and price are changed there. `price_from`: the price is where it starts. */
  offering_id?: string | null;
  price_from?: boolean;
  /** How few in all branches needs an order; 0: none set. */
  reorder_point?: string;
  reorder_level?: number;
  /** null: a service, or not counted yet. Never read as zero. */
  current_qty?: string | null;
}

export interface ProductBarcode { id: string; barcode: string; is_primary: boolean; created_at: string }
export interface ProductDetail extends ProductRow { barcodes: ProductBarcode[] }

export interface Paged<T> { items: T[]; total: number; page: number; pages: number }

export interface MovementRow {
  id: string;
  product_id: string;
  product_name?: string | null;
  product_name_en?: string | null;
  warehouse_id: string;
  warehouse_name?: string | null;
  movement_type: string;
  qty: string;
  unit_cost: string;
  ref_type: string | null;
  note: string | null;
  /** The stocktake it came from: its note is Mizan's own words. */
  stocktake_number: number | null;
  /** The transfer it belongs to: the screen says which, and what someone typed follows. */
  transfer_number: string | null;
  created_by_name?: string | null;
  created_at: string;
}

/** One product of a branch's count, as POST /inventory/stock/counts answers it. */
export interface CountedLine {
  product_id: string;
  /** needs_approval: not saved, it changes a recorded balance and the user may not approve that. */
  status: "saved" | "needs_approval" | "already_counted";
  first: boolean;
  counted: string;
  before: string | null;
  difference: string | null;
}
export interface CountBody {
  warehouse_id: string;
  items: { product_id: string; qty: string; unit_cost?: string }[];
  note?: string | null;
  first_only?: boolean;
}
export const saveCount = (body: CountBody) => api.post<{ items: CountedLine[] }>("/inventory/stock/counts", body);

/** Every query a count changes. */
export const STOCK_KEYS = ["stock", "uncounted", "valuation", "low-stock", "products", "inventory-ledger-products", "inventory-ledger-balances", "movements-ledger"];

export interface UncountedProduct {
  product_id: string; name: string; name_en: string | null; is_demo: boolean; code: string | null; barcode: string | null; unit: string;
  /** What the branch sold of it without a count. */
  sold: string;
}

export interface CollectionItem {
  product_id: string;
  qty: string;
  product_name?: string;
  unit?: string;
  retail_price?: string;
  cost_price?: string | null;
  /** The average cost (ADR-014 D5), what stock is valued at; null without the cost permission. */
  avg_cost?: string | null;
}
export interface Collection {
  id: string;
  name: string;
  description: string | null;
  retail_price: string;
  wholesale_price: string;
  items: CollectionItem[] | null;
}

export function useCategories() {
  return useQuery({ queryKey: ["categories"], queryFn: () => api.get<Category[]>("/categories") });
}

export function useSubcategories() {
  return useQuery({ queryKey: ["subcategories"], queryFn: () => api.get<Subcategory[]>("/subcategories") });
}

/** The active warehouses (every screen's branch pickers). */
export function useWarehouses() {
  return useQuery({ queryKey: ["warehouses"], queryFn: () => api.get<WarehouseRow[]>("/stock/warehouses") });
}
