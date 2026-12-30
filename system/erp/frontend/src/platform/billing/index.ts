import { lazy } from "react";
import { movedTo } from "@app/framework/moved";
import type { ModuleDefinition } from "@app/framework/types";

// The workspace's plan with Mizan, as a page of Settings (the backend's platform/billing/settings.json).
const definition: ModuleDefinition = {
  id: "billing",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [{ path: "pricing", perm: "", component: movedTo("/settings/plan") }],
  settings: {
    "billing.plan": lazy(() => import("./Plan")),
    "billing.use": lazy(() => import("./PlanUse")),
    "billing.paid": lazy(() => import("./PlanPaid")),
  },
};

export default definition;
