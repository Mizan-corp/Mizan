/**
 * Menus come from the backend (ADR-006 phase 5): modules declare their screens, the activity
 * arranges them, and each role can have its own home, menu and dashboard (the builder edits it).
 * /settings/screens returns what the role the user acts as may see; this file only maps icon
 * names to components.
 */
import { useQuery } from "@tanstack/react-query";
import {
  Archive, ArrowDownToLine, ArrowLeftRight, Bed, Bell, Blocks, BookOpen, Boxes, Briefcase, Building, Building2, Calendar, CalendarCheck, ChartColumn,
  ChefHat, ClipboardList, Clock, Code, Compass, Contact, CreditCard, Dumbbell, Factory, Flame, FlaskConical, Globe, GraduationCap,
  HardHat, Headset, HeartPulse, History, Hotel, Landmark, LayoutDashboard, LayoutGrid, MessageCircle, Microscope, Monitor, Package, Palette, Pill,
  ListChecks, ListPlus, ListTree, Printer, Receipt, Scale, Scissors, Settings, Shield, ShieldCheck, ShoppingCart, Stethoscope, Store,
  Ticket, Tractor, Truck, UserCog, Users, Utensils, Wallet, Warehouse, Wifi, Wrench, Zap, Circle,
  type LucideIcon,
} from "lucide-react";
import { REMEMBERED, remembered } from "@app/lib/connection";
import { useAuth } from "@/stores/auth";

export const ICONS: Record<string, LucideIcon> = {
  Archive, ArrowDownToLine, ArrowLeftRight, Bed, Bell, Blocks, BookOpen, Boxes, Briefcase, Building, Building2, Calendar, CalendarCheck, ChartColumn,
  BarChart3: ChartColumn, ChefHat, ClipboardList, Clock, Code, Compass, Contact, CreditCard, Dumbbell, Factory, Flame, FlaskConical, Globe,
  GraduationCap, HardHat, Headset, HeartPulse, History, Hotel, Landmark, LayoutDashboard, LayoutGrid, ListChecks, ListPlus, ListTree, MessageCircle, Microscope, Monitor, Package,
  Palette, Pill, Printer, Receipt, Scale, Scissors, Settings, Shield, ShieldCheck, ShoppingCart,
  Stethoscope, Store, Ticket, Tractor, Truck, UserCog, Users, Utensils, UtensilsCrossed: Utensils, Wallet, Warehouse, Wifi, Wrench, Zap,
};

export function iconFor(name: string | null | undefined): LucideIcon {
  return (name && ICONS[name]) || Circle;
}

/** `label_en`: the English declared beside the label (E1-06b); null when nobody wrote one. */
export interface ScreenItem { id: string; path: string; label: string; label_en?: string | null; icon: string | null; module?: string }
export interface MenuGroup { id: string; label: string; label_en?: string | null; items: ScreenItem[] }

/** A menu entry's name in the ERP's language: its English when it has one, else its label. */
export function menuLabel(entry: { label: string; label_en?: string | null }, locale: string): string {
  return (locale === "en" && entry.label_en) || entry.label;
}
export interface DashboardWidget { id: string; label: string; size: "s" | "m" | "l" | null; module: string }
export interface RoleScreens {
  home: string;
  menu: MenuGroup[];
  dashboard: DashboardWidget[];
  screens: ScreenItem[];
  custom: boolean;
  /** The activity's default shell (navigation placement); null/absent = classic. A saved personal choice wins. */
  shell?: "sidebar" | "rail" | "topnav" | null;
  /** The modules' features that are on: true, or the person's branches where one that is per branch is. */
  features?: Record<string, true | string[]>;
}

/** The acting role's home, menu, dashboard and available screens. */
export function useRoleScreens() {
  const roleId = useAuth((s) => s.user?.acting_role?.id ?? "none");
  return useQuery({
    queryKey: ["role-screens", roleId],
    queryFn: () => remembered<RoleScreens>("/settings/screens"),
    staleTime: 5 * 60_000,
    ...REMEMBERED,
  });
}

/** Whether a feature of a module is on ("hr.attendance"), for a button or a tab of a page that stays; a screen that is
 * part of one isn't in the menu at all. One that is per branch: in `branch`, or in any of the person's without it. */
export function useFeature(name: string, branch?: string | null): boolean {
  const on = useRoleScreens().data?.features?.[name];
  return Array.isArray(on) ? (branch ? on.includes(branch) : on.length > 0) : on === true;
}
