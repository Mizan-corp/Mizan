import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

// Healthcare & Clinic/Hospital ERP: what this module provides to the app (docs/MODULE_STANDARD.md). Routes are
// registered in App.tsx; menus come from the manifest's "screens" and widgets render by id
// on the role's dashboard (ADR-006 phase 5).
const definition: ModuleDefinition = {
  id: "healthcare_clinic",
  activity: "healthcare",
  kind: "business",
  status: "active",
  screens: {},
  widgets: {},
  routes: [
    { path: "clinic", perm: "", module: "healthcare_clinic", component: lazy(() => import("./ClinicHealthcarePage")) },
    { path: "clinic/:moduleSlug", perm: "", module: "healthcare_clinic", component: lazy(() => import("./ClinicHealthcarePage")) },
  ],
  samples,
};

export default definition;
