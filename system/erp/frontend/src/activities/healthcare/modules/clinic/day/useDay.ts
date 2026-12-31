import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useToast } from "@/components/ui";
import type { AppointmentStatus } from "../types";
import type { Day, DayRow, When } from "./types";
import { useSay } from "./words";

export const DAY_KEY = ["clinic-day"] as const;

export function useDay(warehouse_id: string | null | undefined) {
  return useQuery<Day>({
    queryKey: [...DAY_KEY, warehouse_id ?? ""],
    queryFn: () => api.get("/clinic/day", { warehouse_id: warehouse_id || undefined }),
    refetchInterval: 30_000,
  });
}

/** A change to the day: what it says when it works, the server's own words when it doesn't, and the list again. */
export function useChange<T, R = unknown>(send: (what: T) => Promise<R>, said: (what: T, got: R) => string, after?: (what: T, got: R) => void) {
  const { toast } = useToast();
  const { L } = useSay();
  const client = useQueryClient();
  return useMutation<R, Error, T>({
    mutationFn: send,
    onSuccess: (got, what) => {
      toast("success", said(what, got));
      after?.(what, got);
    },
    onError: (e) => toast("error", e.message || L("ماتسجّلش. جرّب تاني.", "It wasn't saved. Try again.")),
    // The clinic's other pages list the same appointments and bills.
    onSettled: () => client.invalidateQueries({ predicate: (q) => String(q.queryKey[0]).startsWith("clinic") }),
  });
}

export type Step = { row: DayRow; status: AppointmentStatus };

export const sendStep = ({ row, status }: Step) => api.post(`/clinic/appointments/${row.id}/status`, { status });
export const sendCancel = ({ row, reason }: { row: DayRow; reason: string }) => api.post(`/clinic/appointments/${row.id}/cancel`, { reason });
export const sendMove = ({ row, at }: { row: DayRow; at: When }) =>
  api.post(`/clinic/appointments/${row.id}/reschedule`, { new_date: at.date, new_time_slot: at.time });
