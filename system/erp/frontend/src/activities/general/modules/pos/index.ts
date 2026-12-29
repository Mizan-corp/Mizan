import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { keepsOnDevice } from "@app/lib/movedAddress";
import { tillHoldsBills } from "./heldHere";

// Point of Sale (POS): what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const off = (part: "TillOff" | "ShiftsOff" | "SavedHere") => lazy(() => import("./components/TillOff").then((m) => ({ default: m[part] })));

const definition: ModuleDefinition = {
  id: "pos",
  activity: "general",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {
    "pos.shift_status": lazy(() => import("./widgets").then((m) => ({ default: m.ShiftStatus }))),
    "pos.recent_sales": lazy(() => import("./widgets").then((m) => ({ default: m.RecentSales }))),
  },
  routes: [
    { path: "pos", perm: "pos", module: "pos", component: lazy(() => import("./PosPage")), off: off("TillOff") },
    { path: "pos/new", perm: "pos", module: "pos", frame: "own", component: lazy(() => import("./screens/TillPage")), off: off("TillOff") },
    { path: "shifts", perm: "shifts|shifts:own", module: "pos", component: lazy(() => import("./screens/ShiftsPage")), off: off("ShiftsOff") },
  ],
  openWork: off("SavedHere"),
};

keepsOnDevice(tillHoldsBills);

export default definition;
