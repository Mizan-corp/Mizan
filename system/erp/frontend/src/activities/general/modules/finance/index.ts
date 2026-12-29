import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

// Finance & Treasury: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "finance",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  routes: [
    { path: "finance", perm: "finance", module: "finance", component: lazy(() => import("./FinancePage")) },
  ],
  samples,
};

export default definition;
