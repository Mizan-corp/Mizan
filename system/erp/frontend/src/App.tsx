import "@app/framework/settings/leaving"; // before the router: it has to hear Back first
import { moduleDefinitions } from "@app/framework/registry";
import { lazy, Suspense } from "react";
const DashboardPage = lazy(() => import("@app/platform/core/screens/DashboardPage"));
const CustomerMessagesPage = lazy(() => import("@app/platform/core/screens/CustomerMessagesPage"));
const ProductsPage = lazy(() => import("@app/activities/general/modules/inventory/screens/ProductsPage"));
const CustomersPage = lazy(() => import("@app/activities/general/modules/contacts/screens/CustomersPage"));
const SettingsFrame = lazy(() => import("@app/framework/settings/SettingsFrame"));
const CommunityEntityPage = lazy(() => import("@app/platform/community/screens/EntityPage"));
const SuppliersPage = lazy(() => import("@app/activities/general/modules/purchases/screens/SuppliersPage"));
const UsersPage = lazy(() => import("@app/platform/core/screens/UsersPage"));
const ActivityPage = lazy(() => import("@app/platform/core/screens/ActivityPage"));
const ReportsPage = lazy(() => import("@app/activities/general/modules/reporting/screens/ReportsPage"));
const ArchivePage = lazy(() => import("@app/activities/general/modules/documents/screens/ArchivePage"));
const OperationsPage = lazy(() => import("@app/activities/general/modules/operations/screens/OperationsPage"));
const ModulesPage = lazy(() => import("@app/platform/marketplace/screens/ModulesPage"));
const HelpdeskPage = lazy(() => import("@app/activities/general/modules/helpdesk/screens/HelpdeskPage"));
const EtaCodesPage = lazy(() => import("@app/integrations/eta_einvoice/screens/EtaCodesPage"));
const EtaSetupPage = lazy(() => import("@app/integrations/eta_einvoice/screens/EtaSetupPage"));
const TenantScopeLayout = lazy(() => import("@app/platform/core/screens/TenantScopeLayout"));



import { Link, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { PageSpinner } from "@app/components/PageSpinner";
import { ScreenBoundary } from "@app/components/ScreenBoundary";
import PricingPage from "@/features/billing/PricingPage";
import { Lock } from "lucide-react";
import { useAuth } from "@/stores/auth";

function WorkspaceHome() {
  const token = useAuth((s) => s.token);
  const user = useAuth((s) => s.user);
  const tenant = useAuth((s) => s.tenant);
  if (token && user) {
    const slug = tenant?.slug;
    if (slug && slug !== "undefined" && slug !== "null") {
      return <Navigate to={`/c/${slug}`} replace />;
    }
    return <Navigate to="/dashboard" replace />;
  }
  return <Navigate to={signInPath()} replace />;
}
import { useModulesStore } from "@app/stores/modules";
import { useRoleScreens } from "@app/lib/nav";
import { HOST_WORKSPACE, REMOVED_SCREENS, signInPath, useTenantNav } from "@app/lib/tenant";
import { appUrl } from "@/lib/urls";
import { Button } from "@/components/kit/button";
import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/kit/empty";
import SessionScopeLayout from "@app/platform/core/screens/SessionScopeLayout";
import LoginPage from "@app/platform/core/screens/LoginPage";
import { IS_ON_PREMISE } from "@app/lib/deployment";

function Page({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<PageSpinner />}>{children}</Suspense>;
}

export function Guard({ perm, module, off: Off, children }: { perm: string; module?: string; off?: React.ComponentType; children: React.ReactNode }) {
  const { token, user, can } = useAuth();
  const hasModule = useModulesStore((s) => s.hasModule);
  const modulesKnown = useModulesStore((s) => s.isLoaded);
  const { tenantTo } = useTenantNav();
  const roleScreens = useRoleScreens();
  const { pathname } = useLocation();

  if (!token || !user) return <Navigate to={tenantTo("/login")} replace />;
  if (module && !hasModule(module)) {
    // On a first sign-in the list is still on its way: wait for it before saying the module is off.
    if (!modulesKnown) return <PageSpinner />;
    if (Off) return <ScreenBoundary path={pathname}><Off /></ScreenBoundary>;
    return (
      <Empty className="mx-auto mt-16 max-w-md border border-dashed">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <Lock />
          </EmptyMedia>
          <EmptyTitle>الوحدة غير مفعّلة في منشأتك</EmptyTitle>
          <EmptyDescription>
            هذه الشاشة تتطلب تفعيل وحدة متخصصة لمجال عملك. يمكنك تفعيلها فوراً بنقرة واحدة من مركز الوحدات والتطبيقات.
          </EmptyDescription>
        </EmptyHeader>
        <EmptyContent>
          <Button nativeButton={false} render={<Link to={tenantTo("/modules")} />}>
            الانتقال إلى مركز الوحدات والتطبيقات
          </Button>
        </EmptyContent>
      </Empty>
    );
  }
  if (perm && !can(perm)) {
    const fallback = roleScreens.data?.screens[0] ? { to: roleScreens.data.home || roleScreens.data.screens[0].path, label: roleScreens.data.screens[0].label } : undefined;
    return (
      <Empty className="mx-auto mt-16 max-w-md border border-dashed">
        <EmptyHeader>
          <EmptyMedia variant="icon">
            <Lock />
          </EmptyMedia>
          <EmptyTitle>لا تملك صلاحية الوصول</EmptyTitle>
          <EmptyDescription>
            دورك الحالي لا يتضمن هذه الشاشة. تواصل مع مدير النظام لمنحك الصلاحية، أو انتقل إلى شاشة متاحة لك.
          </EmptyDescription>
        </EmptyHeader>
        {fallback && (
          <EmptyContent>
            <Button nativeButton={false} render={<Link to={tenantTo(fallback.to)} />}>
              الانتقال إلى {fallback.label}
            </Button>
          </EmptyContent>
        )}
      </Empty>
    );
  }
  return <ScreenBoundary path={pathname}>{children}</ScreenBoundary>;
}

/**
 * Reusable full suite of ERP modules, pages, and operational screens.
 * These are scoped inside the tenant root layout when a tenant prefix is present.
 */
function renderErpChildRoutes(includeIndex: boolean = true) {
  return (
    <>
      {includeIndex && <Route index element={<Guard perm=""><DashboardPage /></Guard>} />}
      <Route path="dashboard" element={<Guard perm=""><DashboardPage /></Guard>} />
      <Route path="products" element={<Guard perm="inventory"><ProductsPage /></Guard>} />
      <Route path="operations" element={<Guard perm="operations"><OperationsPage /></Guard>} />
      <Route path="customers" element={<Guard perm="customers"><CustomersPage /></Guard>} />
      <Route path="suppliers" element={<Guard perm="purchases|finance"><SuppliersPage /></Guard>} />
      <Route path="archive" element={<Guard perm="archive"><ArchivePage /></Guard>} />
      <Route path="reports" element={<Guard perm="reports"><ReportsPage /></Guard>} />
      <Route path="users" element={<Guard perm="users"><UsersPage /></Guard>} />
      <Route path="audit" element={<Guard perm="audit"><ActivityPage /></Guard>} />
      <Route path="customer-messages" element={<Guard perm=""><CustomerMessagesPage /></Guard>} />
      {/* The settings pages, as their owners declare them; each is open by its own permission. */}
      <Route path="settings/*" element={<Guard perm=""><SettingsFrame /></Guard>} />
      {/* The e-receipt's set-up, in no menu: the server answers 404 unless the workspace is in ETA_WORKSPACES. */}
      <Route path="eta" element={<Guard perm="settings"><EtaSetupPage /></Guard>} />
      <Route path="eta/codes" element={<Guard perm="settings"><EtaCodesPage /></Guard>} />
      {/* Community modules (ADR-007): their records, drawn from the entity they declare. */}
      <Route path="x/:module/:entity" element={<CommunityEntityPage />} />
      <Route path="modules" element={<Guard perm=""><ModulesPage /></Guard>} />
      <Route path="helpdesk" element={<Guard perm="helpdesk:view" module="helpdesk"><HelpdeskPage /></Guard>} />
      <Route path="pricing" element={<Guard perm=""><PricingPage /></Guard>} />
      <Route path="login" element={<LoginPage />} />
      {/* Routes the modules declare in their index.ts (migration step 2). */}
      {moduleDefinitions.flatMap((m) => m.routes ?? []).map((r) => (
        <Route key={r.path} path={r.path} element={<Guard perm={r.perm} module={r.module} off={r.off}><r.component /></Guard>} />
      ))}
    </>
  );
}

/** Cloud, no workspace in the address: owners sign in on the owner panel (ADR-008). */
function ToOwnerSignIn() {
  window.location.replace(appUrl("owner", `/login${window.location.search}`));
  return null;
}

export default function App() {
  if (HOST_WORKSPACE) {
    // The workspace's own address (<slug>.allmizan.live): every route is that workspace's.
    return (
      <Routes>
        <Route path="/c/:tenantSlug/*" element={<Navigate to="/" replace />} />
        <Route path="/" element={<Page><TenantScopeLayout /></Page>}>
          {renderErpChildRoutes()}
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    );
  }
  return (
    <Routes>
      {/* Cloud: owners sign in on the owner panel; employees use their workspace's page.
          On-premise there are no owner accounts: /login is the workspace's own sign-in. */}
      <Route path="/login" element={IS_ON_PREMISE ? <LoginPage /> : <ToOwnerSignIn />} />

      <Route path="/store" element={<Navigate to="/" replace />} />

      {/* Pattern 1: Canonical Tenant Root at /c/:tenantSlug/* */}
      <Route path="/c/:tenantSlug" element={<Page><TenantScopeLayout /></Page>}>
        {renderErpChildRoutes()}
      </Route>

      <Route path="/" element={<WorkspaceHome />} />

      {/* Direct top-level routes when authenticated without slug (e.g. desktop offline .exe, direct nav) */}
      <Route
        element={
          <Page>
            <Guard perm="">
              <SessionScopeLayout />
            </Guard>
          </Page>
        }
      >
        {renderErpChildRoutes(false)}
      </Route>

      {REMOVED_SCREENS.map((path) => (
        <Route key={path} path={`/${path}/*`} element={<Navigate to="/" replace />} />
      ))}

      {/* Pattern 2: Direct Tenant Company Root at /:tenantSlug/* (e.g. /monset-gym/pos) */}
      <Route path="/:tenantSlug" element={<Page><TenantScopeLayout /></Page>}>
        {renderErpChildRoutes()}
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
