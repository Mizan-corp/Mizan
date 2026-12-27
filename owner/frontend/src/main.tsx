import React from "react";
import ReactDOM from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter } from "react-router-dom";
import { Toaster } from "sonner";
import { handleSignOutRoute } from "@app/lib/session";
import App from "./App";
import "./owner.css";

// The website's sign-out comes through /signout, where the session ends.
const leaving = handleSignOutRoute();

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, staleTime: 20_000, refetchOnWindowFocus: true } },
});

if (!leaving) ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter basename={import.meta.env.BASE_URL}>
        <App />
        <Toaster position="bottom-left" dir="rtl" toastOptions={{ style: { fontFamily: "var(--font-owner)" } }} />
      </BrowserRouter>
    </QueryClientProvider>
  </React.StrictMode>,
);
