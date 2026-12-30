import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Community modules: what this module provides to the app (docs/MODULE_STANDARD.md). Its records' screen is
// registered in App.tsx.
const definition: ModuleDefinition = {
  id: "community",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  settings: {
    "community.installed": lazy(() => import("./settings/Installed")),
    "community.build": lazy(() => import("./settings/Build")),
  },
};

export default definition;
