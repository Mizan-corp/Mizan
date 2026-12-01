/** Icon names come from the backend (a lucide name per screen/widget); unknown ones render a circle. */
import {
  Archive, ArrowLeftRight, Bed, Blocks, BookOpen, Boxes, Briefcase, Building, Building2, Calendar, CalendarCheck, ChartColumn,
  ChefHat, Clock, Compass, Contact, Dumbbell, Factory, Flame, FlaskConical, Globe, GraduationCap,
  HardHat, Headset, HeartPulse, Hotel, Landmark, LayoutDashboard, LayoutGrid, Microscope, Package, Palette, Pill,
  ListTree, Printer, Receipt, Scale, Scissors, Settings, Shield, ShieldCheck, ShoppingCart, Stethoscope, Store,
  Ticket, Tractor, TriangleAlert, Truck, UserCog, Users, Utensils, Wallet, Warehouse, Wrench, Zap, Circle,
  type LucideIcon,
} from "lucide-react";

export const ICONS: Record<string, LucideIcon> = {
  Archive, ArrowLeftRight, Bed, Blocks, BookOpen, Boxes, Briefcase, Building, Building2, Calendar, CalendarCheck, ChartColumn,
  BarChart3: ChartColumn, ChefHat, Clock, Compass, Contact, Dumbbell, Factory, Flame, FlaskConical, Globe,
  GraduationCap, HardHat, Headset, HeartPulse, Hotel, Landmark, LayoutDashboard, LayoutGrid, ListTree, Microscope, Package,
  Palette, Pill, Printer, Receipt, Scale, Scissors, Settings, Shield, ShieldCheck, ShoppingCart,
  Stethoscope, Store, Ticket, Tractor, TriangleAlert, Truck, UserCog, Users, Utensils, Wallet, Warehouse, Wrench, Zap,
};

export function iconFor(name: string | null | undefined): LucideIcon {
  return (name && ICONS[name]) || Circle;
}
