import { lazy, Suspense, useEffect, useState } from "react";
import { Navigate, Route, Routes, useParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "@/lib/api";
import { useAuth, type User } from "@/stores/auth";
import Shell from "@app/Shell";
import SignIn, { type Session } from "@app/SignIn";
import { PageSkeleton } from "@app/ui";

const Overview = lazy(() => import("@app/pages/Overview"));
const Workspaces = lazy(() => import("@app/pages/Workspaces"));
const WorkspaceDetail = lazy(() => import("@app/pages/WorkspaceDetail"));
const Billing = lazy(() => import("@app/pages/Billing"));
const Owners = lazy(() => import("@app/pages/Owners"));
const Activity = lazy(() => import("@app/pages/Activity"));
const Marketplace = lazy(() => import("@app/pages/Marketplace"));
const Team = lazy(() => import("@app/pages/Team"));
const Account = lazy(() => import("@app/pages/Account"));
const System = lazy(() => import("@app/pages/System"));
const Website = lazy(() => import("@app/pages/Website"));

const isStaff = (u: User | null) => !!u && (u.is_superadmin || u.role === "superadmin");

export default function App() {
  const user = useAuth((s) => s.user);
  const queryClient = useQueryClient();

  // The session is a cookie the page cannot see (E1-12): ask the API whether there is one, and
  // for the session's CSRF token. A 401 is simply "not signed in".
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      const session = await api.get<Session>("/auth/me");
      useAuth.getState().setSession(session, session.csrf_token);
      return session;
    },
    retry: false,
    staleTime: Infinity,
  });

  const [notice, setNotice] = useState<string>();
  const denied = !!user && !isStaff(user);
  const ended = me.isError && !(me.error instanceof ApiError && me.error.status === 401);
  useEffect(() => {
    if (denied) {
      setNotice("This account no longer has access to the admin panel.");
      useAuth.getState().logout();
    } else if (ended) setNotice("Could not reach the server. Try again in a moment.");
  }, [denied, ended]);

  if (me.isPending) return null;
  if (denied || !user)
    return (
      <SignIn
        key={notice}
        notice={notice}
        onSignedIn={(session) => {
          useAuth.getState().setSession(session, session.csrf_token);
          queryClient.setQueryData(["me"], session);
        }}
      />
    );

  return (
    <Suspense fallback={<PageSkeleton />}>
      <Routes>
        <Route element={<Shell />}>
          <Route index element={<Overview />} />
          <Route path="workspaces" element={<Workspaces />} />
          <Route path="workspaces/:id" element={<WorkspaceDetail />} />
          <Route path="owners" element={<Owners />} />
          <Route path="billing" element={<Billing />} />
          <Route path="activity" element={<Activity />} />
          <Route path="marketplace" element={<Marketplace />} />
          <Route path="website" element={<Website />} />
          <Route path="team" element={<Team />} />
          <Route path="account" element={<Account />} />
          <Route path="system" element={<System />} />
        </Route>
        {/* Old Admoon addresses */}
        <Route path="admoon/tenants/:id" element={<LegacyTenant />} />
        <Route path="admoon/*" element={<Navigate to="/" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

function LegacyTenant() {
  const { id } = useParams();
  return <Navigate to={`/workspaces/${id}`} replace />;
}
