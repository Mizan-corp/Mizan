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
    "settings.vat-sample": lazy(() => import("./screens/VatSample")),
    "settings.sign_in": lazy(() => import("./screens/SignInNow")),
    "settings.sign_in_link": lazy(() => import("./screens/SignInLink")),
    "settings.sign_in_looks": lazy(() => import("./screens/SignInLooks")),
    "settings.fields": lazy(() => import("./screens/FieldsSettings")),
    "settings.stages": lazy(() => import("./screens/StagesSettings")),
    "settings.devices": lazy(() => import("./screens/NetworkDevices")),
  },
};

export default definition;
