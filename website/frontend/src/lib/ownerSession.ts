/**
 * The owner's session, as the website knows it (E1-12).
 *
 * The session is an httpOnly cookie on the owner API, shared with the owner panel: no page holds a
 * token. The website asks the API who is signed in, and only when a sign-in left its mark in this
 * browser (lib/ownerMark), so a visitor's page never makes the request. Signing out happens in the
 * panel (/signout there), for both.
 */
import { useSyncExternalStore } from "react";
import { useQuery } from "@tanstack/react-query";
import { clearOwnerMark, markOwner, ownerMarked } from "@/lib/ownerMark";
import { appUrl, OWNER_API_URL } from "@/lib/urls";

const listeners = new Set<() => void>();
const changed = () => listeners.forEach((l) => l());

// The copy of the owner's token the website kept here before the cookie.
try {
  if (typeof localStorage !== "undefined") localStorage.removeItem("mizan.owner_session");
} catch {
  /* storage unavailable */
}

const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};

/** Trade signup's one-time code for the session's cookie. */
export async function startOwnerSession(code: string): Promise<void> {
  const res = await fetch(`${OWNER_API_URL}/account/session`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ code }),
  });
  if (!res.ok) throw new Error(String(res.status));
  markOwner(((await res.json()) as { expires_in: number }).expires_in);
  changed();
}

export function forgetOwner(): void {
  clearOwnerMark();
  changed();
}

/** The signed-in owner, checked with the owner API; null when signed out or expired. */
export function useOwner(): { fullName: string } | null {
  const marked = useSyncExternalStore(subscribe, ownerMarked, () => false);
  const q = useQuery({
    queryKey: ["owner-session"],
    enabled: marked,
    retry: false,
    staleTime: 5 * 60_000,
    queryFn: async () => {
      const res = await fetch(`${OWNER_API_URL}/account/me`, { credentials: "include" });
      if (res.status === 401) {
        forgetOwner();
        return null;
      }
      if (!res.ok) throw new Error(String(res.status));
      return (await res.json()) as { full_name: string };
    },
  });
  return marked && q.data ? { fullName: q.data.full_name } : null;
}

export function toOwnerPanel(path = "/"): void {
  window.location.assign(appUrl("owner", path));
}
