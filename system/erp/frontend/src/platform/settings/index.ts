import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Settings: the platform's own settings screens (docs/MODULE_STANDARD.md, "Settings pages"). What each
// is for, and where it sits, is in the backend's platform/settings/settings.json.
const definition: ModuleDefinition = {
  id: "settings",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  settings: {
    "settings.shop": lazy(() => import("./screens/BusinessProfile")),
    "settings.sign-in": lazy(() => import("./screens/SignInSettings")),
    "settings.fields": lazy(() => import("./screens/FieldsSettings")),
    "settings.stages": lazy(() => import("./screens/StagesSettings")),
    "settings.devices": lazy(() => import("./screens/NetworkDevices")),
  },
};

export default definition;
