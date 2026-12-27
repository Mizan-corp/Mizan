import { useEffect } from "react";
import { api } from "@/lib/api";
import { useAuth, type TenantInfo } from "@/stores/auth";
import Shell from "@app/components/AppShell";

/**
 * The shell of the screens whose address doesn't name the workspace (/dashboard, /products): how an
 * on-site install opens. A reload keeps the session but not its workspace, and no address says which
 * one it is, as TenantScopeLayout reads elsewhere; so the server says whose session this is.
 */
export default function SessionScopeLayout() {
  const known = useAuth((s) => Boolean(s.tenant));
  const token = useAuth((s) => s.token);
  const setTenant = useAuth((s) => s.setTenant);

  useEffect(() => {
    if (known || !token) return;
    let isMounted = true;
    api.get<{ tenant?: TenantInfo | null }>("/auth/me")
      .then((me) => {
        if (isMounted && me.tenant && !useAuth.getState().tenant) setTenant(me.tenant);
      })
      .catch(() => {
        /* no answer: the screens still work, under the generic name */
      });
    return () => {
      isMounted = false;
    };
  }, [known, token, setTenant]);

  return <Shell />;
}
