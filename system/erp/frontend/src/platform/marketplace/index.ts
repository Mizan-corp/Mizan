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
  routes: [{ path: "modules", perm: "", component: movedTo("/settings/modules", { "#themes": "/settings/look" }) }],
  settings: {
    "marketplace.modules": lazy(() => import("./settings/Modules")),
    "marketplace.store": lazy(() => import("./settings/Store")),
  },
};

export default definition;
