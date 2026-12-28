import type { Encounter } from "./types";

/** The limits are the server's (EncounterCreate): they only refuse what can't be a reading. */
export const VITALS = [
  { key: "bp_systolic", label: "ضغط الدم الانقباضي", min: 20, max: 350, whole: true },
  { key: "bp_diastolic", label: "الانبساطي", min: 10, max: 250, whole: true },
  { key: "heart_rate", label: "النبض HR", min: 10, max: 350, whole: true },
  { key: "spo2", label: "الأكسجين SpO2 %", min: 1, max: 100, whole: true },
  { key: "temperature", label: "الحرارة °C", min: 20, max: 45, whole: false },
  { key: "blood_glucose", label: "سكر الدم mg/dL", min: 10, max: 1500, whole: false },
] as const;

export type Vital = (typeof VITALS)[number];
export type VitalKey = Vital["key"];

/** A typed vital: null when left empty (not measured), undefined when it can't be a reading. */
export function readVital(raw: string, { min, max, whole }: Pick<Vital, "min" | "max" | "whole">): number | null | undefined {
  const text = raw.trim().replace(/[٠-٩]/g, (c) => String("٠١٢٣٤٥٦٧٨٩".indexOf(c))).replace("٫", ".");
  if (!text) return null;
  const n = /^\d+(\.\d+)?$/.test(text) ? Number(text) : NaN;
  return n >= min && n <= max && (!whole || Number.isInteger(n)) ? n : undefined;
}

/** A recorded vital with its unit, or a dash: a missing one never looks like a reading. */
export const vitalText = (value: number | null | undefined, unit = "") => (value ? `${value}${unit}` : "—");

export const pressureText = (e: Pick<Encounter, "bp_systolic" | "bp_diastolic">) =>
  e.bp_systolic || e.bp_diastolic ? `${vitalText(e.bp_systolic)}/${vitalText(e.bp_diastolic)}` : "—";
