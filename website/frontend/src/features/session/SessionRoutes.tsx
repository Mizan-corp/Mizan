import { useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { appUrl, safeInternalPath } from "@/lib/urls";
import { forgetOwner } from "@app/lib/ownerSession";

/**
 * /session: where the owner panel's sign-in used to pass its token through. Only a panel tab left
 * open from before the cookie session (E1-12) still comes here; its owner signs in again there.
 */
export function AdoptSession() {
  useEffect(() => {
    window.location.replace(appUrl("owner", safeInternalPath(new URLSearchParams(window.location.search).get("next"))));
  }, []);
  return null;
}

/** /signout: the same tabs' sign-out. `?to=login` ends on the panel's sign-in page. */
export function SignOut() {
  const navigate = useNavigate();
  useEffect(() => {
    forgetOwner();
    if (new URLSearchParams(window.location.search).get("to") === "login") {
      window.location.replace(appUrl("owner", "/login"));
    } else {
      navigate("/", { replace: true });
    }
  }, [navigate]);
  return null;
}

/** Sign out from the website: the owner panel ends the session and comes back to "/". */
export function signOutEverywhere(): void {
  forgetOwner();
  window.location.assign(appUrl("owner", "/signout"));
}
