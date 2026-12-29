import { lazy } from "react";
import { movedTo } from "@app/framework/moved";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

const APPROVE = "inventory:approve_count", COUNT = `inventory:count|${APPROVE}`; // stocktaking
const SEND = "operations", MOVE = `${SEND}|inventory`, RECEIVE = `operations:receive|${MOVE}`, SEE = `${RECEIVE}|operations:approve`; // transfers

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
    { path: "inventory", perm: "inventory", component: lazy(() => import("./InventoryPage")) },
    { path: "inventory/categories", perm: "inventory", component: lazy(() => import("./screens/CategoriesPage")) },
    { path: "inventory/adjustments", perm: "inventory", component: lazy(() => import("./screens/AdjustmentsPage")) },
    { path: "inventory/stocktakes", perm: COUNT, component: lazy(() => import("./stocktake/StocktakesPage")) },
    { path: "inventory/stocktakes/start", perm: APPROVE, component: lazy(() => import("./stocktake/StartPage")) },
    { path: "inventory/stocktakes/unfinished", perm: APPROVE, component: lazy(() => import("./stocktake/UnfinishedPage")) },
    { path: "inventory/stocktakes/:id/count", perm: COUNT, component: lazy(() => import("./stocktake/CountPage")) },
    { path: "inventory/stocktakes/:id", perm: APPROVE, component: lazy(() => import("./stocktake/ReviewPage")) },
    { path: "inventory/transfers", perm: SEE, component: lazy(() => import("./transfers/TransfersPage")) },
    { path: "inventory/transfers/new", perm: MOVE, component: lazy(() => import("./transfers/SendPage")) },
    { path: "inventory/transfers/ask", perm: SEND, component: lazy(() => import("./transfers/AskPage")) },
    { path: "inventory/transfers/requests/:id", perm: `${SEND}|operations:approve`, component: lazy(() => import("./transfers/RequestPage")) },
    { path: "inventory/transfers/:id/receive", perm: RECEIVE, component: lazy(() => import("./transfers/ReceivePage")) },
    { path: "inventory/transfers/:id", perm: SEE, component: lazy(() => import("./transfers/TransferPage")) },
    { path: "inventory/collections", perm: "inventory", component: lazy(() => import("./screens/CollectionsPage")) },
    { path: "inventory/warehouses", perm: "settings", component: movedTo("/settings/branches") },
  ],
  samples,
  settings: {
    "inventory.branches": lazy(() => import("./settings/Branches")),
  },
};

export default definition;
