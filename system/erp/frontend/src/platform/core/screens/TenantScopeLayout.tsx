import { useEffect, useState } from "react";
import { useLocation, useNavigate, useParams, Navigate } from "react-router-dom";
import { api, ApiError, isUnreachable } from "@/lib/api";
import { storedTenant, useAuth, type TenantInfo } from "@/stores/auth";
import { noteConnection } from "@app/lib/connection";
import { leaveFor } from "@app/lib/movedAddress";
import { useModulesStore } from "@app/stores/modules";
import Shell from "@app/components/AppShell";
import LoginPage from "@app/platform/core/screens/LoginPage";
import { AlertCircle } from "lucide-react";
import { Button } from "@/components/kit/button";
import { HOST_WORKSPACE, RESERVED_ROOT_PATHS } from "@app/lib/tenant";
import { appUrl } from "@/lib/urls";

/** The workspace at this address; with no connection, the one this device was last open on, so a till
 * reopens and goes on selling. */
async function resolveWorkspace(slug: string): Promise<TenantInfo & { active_modules?: string[]; moved?: boolean }> {
  try {
    return await api.get(`/tenants/resolve/${slug}`, undefined, { timeoutMs: 10_000 });
  } catch (e) {
    const last = isUnreachable(e) ? storedTenant() : null;
    if (last?.slug !== slug) throw e;
    noteConnection(false);
    return last;
  }
}

export default function TenantScopeLayout() {
  const params = useParams<{ tenantSlug: string }>();
  // On a workspace's own address the slug comes from the host (ADR-008).
  const tenantSlug = HOST_WORKSPACE ?? params.tenantSlug;
  const navigate = useNavigate();
  const location = useLocation();
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const token = useAuth((s) => s.token);
  const user = useAuth((s) => s.user);
  const tenant = useAuth((s) => s.tenant);
  const setTenant = useAuth((s) => s.setTenant);

  // After /c/ the name is always a shop's, even one named like a page ("gym", "sales"). Without it, a page's own
  // word is nobody's shop, and what has no page of its own goes home.
  if (!HOST_WORKSPACE && tenantSlug && !location.pathname.startsWith("/c/") && RESERVED_ROOT_PATHS.has(tenantSlug.toLowerCase())) {
    return <Navigate to="/" replace />;
  }

  // If slug is missing or literal 'undefined'/'null', redirect to home
  if (!tenantSlug || tenantSlug === "undefined" || tenantSlug === "null") {
    return <Navigate to="/" replace />;
  }

  useEffect(() => {
    if (!tenantSlug || tenantSlug === "undefined" || tenantSlug === "null") {
      setLoading(false);
      return;
    }

    // If current tenant in memory already matches the slug, skip re-fetching
    if (tenant?.slug === tenantSlug) {
      setLoading(false);
      return;
    }

    let isMounted = true;
    let left = false;
    async function resolveTenant() {
      try {
        setLoading(true);
        setError(null);
        const resolved = await resolveWorkspace(tenantSlug!);
        if (!isMounted) return;
        if (resolved.moved) { // an address the shop had before
          if (!HOST_WORKSPACE) {
            navigate(location.pathname.replace(`/${tenantSlug}`, `/${resolved.slug}`) + location.search + location.hash, { replace: true });
          } else if (await leaveFor(resolved.slug!)) {
            left = true;
            return;
          } else {
            resolved.slug = tenantSlug; // it stays: on this device it is still the shop of this address
          }
        }

        setTenant(resolved); // applies the workspace's theme too (ADR-010 D3)
        if (resolved.active_modules && Array.isArray(resolved.active_modules)) {
          const currentMods = useModulesStore.getState().activeModules;
          const merged = Array.from(new Set([...currentMods, ...resolved.active_modules]));
          localStorage.setItem("mizan.active_modules", JSON.stringify(merged));
          useModulesStore.setState({ activeModules: merged });
        }
      } catch (err) {
        if (!isMounted) return;
        setError(
          err instanceof ApiError && err.status === 404
            ? `المنشأة ذات الرابط "${tenantSlug}" غير مسجلة في منصة ميزان ERP.`
            : "تعذر التحقق من بيانات المنشأة — حاول مجدداً"
        );
      } finally {
        if (isMounted && !left) setLoading(false);
      }
    }

    resolveTenant();
    return () => {
      isMounted = false;
    };
  }, [tenantSlug, tenant?.slug, setTenant]);

  if (loading) {
    return (
      <div className="grid min-h-screen place-items-center bg-background text-foreground p-4">
        <div className="text-center space-y-3">
          <span className="inline-block size-8 animate-spin rounded-full border-2 border-primary border-t-transparent" />
          <p className="text-xs text-muted-foreground font-medium">
            جارٍ تجهيز مساحة عمل المنشأة <span className="font-bold text-foreground">/{tenantSlug}</span>...
          </p>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="grid min-h-screen place-items-center bg-background text-foreground p-4">
        <div className="w-full max-w-md rounded-2xl border border-border bg-card p-8 text-center shadow-sm space-y-4">
          <div className="mx-auto grid size-12 place-items-center rounded-xl bg-destructive/10 text-destructive-ink">
            <AlertCircle className="size-6" />
          </div>
          <h1 className="text-base font-bold text-foreground">تعذر العثور على المنشأة</h1>
          <p className="text-xs text-muted-foreground leading-relaxed">{error}</p>
          <div className="pt-2 flex items-center justify-center gap-2">
            <Button variant="outline" size="sm" onClick={() => window.location.assign(appUrl("website", "/"))}>
              الرئيسية
            </Button>
            <Button size="sm" className="font-bold" onClick={() => window.location.assign(appUrl("website", "/signup"))}>
              تأسيس منشأة جديدة
            </Button>
          </div>
        </div>
      </div>
    );
  }

  // Check if current user is logged in AND belongs to this tenant
  const userTenantId = user?.tenant_id || (user as unknown as { tenant?: { id?: string } })?.tenant?.id;
  const isTenantAuthenticated = Boolean(
    token && user && (!tenant?.id || userTenantId === tenant.id)
  );

  // If not authenticated for this tenant, show the customized LoginPage
  if (!isTenantAuthenticated) {
    return <LoginPage tenant={tenant} tenantSlug={tenantSlug} />;
  }

  // Authenticated: Shell acts as the layout container with its <Outlet />
  return <Shell />;
}
