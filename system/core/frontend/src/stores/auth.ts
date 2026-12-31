import { applyTheme, type ThemePack } from "@/lib/theme";
import { create } from "zustand";

export type Role = "admin" | "manager" | "cashier" | "storekeeper" | "accountant" | "superadmin";

export interface User {
  id: string;
  username: string;
  full_name: string;
  role: Role;
  permissions: string[];
  is_manager: boolean;
  /** They reach every branch, and what is the whole company's; the rest work in the branches they are put in. */
  all_branches?: boolean;
  /** The server's mark of the above, as this session last heard it (onAccess in lib/api). */
  access?: string;
  /** The workspace owner's own user: the app offers the owner panel (#76). */
  is_owner?: boolean;
  tenant_id?: string | null;
  default_warehouse_id: string | null;
  /** The role the user acts as now; `permissions` are this role's (ADR-006 phase 3). */
  acting_role?: RoleRef | null;
  /** Every role assigned to the user; they switch between them (#94). */
  roles?: RoleRef[];
}

export interface RoleRef {
  id: string;
  code: string;
  name: string;
  /** The role's English name; null when it has none (a role the owner named), shown as `name`. */
  name_en?: string | null;
}

export interface LoginConfig {
  company_name?: string;
  /** The business name as the owner wrote it in Arabic; empty when unset. */
  company_name_ar?: string;
  /** The business name as the owner wrote it in English; empty when unset. */
  company_name_en?: string;
  logo_url?: string;
  login_title?: string;
  login_subtitle?: string;
  cover_url?: string;
  support_contact?: string;
  primary_color?: string;
  show_powered_by?: boolean;
  /** Which look of the sign-in page the owner chose (the ERP's components/signin/looks.ts). */
  look?: string;
}

export interface TenantInfo {
  id: string;
  name: string;
  logo_url?: string;
  slug?: string | null;
  custom_domain?: string | null;
  sector: string;
  business_type?: string;
  primary_route?: string | null;
  scale: string;
  palette: { name?: string; hue?: number };
  /** The workspace's theme pack (ADR-010 D3), applied with lib/theme. */
  theme?: ThemePack;
  features: string[];
  active_modules?: string[];
  plan: string;
  trial_ends_at: string | null;
  /** End of the paid period: read-only after it (#66). */
  paid_until?: string | null;
  deployment_mode?: string;
  tech_stack?: Record<string, unknown>;
  limits?: Record<string, unknown>;
  login_config?: LoginConfig;
}

interface AuthState {
  token: string | null;
  user: User | null;
  tenant: TenantInfo | null;
  /** The CSRF token of a panel's cookie session (COOKIE_SESSION), held in memory only. */
  csrf: string | null;
  /** A cookie session's user and CSRF token, from the sign-in answer or GET /auth/me. */
  setSession: (user: User, csrf: string) => void;
  /** The same for the owner panel, whose profile is not an ERP user. */
  setCsrf: (csrf: string) => void;
  setTenant: (t: TenantInfo | null) => void;
  login: (token: string, user: User) => void;
  setToken: (token: string) => void;
  setUser: (user: User) => void;
  logout: () => void;
  can: (perm: string) => boolean;
}

// Per app: on one domain (ADR-008) the website, owner and admin panels share browser storage.
// The ERP keeps the original key, so its users stay signed in.
const APP = (import.meta.env.VITE_APP_KIND as string | undefined) ?? "system";
const KEY = APP === "system" ? "mizan.session" : `mizan.session.${APP}`;
const LEGACY_KEY = APP === "system" ? "vendora.session" : KEY;
// The admin and owner panels' sessions are httpOnly cookies on their APIs (E1-12): the page keeps
// no token at all, so nothing of it is in localStorage for a script on this shared origin to read.
export const COOKIE_SESSION = APP === "admin" || APP === "owner";
const TENANT_KEY = "mizan.tenant";
const LEGACY_TENANT_KEY = "vendora.tenant";
// Kept after sign-out, so a signed-out employee is sent back to their workspace's sign-in page
// rather than the owners' /login (#78).
const LAST_WORKSPACE_KEY = "mizan.last_workspace";

export function lastWorkspaceSlug(): string | null {
  try {
    return localStorage.getItem(LAST_WORKSPACE_KEY);
  } catch {
    return null;
  }
}

/** The workspace this device was last open on, for opening it again without a connection. */
export function storedTenant(): TenantInfo | null {
  try {
    return JSON.parse(localStorage.getItem(TENANT_KEY) ?? "null") as TenantInfo | null;
  } catch {
    return null;
  }
}

function persist(token: string | null, user: User | null, tenant: TenantInfo | null) {
  if (COOKIE_SESSION) return;
  if (token) {
    localStorage.setItem(KEY, JSON.stringify({ token, user, tenant }));
  } else {
    localStorage.removeItem(KEY);
    localStorage.removeItem(LEGACY_KEY);
  }
}

/** Apply the tenant's chosen brand hue to the document (onboarding wizard option). */
export function applyBrandHue(hue?: number) {
  if (hue && Number.isFinite(hue)) {
    document.documentElement.style.setProperty("--brand-hue", String(Math.round(hue)));
  }
}

function load(): { token: string | null; user: User | null } {
  if (COOKIE_SESSION) {
    // A token an earlier version kept here: drop it (its holder signs in once more).
    try {
      localStorage.removeItem(KEY);
    } catch {
      /* storage unavailable */
    }
    return { token: null, user: null };
  }
  try {
    const raw = localStorage.getItem(KEY) ?? localStorage.getItem(LEGACY_KEY);
    if (raw) return JSON.parse(raw);
  } catch {
    /* corrupted session — start fresh */
  }
  return { token: null, user: null };
}

// The last workspace's theme straight away, before it's resolved again (no flash of the default).
try {
  const stored = JSON.parse(localStorage.getItem(TENANT_KEY) ?? "null") as TenantInfo | null;
  if (stored?.theme) applyTheme(stored.theme);
} catch {
  /* nothing stored */
}

export const useAuth = create<AuthState>((set, get) => ({
  ...load(),
  tenant: null,
  csrf: null,
  setSession: (user, csrf) => set({ user, csrf }),
  setCsrf: (csrf) => set({ csrf }),
  setTenant: (tenant) => {
    set({ tenant });
    applyBrandHue(tenant?.palette?.hue);
    applyTheme(tenant?.theme);
    if (tenant) {
      localStorage.setItem(TENANT_KEY, JSON.stringify(tenant));
      if (tenant.slug && tenant.slug !== "undefined" && tenant.slug !== "null") {
        localStorage.setItem(LAST_WORKSPACE_KEY, tenant.slug);
      }
    } else {
      localStorage.removeItem(TENANT_KEY);
      localStorage.removeItem(LEGACY_TENANT_KEY);
    }
  },
  login: (token, user) => {
    persist(token, user, get().tenant);
    set({ token, user });
  },
  setToken: (token) => {
    persist(token, get().user, get().tenant);
    set({ token });
  },
  setUser: (user) => {
    const token = get().token;
    if (token) localStorage.setItem(KEY, JSON.stringify({ token, user }));
    set({ user });
  },
  logout: () => {
    localStorage.removeItem(KEY);
    localStorage.removeItem(LEGACY_KEY);
    localStorage.removeItem(TENANT_KEY);
    localStorage.removeItem(LEGACY_TENANT_KEY);
    set({ token: null, user: null, tenant: null, csrf: null });
  },
  /** Permissions decide, never role names. "a|b" means either one. */
  // The acting role's permissions only: no "*", no bypass for any role (#94).
  can: (perm) => {
    const u = get().user;
    if (!u) return false;
    if (!perm) return true;
    const perms = Array.isArray(u.permissions) ? u.permissions : [];
    return perm.split("|").some((p) => perms.includes(p));
  },
}));
