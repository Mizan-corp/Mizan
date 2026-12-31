import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { ToastProvider } from "@/components/ui";
import { Toaster } from "@/components/kit/sonner";
import { api } from "@/lib/api";
import { takeHandedOffSession } from "@/lib/handoff";
import { installDocumentErrorHandler } from "@app/lib/documents";
import { hearEarlyScans } from "@app/lib/earlyScans";
import { keepAccessFresh } from "@app/lib/myAccess";
import { forgetOnUserChange, queryClient } from "@app/lib/queryClient";
import { useAuth, type User } from "@/stores/auth";
import "@/styles.css";
import "@/fonts-serif.css";

document.documentElement.classList.toggle(
  "dark",
  (localStorage.getItem("mizan.theme") ?? localStorage.getItem("vendora.theme") ?? "light") === "dark",
);

forgetOnUserChange();
keepAccessFresh();
hearEarlyScans();

if ("serviceWorker" in navigator && import.meta.env.PROD) {
  // From the app's base, not the page: workspace pages live under /c/<slug>/ (#115).
  const base = import.meta.env.BASE_URL;
  navigator.serviceWorker.register(`${base}sw.js`, { scope: base }).catch(() => {});
  // On a first visit the build's files load before the worker takes over, so it has none of them: ask
  // for them again through it, and the app opens without a connection from then on.
  const keepBuild = () => performance.getEntriesByType("resource").map((r) => r.name)
    .filter((u) => u.startsWith(`${window.location.origin}${base}assets/`)).forEach((u) => void fetch(u).catch(() => {}));
  if (!navigator.serviceWorker.controller) navigator.serviceWorker.addEventListener("controllerchange", keepBuild, { once: true });
}

/** Sign in with a session handed off by the website (onboarding) or admin (impersonation). */
async function adoptHandedOffSession(): Promise<void> {
  const token = takeHandedOffSession();
  if (!token) return;
  const auth = useAuth.getState();
  auth.logout();
  auth.setToken(token);
  try {
    const [user] = await Promise.all([
      api.get<User>("/auth/me"),
      // The cookie a password sign-in leaves: pictures and links carry no token. Without it the app still opens.
      api.post("/auth/session").catch(() => undefined),
    ]);
    auth.setUser(user);
  } catch {
    auth.logout();
  }
}

installDocumentErrorHandler();

void adoptHandedOffSession().finally(() => {
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      <ErrorBoundary>
        <QueryClientProvider client={queryClient}>
          <BrowserRouter basename={import.meta.env.BASE_URL}>
            <ToastProvider>
              <App />
              <Toaster position="top-center" dir="rtl" />
            </ToastProvider>
          </BrowserRouter>
        </QueryClientProvider>
      </ErrorBoundary>
    </React.StrictMode>,
  );
});
