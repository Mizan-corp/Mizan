// Layout Studio in the owner panel: the owner's own workspace layout (/account/workspaces/{id}/layout).
import { api } from "@/lib/api";
import type { RoleLayout } from "./layoutEdit";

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
  workspace: { name: string; activity: string };
}

export const layoutApi = {
  roles: (ws: string) => api.get<RoleInfo[]>(`/account/workspaces/${ws}/layout/roles`),
  state: (ws: string, role: string) => api.get<LayoutState>(`/account/workspaces/${ws}/layout`, { role }),
  saveDraft: (ws: string, role: string, layout: Record<string, unknown>) =>
    api.put<LayoutState>(`/account/workspaces/${ws}/layout/draft?role=${encodeURIComponent(role)}`, { layout }),
  publish: (ws: string, role: string) =>
    api.post<LayoutState>(`/account/workspaces/${ws}/layout/publish?role=${encodeURIComponent(role)}`),
};
