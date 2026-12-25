import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Website: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// declared here and built into the route table by App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "website",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  // Gated twice on purpose: the role needs one of the site's areas (ERP-GAPS G6), and the workspace needs the
  // website module active. Without the module the shell shows the "not enabled" panel
  // instead of a page whose every request would 404.
  routes: [{ path: "website", perm: "site.design|site.orders|site.customers|site.messages|site.settings", module: "website", component: lazy(() => import("./WebsitePage")) }],
};

export default definition;
