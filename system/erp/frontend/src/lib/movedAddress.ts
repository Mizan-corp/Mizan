/**
 * A shop's old address (ADR-008: <slug>.<domain>) opens the new one. What a till keeps is kept per
 * address: a sale waiting to be sent, a bill on hold. Left behind, nobody would see it again. So the
 * app moves only as a page opens and only when this device holds nothing here; until then the shop goes
 * on working at the old address, where its session and its sales are, and MovedBanner says so.
 *
 * On site there is no such address (HOST_WORKSPACE is null): nothing here runs.
 */
import { create } from "zustand";
import { api } from "@/lib/api";
import { workspaceUrl } from "@/lib/urls";
import { idb, KV, SHIFT_KEY } from "./deviceStore";
import { listQueue } from "./offline";
import { HOST_WORKSPACE } from "./tenant";

type Check = () => boolean | Promise<boolean>;

const checks: Check[] = [
  async () => (await listQueue()).length > 0,
  async () => (await idb<IDBValidKey[]>(KV, "readonly", (s) => s.getAllKeys())).some((k) => String(k).startsWith(SHIFT_KEY)),
];

/** A module says what else it keeps on the device that can't be left behind. */
export const keepsOnDevice = (check: Check) => { checks.push(check); };

/** Whether this device holds something at this address; a device that can't say is taken to. */
export async function holdsSomething(): Promise<boolean> {
  try {
    return (await Promise.all(checks.map((check) => check()))).some(Boolean);
  } catch {
    return true;
  }
}

/** The name the shop has now, once this address is known to be an old one it can't leave yet. */
export const useMoved = create<{ slug: string | null }>(() => ({ slug: null }));

export const newHost = (slug: string) => new URL(workspaceUrl(slug)).host;

/** Open the same page at the shop's own current address, unless the device holds something here. */
export async function leaveFor(slug: string): Promise<boolean> {
  if (await holdsSomething()) {
    useMoved.setState({ slug });
    return false;
  }
  const { pathname, search, hash } = window.location;
  window.location.replace(workspaceUrl(slug, pathname + search + hash));
  return true;
}

/** The connection is back after the page opened without one: learn it, and leave moving to the cashier. */
export async function askWhetherMoved(): Promise<void> {
  if (!HOST_WORKSPACE || useMoved.getState().slug) return;
  const now = await api.get<{ slug: string; moved?: boolean }>(`/tenants/resolve/${HOST_WORKSPACE}`, undefined, { timeoutMs: 10_000 })
    .catch(() => null);
  if (now?.moved) useMoved.setState({ slug: now.slug });
}
