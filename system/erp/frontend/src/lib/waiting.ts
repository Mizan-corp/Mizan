// What still waits on the shop, for the menu's counts: from its site (GET /site/waiting,
// app/platform/site/arrivals.py), orders to confirm, messages to read, service requests to answer; and
// messages to its customers that nobody sent yet (GET /customer-messages/waiting/count).
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { MenuGroup } from "@app/lib/nav";
import { useAuth } from "@/stores/auth";

export type Waiting = { orders: number; messages: number; requests: number };

/** Invalidated when an order moves or a message is read, so the counts follow at once. */
export const WAITING = ["website", "waiting"];
/** The messages to customers, under WAITING: an order that moves changes what there is to send. */
export const UNSENT = [...WAITING, "unsent"];
const UNSENT_PATH = "/customer-messages";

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

function useUnsentCount(enabled: boolean): number {
  const { data } = useQuery({
    queryKey: [...UNSENT, "count"], queryFn: () => api.get<{ n: number }>("/customer-messages/waiting/count"), enabled, refetchInterval: 60_000, staleTime: 15_000, retry: false,
  });
  return (enabled && data?.n) || 0;
}

/** Who the server answers: the menu shows «الموقع» to who only edits the site too. */
const ANSWERED = "site.orders|site.messages|helpdesk:view";

/** The count of a menu entry by its path; 0 for the entries that have none. Each is asked for only when
 * the role's menu has its entry. */
export function useWaiting(menu: MenuGroup[]): (path: string) => number {
  const has = (counted: (path: string) => boolean) => menu.some((g) => g.items.some((i) => counted(i.path)));
  const can = useAuth((s) => s.can);
  const data = useWaitingCounts(can(ANSWERED) && has((path) => path in COUNTED));
  const unsent = useUnsentCount(has((path) => path === UNSENT_PATH));
  return (path) => (path === UNSENT_PATH ? unsent : (data && COUNTED[path]?.(data)) || 0);
}
