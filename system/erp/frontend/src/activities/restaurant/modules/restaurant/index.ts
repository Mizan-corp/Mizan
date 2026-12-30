import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// Restaurant & Dining Hall: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "restaurant",
  activity: "restaurant",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  routes: [
    { path: "restaurant/setup/:part?", perm: "restaurant:setup", module: "restaurant", component: lazy(() => import("./screens/SetupPage")) },
    { path: "restaurant/tables", perm: "restaurant:serve", module: "restaurant", component: lazy(() => import("./screens/HallPage")) },
    { path: "restaurant/orders/:kind/:id?", perm: "restaurant:serve", module: "restaurant", component: lazy(() => import("./screens/OrderPage")) },
    { path: "restaurant/kitchen/:station?", perm: "restaurant:kitchen", module: "restaurant", component: lazy(() => import("./screens/KitchenPage")) },
    { path: "restaurant/recipes", perm: "restaurant:recipes|restaurant:waste", module: "restaurant", component: lazy(() => import("./RecipesAndWastePage")) },
  ],
};

export default definition;
