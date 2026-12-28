// Whether the server can be reached, as the till sees it: a shop's router often stays up while its
// internet is down, so the browser's own `onLine` is only a hint. Lost when a request gets no answer;
// back when a check does.
import { create } from "zustand";
import { api, isUnreachable } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { kvGet, kvSet } from "./deviceStore";

export const useConnection = create<{ reachable: boolean }>(() => ({
  reachable: typeof navigator === "undefined" || navigator.onLine !== false,
}));

export const isReachable = () => useConnection.getState().reachable;
export function noteConnection(reachable: boolean) {
  if (isReachable() !== reachable) useConnection.setState({ reachable });
}

export async function checkConnection(): Promise<boolean> {
  try {
    await api.get("/health", undefined, { timeoutMs: 6000 });
    noteConnection(true);
  } catch (e) {
    noteConnection(!isUnreachable(e));
  }
  return isReachable();
}

type Query = Record<string, string | number | undefined>;

export const deviceKey = (name: string) => `${useAuth.getState().user?.id ?? "-"}|${name}`;
const answerKey = (path: string, query?: Query) => deviceKey(`${path}?${JSON.stringify(query ?? {})}`);

/** GET, keeping the answer on the device; with no connection, the last answer kept. */
export async function remembered<T>(path: string, query?: Query): Promise<T> {
  const key = answerKey(path, query);
  const kept = () => kvGet<{ value: T }>(key).catch(() => undefined);
  if (!isReachable()) {
    const hit = await kept();
    if (hit) return hit.value;
  }
  try {
    const value = await api.get<T>(path, query, { timeoutMs: 8000 });
    void kvSet(key, { value }).catch(() => undefined);
    noteConnection(true);
    return value;
  } catch (e) {
    if (!isUnreachable(e)) throw e;
    noteConnection(false);
    const hit = await kept();
    if (hit) return hit.value;
    throw e;
  }
}

/** For queries answered by `remembered`: they run without a connection too, and again when it returns. */
export const REMEMBERED = { networkMode: "always", refetchOnReconnect: true } as const;
