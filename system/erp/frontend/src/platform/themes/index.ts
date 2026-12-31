import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Themes: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "themes",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  settings: {
    "themes.colours": lazy(() => import("./settings/Colours")),
    "themes.system": lazy(() => import("./settings/SystemPreview")),
    "themes.saved": lazy(() => import("./settings/Saved")),
    "themes.from_file": lazy(() => import("./settings/FromFile")),
  },
};

export default definition;
