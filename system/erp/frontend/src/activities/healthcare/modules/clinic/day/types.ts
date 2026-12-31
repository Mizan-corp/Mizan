import type { AppointmentStatus } from "../types";

/** GET /clinic/day. Money is null for whoever doesn't take it. */
export interface DayRow {
  id: string;
  patient_id: string;
  /** The visit's branch; null for one from before branches were kept. */
  warehouse_id: string | null;
  name: string;
  phone: string;
  doctor_user_id: string | null;
  doctor_name: string;
  department: string;
  status: AppointmentStatus;
  /** The branch keeps a waiting list. Without one, nobody marks who arrived and a booking goes straight in. */
  waits: boolean;
  /** "HH:MM", or empty for someone who came without an appointment. */
  at: string;
  /** When this status began, if anyone recorded it. */
  since: string | null;
  /** The price agreed for the visit; null when nobody said it yet. */
  fee: string | null;
  lines: { what: string; amount: string }[];
  insurer: string | null;
  /** The insurer's percentage, for a finished visit whose price nobody said yet. */
  insured: string | null;
  total: string | null;
  paid: string | null;
  left: string | null;
}

export interface DayDoctor {
  user_id: string | null;
  name: string;
}

export interface Day {
  date: string;
  now: string;
  waits: boolean;
  doctors: DayDoctor[];
  rows: DayRow[];
}

/** A day and a time picked for an appointment. */
export interface When {
  date: string;
  time: string;
}

export const doctorKey = (d: { doctor_user_id?: string | null; user_id?: string | null; doctor_name?: string; name?: string }): string =>
  d.doctor_user_id ?? d.user_id ?? d.doctor_name ?? d.name ?? "";
