// When the workspace becomes read-only, or why it is (GET /billing/access). Asked on every load, not taken from the
// session: the workspace's public details carry no dates, and a session can be older than the plan's end.
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useAuth } from "@/stores/auth";
import { isReachable, REMEMBERED, remembered, useConnection } from "./connection";

export interface Access {
  trial: boolean;
  ends_at: string | null;
  /** Read-only now, and why: the trial ended, the paid period did, or an on-site licence isn't valid. */
  ended: "trial" | "paid" | "licence" | null;
  /** The next step (paying) is this user's; the others ask the owner. */
  pays: boolean;
}

export const readAccess = () => remembered<Access>("/billing/access");
export const ACCESS_KEY = ["billing", "access"] as const;

const MINUTE = 60_000;
const day = (at: number) => Date.parse(new Intl.DateTimeFormat("en-CA", { timeZone: "Africa/Cairo" }).format(at));

/** Days on Cairo's calendar until `end`: 0 is today, 1 tomorrow. As the owner's emails count them. */
export const daysUntil = (end: string, now = Date.now()) => Math.round((day(Date.parse(end)) - day(now)) / 86_400_000);

const WARN_DAYS = 7;

/** Whether the banner is up: it has ended, or whoever pays has a week left. */
export const noticeDue = (a: Access) =>
  a.ended ? a.ended !== "licence" : a.pays && !!a.ends_at && daysUntil(a.ends_at) <= WARN_DAYS;

/** The server's word while it answers. Without a connection its last answer, and the end date it gave. */
export function endedNow(a: Access, reachable: boolean, now = Date.now()): Access["ended"] {
  if (a.ended || reachable || !a.ends_at || now <= Date.parse(a.ends_at)) return a.ended;
  return a.trial ? "trial" : "paid";
}

/** Undefined until it is known: nothing is said and nothing is stopped then (the server refuses anyway). */
export function useAccess(): Access | undefined {
  const userId = useAuth((s) => s.user?.id);
  const reachable = useConnection((s) => s.reachable);
  const { data, dataUpdatedAt, refetch } = useQuery({
    queryKey: [...ACCESS_KEY, userId],
    queryFn: readAccess,
    enabled: !!userId,
    retry: false,
    // Paid: the screens open again within a minute.
    refetchInterval: (q) => (q.state.data?.ended ? MINUTE : 5 * MINUTE),
    refetchOnWindowFocus: "always",
    // A date that can't be read is no date: Intl throws on it, and this is on every screen.
    select: (a) => a && { ...a, ends_at: Number.isNaN(Date.parse(a.ends_at ?? "")) ? null : a.ends_at },
    ...REMEMBERED,
  });

  // A screen left open says it at the moment it ends.
  const [, passed] = useState(0);
  const end = data?.ended ? null : data?.ends_at;
  useEffect(() => {
    const left = end ? Date.parse(end) - Date.now() : 0;
    if (left <= 0 || left > 86_400_000) return;
    const timer = setTimeout(() => { passed((n) => n + 1); if (isReachable()) void refetch(); }, left + 1000);
    return () => clearTimeout(timer);
  }, [end, dataUpdatedAt, refetch]);

  return data && { ...data, ended: endedNow(data, reachable) };
}
