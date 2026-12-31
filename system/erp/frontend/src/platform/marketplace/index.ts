import { lazy } from "react";
import { movedTo } from "@app/framework/moved";
import type { ModuleDefinition } from "@app/framework/types";

// Module marketplace and self-configuration: what this module provides to the app (docs/MODULE_STANDARD.md).
const definition: ModuleDefinition = {
  id: "marketplace",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [
    { path: "modules", perm: "", component: movedTo("/settings/work", { "#themes": "/settings/look" }) },
    { path: "settings/modules", perm: "", component: movedTo("/settings/work") },
  ],
  settings: {
    "marketplace.left": lazy(() => import("./settings/Left")),
    "marketplace.shape": lazy(() => import("./settings/Shape")),
    "marketplace.store": lazy(() => import("./settings/Store")),
  },
};

export default definition;
