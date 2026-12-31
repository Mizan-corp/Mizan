import { lazy } from "react";
import { PackagePlus } from "lucide-react";
import type { ModuleDefinition } from "@app/framework/types";
import { samples } from "./samples";

const RepairsPage = lazy(() => import("./screens/RepairsPage"));
const TicketPage = lazy(() => import("./screens/TicketPage"));
const card = (name: "Ready" | "Answer" | "Workshop" | "Waiting") => lazy(() => import("./widgets").then((m) => ({ default: m[name] })));

// Repair tickets, for any activity: a shop needs no website to use them (docs/MODULE_STANDARD.md).
const definition: ModuleDefinition = {
  id: "repairs",
  activity: "general",
  kind: "business",
  status: "active",
  screens: { "repairs.tickets": RepairsPage },
  widgets: { "repairs.ready": card("Ready"), "repairs.answer": card("Answer"), "repairs.workshop": card("Workshop") },
  waiting: { "repairs.tickets": card("Waiting") },
  start: { "repairs.tickets": { label: "استلم جهاز", label_en: "Take in a device", icon: PackagePlus, to: "/repairs?new=1", perm: "repairs:manage" } },
  recordPath: (ticket) => `/repairs/tickets/${ticket}`,
  phoneRows: ["repairs.ready", "repairs.answer", "repairs.workshop"],
  routes: [
    { path: "repairs", perm: "repairs:view", module: "repairs", component: RepairsPage },
    { path: "repairs/tickets/:ticketId", perm: "repairs:view", module: "repairs", component: TicketPage },
  ],
  settings: {
    "repairs.stages": lazy(() => import("./settings/Panels").then((m) => ({ default: m.RepairStages }))),
    "repairs.device": lazy(() => import("./settings/Panels").then((m) => ({ default: m.RepairDevice }))),
  },
  samples,
};

export default definition;
