import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

const APPROVE = "inventory:approve_count", COUNT = `inventory:count|${APPROVE}`; // stocktaking

// Inventory & Supply: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "inventory",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {
    "inventory.low_stock_count": lazy(() => import("./widgets").then((m) => ({ default: m.LowStockCount }))),
    "inventory.low_stock": lazy(() => import("./widgets").then((m) => ({ default: m.LowStock }))),
  },
  routes: [
    { path: "inventory", perm: "inventory", module: "inventory", component: lazy(() => import("./InventoryPage")) },
    { path: "inventory/categories", perm: "inventory", module: "inventory", component: lazy(() => import("./screens/CategoriesPage")) },
    { path: "inventory/adjustments", perm: "inventory", module: "inventory", component: lazy(() => import("./screens/AdjustmentsPage")) },
    { path: "inventory/stocktakes", perm: COUNT, module: "inventory", component: lazy(() => import("./stocktake/StocktakesPage")) },
    { path: "inventory/stocktakes/start", perm: APPROVE, module: "inventory", component: lazy(() => import("./stocktake/StartPage")) },
    { path: "inventory/stocktakes/unfinished", perm: APPROVE, module: "inventory", component: lazy(() => import("./stocktake/UnfinishedPage")) },
    { path: "inventory/stocktakes/:id/count", perm: COUNT, module: "inventory", component: lazy(() => import("./stocktake/CountPage")) },
    { path: "inventory/stocktakes/:id", perm: APPROVE, module: "inventory", component: lazy(() => import("./stocktake/ReviewPage")) },
    { path: "inventory/collections", perm: "inventory", module: "inventory", component: lazy(() => import("./screens/CollectionsPage")) },
    { path: "inventory/warehouses", perm: "settings", component: lazy(() => import("./screens/WarehousesPage")) },
  ],
  samples,
};

export default definition;
