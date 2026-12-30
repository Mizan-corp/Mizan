import type { ModuleDefinition } from "@app/framework/types";

// The kitchen's screen is the restaurant module's (screens/KitchenPage). This one goes with its table, one release later.
const definition: ModuleDefinition = {
  id: "kitchen_display",
  activity: "restaurant",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  routes: [],
};

export default definition;
