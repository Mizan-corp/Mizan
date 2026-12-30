import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

// The printing station: a page left open beside a printer, for the places the modules name in their papers.py. Who may print for a
// place is the server's to say, so the page has no permission of its own.
const definition: ModuleDefinition = {
  id: "printing",
  activity: "general",
  kind: "platform",
  status: "active",
  screens: {},
  widgets: {},
  routes: [{ path: "print", perm: "", component: lazy(() => import("./screens/StationPage")) }],
};

export default definition;
