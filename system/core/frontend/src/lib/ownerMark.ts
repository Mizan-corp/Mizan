/**
 * "An owner signed in from this browser", for the website and the owner panel (one origin, ADR-008).
 *
 * The owner's session is an httpOnly cookie on the owner API (E1-12): no page can see it, so the
 * website can't tell a visitor from a signed-in owner without asking the API. Asking for every
 * visitor would send a request with cookies from pages that promise none (ADR-016). So a sign-in
 * leaves this mark, and the website asks only when it is there. It is a cookie rather than
 * localStorage because the local dev servers are different origins on one host. It opens nothing:
 * the API decides who is signed in.
 */
const NAME = "mizan_owner_here";

export function markOwner(seconds: number): void {
  const secure = window.location.protocol === "https:" ? "; Secure" : "";
  document.cookie = `${NAME}=1; Max-Age=${Math.max(0, Math.round(seconds))}; Path=/; SameSite=Lax${secure}`;
}

export function clearOwnerMark(): void {
  markOwner(0);
}

export function ownerMarked(): boolean {
  return typeof document !== "undefined" && document.cookie.split("; ").includes(`${NAME}=1`);
}
