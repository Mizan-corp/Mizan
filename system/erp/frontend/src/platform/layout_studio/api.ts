// Layout Studio: this module's API calls (/settings/layout-studio, superadmin only).
import { api } from "@/lib/api";
import type { RoleLayout } from "./layoutEdit";

export interface ActivityInfo { id: string; label: string; family: string; roles: string[] }
export interface RoleInfo { code: string; label: string }
export interface LibraryScreen { id: string; label?: string; icon?: string; module: string }
export interface LibraryWidget { id: string; label?: string; icon?: string; module: string; size?: "s" | "m" | "l" }

export interface LayoutState {
  defaults: RoleLayout;
  draft: RoleLayout | null;
  published: RoleLayout | null;
  effective: RoleLayout;
  preview: RoleLayout;
  library: { screens: LibraryScreen[]; widgets: LibraryWidget[] };
}

const BASE = "/settings/layout-studio";

export const layoutStudioApi = {
  activities: () => api.get<ActivityInfo[]>(`${BASE}/activities`),
  roles: () => api.get<RoleInfo[]>(`${BASE}/roles`),
  layout: (activity: string, role: string) =>
    api.get<LayoutState>(`${BASE}/activities/${encodeURIComponent(activity)}/layout`, { role }),
  saveDraft: (activity: string, role: string, layout: Record<string, unknown>) =>
    api.put<LayoutState>(`${BASE}/activities/${encodeURIComponent(activity)}/draft?role=${encodeURIComponent(role)}`, { layout }),
  publish: (activity: string, role: string) =>
    api.post<LayoutState>(`${BASE}/activities/${encodeURIComponent(activity)}/publish?role=${encodeURIComponent(role)}`),
  reset: (activity: string, role: string) =>
    api.post<LayoutState>(`${BASE}/activities/${encodeURIComponent(activity)}/reset?role=${encodeURIComponent(role)}`),
};
