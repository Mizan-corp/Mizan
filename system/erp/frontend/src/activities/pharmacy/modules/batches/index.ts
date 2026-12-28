import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

// Batches and expiry (FEFO): what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "batches",
  activity: "pharmacy",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {
    "batches.expiring_soon": lazy(() => import("./widgets").then((m) => ({ default: m.ExpiringSoon }))),
  },
  samples,
};

export default definition;
