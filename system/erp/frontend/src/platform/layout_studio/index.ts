import type { ModuleDefinition } from "@app/framework/types";
import LayoutStudioPage from "./LayoutStudioPage";

// Layout Studio (platform, superadmin only): edits activity layouts with drafts and publish.
// No menu screens on purpose — it is a tool URL (/layout-studio), not workspace navigation.
const definition: ModuleDefinition = {
  id: "layout_studio",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [{ path: "layout-studio", perm: "", component: LayoutStudioPage }],
};

export default definition;
