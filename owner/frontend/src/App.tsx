import { lazy, Suspense, useEffect } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useMe } from "@app/lib/data";
import Shell from "@app/Shell";
import { goToSignIn } from "@app/lib/session";
import { PageSkeleton } from "@app/ui";

const Workspaces = lazy(() => import("@app/pages/Workspaces"));
const Workspace = lazy(() => import("@app/pages/Workspace"));
const Invoices = lazy(() => import("@app/pages/Invoices"));
const Account = lazy(() => import("@app/pages/Account"));
const Payment = lazy(() => import("@app/pages/Payment"));
const Login = lazy(() => import("@app/pages/Login"));
const EmailUndo = lazy(() => import("@app/pages/EmailUndo"));
const PaymentReturn = lazy(() => import("@app/pages/Payment").then((m) => ({ default: m.PaymentReturn })));
const LayoutStudio = lazy(() => import("@app/pages/layoutStudio/LayoutStudioPage"));

export default function App() {
  // Shown signed out: the sign-in page, and the undo link mailed to the old address when the
  // email is changed (whoever reads that mailbox may be signed out).
  const path = useLocation().pathname;
  if (path === "/login") {
    return <Suspense fallback={<PageSkeleton />}><Login /></Suspense>;
  }
  if (path === "/email-undo") {
    return <Suspense fallback={<PageSkeleton />}><EmailUndo /></Suspense>;
  }
  return <SignedIn />;
}

function SignedIn() {
  const token = useAuth((s) => s.token);
  const me = useMe(!!token);
  const expired = !!token && me.isError && me.error instanceof ApiError && me.error.status === 401;
  const signedOut = !token || expired;

  useEffect(() => {
    if (!signedOut) return;
    useAuth.getState().logout();
    goToSignIn();
  }, [signedOut]);

  if (signedOut || me.isPending) return null;

  return (
    <Suspense fallback={<PageSkeleton />}>
      <Routes>
        <Route path="workspaces/:id/layout" element={<LayoutStudio />} />
        <Route element={<Shell />}>
          <Route index element={<Workspaces />} />
          <Route path="workspaces/:id" element={<Workspace />} />
          <Route path="invoices" element={<Invoices />} />
          <Route path="account" element={<Account />} />
          <Route path="payment" element={<PaymentReturn />} />
          <Route path="payment/:ref" element={<Payment />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}
