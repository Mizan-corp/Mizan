import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

const GuidesPage = lazy(() => import("./screens/GuidesPage"));
const GuidePage = lazy(() => import("./screens/GuidePage"));

// Guides: the short articles a shop writes for its website (docs/MODULE_STANDARD.md).
const definition: ModuleDefinition = {
  id: "guides",
  activity: "general",
  kind: "business",
  status: "active",
  screens: { "guides.list": GuidesPage },
  widgets: {},
  routes: [
    { path: "guides", perm: "guides:manage", module: "guides", component: GuidesPage },
    { path: "guides/:guideId", perm: "guides:manage", module: "guides", component: GuidePage },
  ],
};

export default definition;
