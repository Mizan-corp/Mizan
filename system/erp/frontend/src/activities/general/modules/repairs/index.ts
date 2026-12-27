import { lazy } from "react";
import type { ModuleDefinition } from "@app/framework/types";

const RepairsPage = lazy(() => import("./screens/RepairsPage"));
const TicketPage = lazy(() => import("./screens/TicketPage"));

// Repair tickets, for any activity: a shop needs no website to use them (docs/MODULE_STANDARD.md).
const definition: ModuleDefinition = {
  id: "repairs",
  activity: "general",
  kind: "business",
  status: "active",
  screens: { "repairs.tickets": RepairsPage },
  widgets: {},
  routes: [
    { path: "repairs", perm: "repairs:view", module: "repairs", component: RepairsPage },
    { path: "repairs/tickets/:ticketId", perm: "repairs:view", module: "repairs", component: TicketPage },
  ],
};

export default definition;
