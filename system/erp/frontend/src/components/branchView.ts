// What the home and the sales list show: every branch the user works in, or the one chosen in the top bar. The till, the shifts
// and every other page work in one branch (useBranch): the last one chosen.
import { useSyncExternalStore } from "react";
import { useErpText } from "@app/lib/erpStrings";
import { useBranch } from "./AppShell";
import "./shellStrings";

/** "one" once somebody chose a branch on this device. Until then, whoever has several starts on all of them. */
const KEY = "mizan.branches";
const CHANGED = "mizan-branch-changed";

function subscribe(changed: () => void) {
  window.addEventListener("storage", changed);
  window.addEventListener(CHANGED, changed);
  return () => {
    window.removeEventListener("storage", changed);
    window.removeEventListener(CHANGED, changed);
  };
}

export function showBranches(which: "all" | "one") {
  localStorage.setItem(KEY, which);
  window.dispatchEvent(new Event(CHANGED));
}

/** What a request is asked with: `branch` left out, the server answers for every branch the user reads. */
export interface AskedOf {
  branch?: string;
  /** The user's branches are known, so the question won't change under the answer. */
  ready: boolean;
}

export function useBranchView() {
  const { t } = useErpText();
  const { warehouses = [], branchId, branchName, noBranch, branchError } = useBranch();
  const chosen = useSyncExternalStore(subscribe, () => localStorage.getItem(KEY));
  const stored = useSyncExternalStore(subscribe, () => localStorage.getItem("mizan.branch"));
  const several = warehouses.length > 1;
  // A branch they were moved from isn't shown, nor another in its place without saying so.
  const all = several && (chosen !== "one" || !warehouses.some((w) => w.id === stored));
  const asked: AskedOf = { ready: !!branchId || !!noBranch || !!branchError, branch: several && !all ? branchId ?? undefined : undefined };
  return { several, all, count: warehouses.length, name: all ? t("كل فروعي") : branchName, asked, nameOf: (id: string) => warehouses.find((w) => w.id === id)?.name };
}
