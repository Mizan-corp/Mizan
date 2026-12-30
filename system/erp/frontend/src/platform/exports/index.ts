import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// The workspace's data to take away, as a page of Settings (the backend's platform/exports/settings.json).
const definition: ModuleDefinition = {
  id: "exports",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [],
  settings: {
    "exports.files": lazy(() => import("./Files")),
    "exports.sample": lazy(() => import("./Sample")),
  },
};

export default definition;
