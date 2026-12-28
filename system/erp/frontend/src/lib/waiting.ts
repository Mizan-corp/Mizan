// What still waits on the shop from its site, for the menu's counts (GET /site/waiting,
// app/platform/site/arrivals.py): orders to confirm, messages to read, service requests to answer.
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { MenuGroup } from "@app/lib/nav";

export type Waiting = { orders: number; messages: number; requests: number };

/** Invalidated when an order moves or a message is read, so the counts follow at once. */
export const WAITING = ["website", "waiting"];

const COUNTED: Record<string, (w: Waiting) => number> = {
  "/website": (w) => w.orders + w.messages,
  "/helpdesk": (w) => w.requests,
};

/** Asked for again every minute. */
export function useWaitingCounts(enabled: boolean): Waiting | undefined {
  const { data } = useQuery({
    queryKey: WAITING, queryFn: () => api.get<Waiting>("/site/waiting"), enabled, refetchInterval: 60_000, staleTime: 15_000, retry: false,
  });
  return enabled ? data : undefined;
}

/** The count of a menu entry by its path; 0 for the entries that have none. Asked for only when the
 * role's menu has one of them. */
export function useWaiting(menu: MenuGroup[]): (path: string) => number {
  const data = useWaitingCounts(menu.some((g) => g.items.some((i) => i.path in COUNTED)));
  return (path) => (data && COUNTED[path]?.(data)) || 0;
}
