import type { ComponentType } from "react";
import type { FirstStep, HomeStart, ModuleDefinition } from "./types";

// Every module's definition (activities/<activity>/modules/<module>/index.ts, platform/*, integrations/*).
const found = import.meta.glob<{ default: ModuleDefinition }>(
  ["../activities/*/modules/*/index.ts", "../platform/*/index.ts", "../integrations/*/index.ts"],
  { eager: true },
);

/** Built modules only; planned ones are laid out but not offered. */
export const moduleDefinitions: ModuleDefinition[] = Object.values(found)
  .map((m) => m.default)
  .filter((m) => m.status === "active");

export function moduleDefinition(id: string): ModuleDefinition | undefined {
  return moduleDefinitions.find((m) => m.id === id);
}

/** The component for a widget id the backend's dashboard lists ("<module>.<name>"). */
export function widgetComponent(id: string): ComponentType | undefined {
  const module = id.split(".")[0];
  return moduleDefinition(module)?.widgets[id];
}

/** The line that says what waits on a screen ("<module>.<name>"), when its module has one. */
export function waitingLine(screenId: string): ComponentType | undefined {
  return moduleDefinition(screenId.split(".")[0])?.waiting?.[screenId];
}

/** What is started from a screen ("<module>.<name>"), when its module says. */
export function homeStart(screenId: string): HomeStart | undefined {
  return moduleDefinition(screenId.split(".")[0])?.start?.[screenId];
}

/** A new shop's step ("<module>.<step>"), when its module gives it. */
export function firstStep(id: string): FirstStep | undefined {
  const [module, step] = id.split(".");
  return step ? moduleDefinition(module)?.firstSteps?.[step] : undefined;
}

/** Whether a widget is a row of its module's card on a phone. */
export const isPhoneRow = (widgetId: string): boolean => !!moduleDefinition(widgetId.split(".")[0])?.phoneRows?.includes(widgetId);
