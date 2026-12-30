import { lazy } from "react";

/** A screen that moved: its old address opens the new one, and `parts` says where a part of it went ("#themes").
 * Loaded when it's opened, like any screen. */
export const movedTo = (to: string, parts: Record<string, string> = {}) => lazy(async () => {
  const [{ Navigate, useLocation }, { useTenantNav }] = await Promise.all([import("react-router-dom"), import("@app/lib/tenant")]);
  return { default: function Moved() { return <Navigate to={useTenantNav().tenantTo(parts[useLocation().hash] ?? to)} replace />; } };
});
