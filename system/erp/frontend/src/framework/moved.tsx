import { lazy } from "react";

/** A screen that moved: its old address opens the new one. Loaded when it's opened, like any screen. */
export const movedTo = (to: string) => lazy(async () => {
  const [{ Navigate }, { useTenantNav }] = await Promise.all([import("react-router-dom"), import("@app/lib/tenant")]);
  return { default: function Moved() { return <Navigate to={useTenantNav().tenantTo(to)} replace />; } };
});
