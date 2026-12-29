import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

// Sales & Invoicing: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "sales",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  routes: [
    { path: "sales", perm: "sales", module: "sales|pos", component: lazy(() => import("./screens/SalesPage")) },
  ],
  samples,
};

export default definition;
