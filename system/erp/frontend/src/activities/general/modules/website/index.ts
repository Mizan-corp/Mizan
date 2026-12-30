import { lazy } from "react";
import { movedTo } from "@app/framework/moved";
import type { ModuleDefinition } from "@app/framework/types";
import { WEBSITE_PERM } from "./websiteScreens";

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
  // One address per screen (PLAN E1-15). Gated twice on purpose: the role needs the screen's area (ERP-GAPS
  // G6), and the workspace needs the website module active. Without the module /website offers to switch
  // it on, the orders already in can still be finished, and the others say it is off.
  routes: [
    { path: "website", perm: WEBSITE_PERM, module: "website", component: lazy(() => import("./WebsitePage")), off: lazy(() => import("./WebsiteOff")) },
    { path: "website/orders", perm: "site.orders", module: "website", component: lazy(() => import("./screens").then((m) => ({ default: m.OrdersScreen }))), off: lazy(() => import("./OrdersWhileOff")) },
    { path: "website/messages", perm: "site.messages", module: "website", component: lazy(() => import("./screens").then((m) => ({ default: m.MessagesScreen }))) },
    { path: "website/customers", perm: "site.customers", module: "website", component: lazy(() => import("./screens").then((m) => ({ default: m.CustomersScreen }))) },
    { path: "website/delivery", perm: "site.settings", module: "website", component: movedTo("/settings/delivery") },
  ],
  settings: {
    "website.zones": lazy(() => import("./settings/Zones")),
  },
};

export default definition;
