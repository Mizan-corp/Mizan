import { lazy } from "react";
import { movedTo } from "@app/framework/moved";
import type { ModuleDefinition } from "@app/framework/types";

// Base & Core System: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "core",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [{ path: "users", perm: "users", component: movedTo("/settings/staff") }],
  settings: {
    "core.staff": lazy(() => import("./settings/Staff")),
    "core.my-screen": lazy(() => import("./settings/MyScreen")),
    "core.my-account": lazy(() => import("./settings/MyAccount")),
  },
};

export default definition;
