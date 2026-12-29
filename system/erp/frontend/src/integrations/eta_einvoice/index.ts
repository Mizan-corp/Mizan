import type { ModuleDefinition } from "@app/framework/types";

// Tax authority e-receipts: what this module provides to the app (docs/MODULE_STANDARD.md). Planned: its
// page (/eta) is named in App.tsx until it is offered, and is in no menu.
const definition: ModuleDefinition = {
  id: "eta_einvoice",
  activity: "general",
  kind: "integration",
  status: "planned",
  screens: {},
  widgets: {},
};

export default definition;
