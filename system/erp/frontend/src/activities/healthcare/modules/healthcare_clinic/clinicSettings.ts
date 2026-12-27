import type { WorkspaceProfile } from "@app/lib/workspace";

type Settings = WorkspaceProfile["settings"];

/** A new roster's slot: the activity's default (a dental clinic: 30 minutes), else 15. */
export function defaultSlot(settings: Settings): string {
  const minutes = settings?.healthcare_clinic?.slot_minutes;
  return typeof minutes === "number" && minutes >= 5 && minutes <= 240 ? String(minutes) : "15";
}

/** Whether the clinic has inpatient wards: the beds tab and figure, and the hospital suite's
 *  screens. A dental clinic has none (its variant sets `wards: false`). */
export function hasWards(settings: Settings): boolean {
  return settings?.healthcare_clinic?.wards !== false;
}
