import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Stock Operations: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "operations",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  // Asking another branch for goods is on the transfers page, and closes with this module.
  routes: [
    { path: "inventory/transfers/ask", perm: "operations", module: "operations", component: lazy(() => import("../inventory/transfers/AskPage")) },
    { path: "inventory/transfers/requests/:id", perm: "operations|operations:approve", module: "operations", component: lazy(() => import("../inventory/transfers/RequestPage")) },
  ],
};

export default definition;
