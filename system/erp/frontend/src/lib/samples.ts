// The workspace's sample data (backend framework/samples.py): whether there is any, and the samples
// whose rows carry no `is_demo` of their own.
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";
import { REMEMBERED, remembered } from "@app/lib/connection";

export interface SampleData {
  any: boolean;
  /** How many of what people meet first, by table. */
  counts: Record<string, number>;
  /** Ids of the samples whose rows carry no `is_demo`, by table. */
  records: Record<string, string[]>;
  can_remove: boolean;
}

export interface SamplePlan {
  remove: Record<string, number>;
  keep: Record<string, number>;
  /** Names exactly this plan: the removal is refused when it is no longer the one shown. */
  token: string;
  /** What a module's backend has to say about the removal, by module. */
  notes: Record<string, Record<string, string | number>>;
  /** Nothing is left to remove. */
  empty: boolean;
  blocked: string | null;
  blocked_en: string | null;
}

export const SAMPLES_KEY = ["samples"];

export function useSampleData() {
  const signedIn = useAuth((s) => !!s.user);
  return useQuery({
    queryKey: SAMPLES_KEY,
    queryFn: () => remembered<SampleData>("/platform/samples"),
    enabled: signedIn,
    staleTime: 5 * 60_000,
    ...REMEMBERED,
  }).data;
}

/** Whether a row of a module's `table` is a sample. */
export function useIsSample(table: string): (id: string) => boolean {
  const ids = useSampleData()?.records?.[table];
  return (id) => !!ids?.includes(id);
}
