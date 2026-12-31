import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// The ready messages, as a page of Settings (the backend's platform/messaging/settings.json).
const definition: ModuleDefinition = {
  id: "messaging",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  settings: {
    "messaging.messages": lazy(() => import("./Messages")),
  },
};

export default definition;
