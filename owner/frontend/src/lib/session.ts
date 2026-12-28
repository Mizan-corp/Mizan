import { api, signOutSession } from "@/lib/api";
import { clearOwnerMark, markOwner } from "@/lib/ownerMark";
import { appUrl } from "@/lib/urls";
import { useAuth } from "@/stores/auth";

/**
 * The owner's session (E1-12): an httpOnly cookie on the owner API, which this page never sees. It
 * keeps only the session's CSRF token, in memory; `useMe` brings it back after a reload.
 *
 * Owners sign in on this panel's /login (ADR-008); `next` returns them to the page they were on.
 * Paths here are inside the panel (its base, /owner/ on the one domain, is added by the router).
 */
let leaving = false;
const BASE = import.meta.env.BASE_URL.replace(/\/+$/, "");
const inPanel = (path: string) => path.startsWith(BASE) ? path.slice(BASE.length) || "/" : path;

/** Trade a sign-in's one-time code for the session's cookie. */
export async function startSession(code: string): Promise<void> {
  const r = await api.post<{ csrf_token: string; expires_in: number }>("/account/session", { code });
  useAuth.getState().setCsrf(r.csrf_token);
  markOwner(r.expires_in); // the website shows "back to your panel"
}

export function goToSignIn(): void {
  if (leaving) return;
  leaving = true;
  clearOwnerMark();
  const { pathname, search } = window.location;
  const here = `${inPanel(pathname)}${search}`;
  const next = here === "/" ? "" : `?next=${encodeURIComponent(here)}`;
  window.location.replace(appUrl("owner", `/login${next}`));
}

/** Sign out here and on the website (one session), ending on the sign-in page. */
export function signOut(): void {
  leaving = true;
  clearOwnerMark();
  signOutSession("/account/logout");
  window.location.replace(appUrl("owner", "/login"));
}

/** /signout: the website's "Sign out" sends the owner here, because the session is this panel's API's. */
export function handleSignOutRoute(): boolean {
  if (inPanel(window.location.pathname) !== "/signout") return false;
  leaving = true;
  clearOwnerMark();
  api.get<{ csrf_token: string }>("/account/me")
    .then((me) => {
      useAuth.getState().setCsrf(me.csrf_token);
      signOutSession("/account/logout");
    })
    .catch(() => undefined) // already signed out
    .finally(() => window.location.replace(appUrl("website", "/")));
  return true;
}
