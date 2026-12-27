import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  Boxes,
  ChefHat,
  Clock,
  GraduationCap,
  Plus,
  Receipt,
  Search,
  ShoppingCart,
  Users,
  UtensilsCrossed,
  Calendar,
} from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import { useModulesStore } from "@app/stores/modules";
import { iconFor, menuLabel, useRoleScreens } from "@app/lib/nav";
import { useErpText } from "@app/lib/erpStrings";
import { moneyEGP } from "@/lib/format";
import "./shellStrings";
import { Dialog, DialogContent, DialogTitle } from "@/components/kit/dialog";
import { Kbd } from "@/components/kit/kbd";
import { sound } from "@/lib/sound";

/* ── Ctrl+K global hotkey ─────────────────────────────────────── */
export function useHotkeySearch(open: () => void) {
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        sound.click();
        open();
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);
}

/* ── Trial banner — routes to pricing (the SaaS conversion loop) ── */
/** Where the workspace stands: trial days, a paid period about to end, or read-only (#66). */
export function TrialBanner() {
  const { tenant } = useAuth();
  const { t, tf } = useErpText();
  if (!tenant) return null;
  const end = tenant.plan === "trial" ? tenant.trial_ends_at : tenant.paid_until;
  if (!end) return null;
  const ms = new Date(end).getTime() - Date.now();
  const days = Math.max(0, Math.ceil(ms / 86_400_000));
  const isTrial = tenant.plan === "trial";

  if (ms <= 0) {
    return (
      <div role="status" className="no-print flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-destructive/30 bg-destructive/15 px-4 py-2.5 text-sm text-destructive-ink font-medium">
        <span className="font-bold flex items-center gap-1.5">
          <span aria-hidden>⚠️</span>
          <span>
            {tf(isTrial ? "انتهت الفترة التجريبية لمساحة العمل «{name}» — وضع القراءة فقط"
              : "انتهت فترة الاشتراك لمساحة العمل «{name}» — وضع القراءة فقط", { name: tenant.name })}
          </span>
        </span>
        <span className="text-xs text-muted-foreground">
          {t(isTrial ? "بياناتك محفوظة ويمكن عرضها وتصديرها، لكن لا يمكن إضافة أو تعديل شيء حتى الاشتراك من لوحة المالك."
            : "بياناتك محفوظة ويمكن عرضها وتصديرها، لكن لا يمكن إضافة أو تعديل شيء حتى التجديد من لوحة المالك.")}
        </span>
        <Link to="/pricing" className="inline-flex items-center gap-1 font-bold text-primary underline hover:opacity-90">
          {t(isTrial ? "اختر باقتك" : "جدّد الاشتراك")}
          <ArrowLeft className="size-4 ltr:rotate-180" aria-hidden />
        </Link>
      </div>
    );
  }

  if (!isTrial) {
    if (days > 7) return null;
    return (
      <div role="status" className="no-print flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-warning/30 bg-warning/10 px-4 py-2 text-sm">
        <span>
          <strong className="font-bold">{t("ينتهي الاشتراك")}</strong> {tf("خلال {days} يوم — بعدها تصبح «{name}» للقراءة فقط", { days, name: tenant.name })}
        </span>
        <Link to="/pricing" className="inline-flex items-center gap-1 font-bold text-primary hover:underline">
          {t("جدّد الآن")}
          <ArrowLeft className="size-4 ltr:rotate-180" aria-hidden />
        </Link>
      </div>
    );
  }

  return (
    <div className="no-print flex flex-wrap items-center justify-center gap-x-3 gap-y-1 border-b border-primary/20 bg-primary/10 px-4 py-2 text-sm">
      <span>
        <strong className="font-bold">{t("تجربة مجانية")}</strong> — {tf("باقي {days} يوم على «{name}»", { days, name: tenant.name })}
      </span>
      <Link to="/pricing" className="inline-flex items-center gap-1 font-bold text-primary hover:underline">
        {t("فعّل خطتك الآن")}
        <ArrowLeft className="size-4 ltr:rotate-180" aria-hidden />
      </Link>
    </div>
  );
}

interface SearchProduct {
  id: string;
  name: string;
  code: string | null;
  barcode: string | null;
  retail_price: string;
}

interface SearchCustomer {
  id: string;
  name: string;
  balance: string;
}

interface PaletteAction {
  id: string;
  label: string;
  hint?: string;
  kbd?: string;
  group: "action" | "nav" | "product" | "customer" | "student" | "table";
  icon: React.ReactNode;
  run: () => void;
}

/* ── Precision Raycast/Linear Command Palette ──────────────────── */
export function CommandPalette({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { can } = useAuth();
  const { hasModule, activeModules } = useModulesStore();
  const nav = useNavigate();
  const { locale, t, tf } = useErpText();
  const [q, setQ] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  // Live queries when user searches 2+ chars
  const trimmed = q.trim();
  const shouldSearchLive = trimmed.length >= 2;

  const { data: searchProducts } = useQuery({
    queryKey: ["cmd-products", trimmed],
    queryFn: () => api.get<{ items: SearchProduct[] }>("/products", { search: trimmed, page_size: 5 }),
    // The roles that read the catalogue (inventory's READ_PERMISSIONS).
    enabled: open && shouldSearchLive && can("inventory|purchases|operations|pos|sales|quotations|reports"),
    staleTime: 10_000,
  });

  const { data: searchCustomers } = useQuery({
    queryKey: ["cmd-customers", trimmed],
    queryFn: () => api.get<SearchCustomer[]>("/customers", { search: trimmed }),
    enabled: open && shouldSearchLive,
    staleTime: 10_000,
  });

  const { data: searchStudents } = useQuery({
    queryKey: ["cmd-students"],
    queryFn: () => api.get<any[]>("/modules/school/students"),
    enabled: open && shouldSearchLive && hasModule("school"),
    staleTime: 30_000,
  });

  const { data: searchTables } = useQuery({
    queryKey: ["cmd-tables"],
    queryFn: () => api.get<any[]>("/modules/restaurant/tables"),
    enabled: open && shouldSearchLive && hasModule("restaurant"),
    staleTime: 30_000,
  });

  const roleScreens = useRoleScreens().data?.screens;
  // Static actions and navigation
  const staticItems = useMemo<PaletteAction[]>(() => {
    // The clinic's actions where the clinic is installed; the shop's where it isn't, or where the
    // till is installed beside it.
    const clinic = hasModule("healthcare_clinic");
    const clinicActions: PaletteAction[] = [
      {
        id: "act-new-clinic-appt",
        label: t("حجز موعد كشف جديد"),
        hint: t("العيادات والمواعيد"),
        kbd: "F2",
        group: "action",
        icon: <Calendar className="size-4 text-teal-400" />,
        run: () => nav("/clinic?tab=appointments"),
      },
      {
        id: "act-new-clinic-patient",
        label: t("فتح ملف مريض جديد (EMR)"),
        hint: t("سجل المرضى"),
        kbd: "N",
        group: "action",
        icon: <Users className="size-4 text-teal-400" />,
        run: () => nav("/clinic?tab=patients"),
      },
      {
        id: "act-new-clinic-shift",
        label: t("نوبتجيات الكادر الطبي"),
        hint: t("مناوبات الأطباء والتمريض"),
        kbd: "S",
        group: "action",
        icon: <Clock className="size-4 text-amber-500" />,
        run: () => nav("/shifts"),
      },
    ];
    const shopActions: PaletteAction[] = [
      {
        id: "act-new-sale",
        label: t("فاتورة بيع جديدة"),
        hint: t("نقطة البيع السريعة"),
        kbd: "F2",
        group: "action",
        icon: <ShoppingCart className="size-4 text-primary" />,
        run: () => nav("/pos"),
      },
      {
        id: "act-new-product",
        label: t("إضافة صنف جديد"),
        hint: t("الكتالوج"),
        kbd: "N",
        group: "action",
        icon: <Plus className="size-4 text-emerald-500" />,
        run: () => nav("/products"),
      },
      {
        id: "act-new-shift",
        label: t("إدارة وردية الصندوق"),
        hint: t("الورديات والخزائن"),
        kbd: "S",
        group: "action",
        icon: <Clock className="size-4 text-amber-500" />,
        run: () => nav("/shifts"),
      },
      {
        id: "act-sales-log",
        label: t("سجل الفواتير والمردودات"),
        hint: t("المبيعات"),
        kbd: "V",
        group: "action",
        icon: <Receipt className="size-4 text-blue-500" />,
        run: () => nav("/sales"),
      },
    ];
    const list: PaletteAction[] = [...(clinic ? clinicActions : []), ...(!clinic || hasModule("pos") ? shopActions : [])];

    if (hasModule("restaurant")) {
      list.push({
        id: "act-dining-tables",
        label: t("إدارة طاولات الصالة والضيافة"),
        hint: t("المطاعم والكافيهات"),
        group: "action",
        icon: <UtensilsCrossed className="size-4 text-amber-500" />,
        run: () => nav("/restaurant/tables"),
      });
      list.push({
        id: "act-kds-kitchen",
        label: t("شاشة تحضير المطبخ (KDS)"),
        hint: t("المطاعم والكافيهات"),
        group: "action",
        icon: <ChefHat className="size-4 text-amber-500" />,
        run: () => nav("/restaurant/kitchen"),
      });
    }

    if (hasModule("school")) {
      list.push({
        id: "act-school-students",
        label: t("شؤون الطلاب والأقساط الدراسية"),
        hint: t("المدارس والأكاديميات"),
        group: "action",
        icon: <GraduationCap className="size-4 text-primary" />,
        run: () => nav("/school/students"),
      });
    }

    // Every screen the acting role may open (ADR-006 phase 5).
    for (const n of roleScreens ?? []) {
      const Icon = iconFor(n.icon);
      list.push({
        id: `nav-${n.id}`,
        label: menuLabel(n, locale),
        hint: n.path === "/" ? t("صحيفة اليوم") : n.path.replace("/", ""),
        group: "nav",
        icon: <Icon className="size-4 text-muted-foreground" />,
        run: () => nav(n.path),
      });
    }
    return list;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [can, hasModule, nav, activeModules, roleScreens, locale]);

  // Combine static and live search results
  const allResults = useMemo<PaletteAction[]>(() => {
    let items = staticItems;
    if (trimmed) {
      items = staticItems.filter((i) => i.label.includes(trimmed) || (i.hint && i.hint.includes(trimmed)));
    }

    const dynamicItems: PaletteAction[] = [];

    // Add matching products
    if (searchProducts?.items && searchProducts.items.length > 0) {
      for (const p of searchProducts.items) {
        dynamicItems.push({
          id: `prod-${p.id}`,
          label: p.name,
          hint: `${moneyEGP(p.retail_price)} ${p.barcode ? `· ${p.barcode}` : ""}`,
          group: "product",
          icon: <Boxes className="size-4 text-primary" />,
          run: () => nav(`/products?search=${encodeURIComponent(p.name)}`),
        });
      }
    }

    // Add matching customers
    if (Array.isArray(searchCustomers) && searchCustomers.length > 0) {
      for (const c of searchCustomers.slice(0, 3)) {
        dynamicItems.push({
          id: `cust-${c.id}`,
          label: c.name,
          hint: tf("رصيد: {balance}", { balance: moneyEGP(c.balance) }),
          group: "customer",
          icon: <Users className="size-4 text-muted-foreground" />,
          run: () => nav(`/customers`),
        });
      }
    }

    // Add matching school students
    if (Array.isArray(searchStudents) && searchStudents.length > 0) {
      const qLower = trimmed.toLowerCase();
      const matched = searchStudents.filter(
        (s) =>
          s.name?.toLowerCase().includes(qLower) ||
          s.code?.toLowerCase().includes(qLower) ||
          s.grade?.includes(qLower)
      );
      for (const s of matched.slice(0, 3)) {
        dynamicItems.push({
          id: `stu-${s.id}`,
          label: s.name,
          hint: tf("طالب ({grade}) · متبقي: {due}", { grade: s.grade, due: moneyEGP(s.balance_due) }),
          group: "student",
          icon: <GraduationCap className="size-4 text-primary" />,
          run: () => nav("/school/students"),
        });
      }
    }

    // Add matching dining tables
    if (Array.isArray(searchTables) && searchTables.length > 0) {
      const qLower = trimmed.toLowerCase();
      const matched = searchTables.filter(
        (tbl) =>
          `طاولة ${tbl.number}`.includes(qLower) ||
          tbl.number.includes(qLower) ||
          tbl.section?.toLowerCase().includes(qLower)
      );
      for (const tbl of matched.slice(0, 3)) {
        dynamicItems.push({
          id: `tbl-${tbl.id}`,
          label: tf("طاولة رقم {number} ({section})", { number: tbl.number, section: tbl.section }),
          hint: tf("سعة {capacity} أفراد · {state}", { capacity: tbl.capacity, state: t(tbl.status === "occupied" ? "مشغولة حالياً" : "متاحة") }),
          group: "table",
          icon: <UtensilsCrossed className="size-4 text-amber-500" />,
          run: () => nav("/restaurant/tables"),
        });
      }
    }

    return [...dynamicItems, ...items].slice(0, 14);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [staticItems, trimmed, searchProducts, searchCustomers, searchStudents, searchTables, nav, locale]);

  useEffect(() => {
    if (open) {
      setQ("");
      setSelectedIndex(0);
      setTimeout(() => inputRef.current?.focus(), 40);
    }
  }, [open]);

  useEffect(() => {
    setSelectedIndex(0);
  }, [q]);

  function executeItem(item: PaletteAction) {
    sound.click();
    onOpenChange(false);
    item.run();
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setSelectedIndex((idx) => (idx + 1) % Math.max(1, allResults.length));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setSelectedIndex((idx) => (idx - 1 + allResults.length) % Math.max(1, allResults.length));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (allResults[selectedIndex]) {
        executeItem(allResults[selectedIndex]);
      }
    } else if (e.key === "Escape") {
      onOpenChange(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="top-[12%] translate-y-0 gap-0 overflow-hidden border border-border/80 bg-card p-0 shadow-2xl sm:max-w-xl dark:border-white/10 dark:bg-card/95 dark:backdrop-blur-xl"
        showCloseButton={false}
      >
        <DialogTitle className="sr-only">{t("لوحة الأوامر السريعة")}</DialogTitle>

        {/* Input Bar */}
        <div className="flex h-14 items-center gap-3 border-b border-border/60 px-4">
          <Search className="size-5 shrink-0 text-muted-foreground/70" aria-hidden />
          <input
            ref={inputRef}
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={t("اكتب أمرًا، ابحث عن صنف، عميل، أو شاشة…")}
            aria-label={t("لوحة الأوامر")}
            className="h-full w-full bg-transparent text-sm font-medium outline-none placeholder:text-muted-foreground/60"
          />
          {q && (
            <button
              onClick={() => setQ("")}
              className="rounded px-1.5 py-0.5 text-xs text-muted-foreground hover:text-foreground"
            >
              {t("مسح")}
            </button>
          )}
          <Kbd className="hidden sm:inline-flex">ESC</Kbd>
        </div>

        {/* Results List */}
        <div className="max-h-96 overflow-y-auto p-2" role="listbox">
          {allResults.length === 0 ? (
            <div className="py-10 text-center">
              <p className="text-sm text-muted-foreground">{tf("لا توجد نتائج مطابقة لـ «{q}»", { q })}</p>
              <p className="mt-1 text-xs text-muted-foreground/60">{t("جرّب البحث باسم الصنف، كود الباركود، أو الشاشة")}</p>
            </div>
          ) : (
            <ul className="flex flex-col gap-0.5">
              {allResults.map((item, idx) => {
                const isSelected = idx === selectedIndex;
                return (
                  <li key={item.id}>
                    <button
                      onClick={() => executeItem(item)}
                      onMouseEnter={() => setSelectedIndex(idx)}
                      className={`flex w-full items-center gap-3 rounded-md px-3 py-2 text-start text-sm transition-colors ${
                        isSelected
                          ? "bg-accent text-accent-foreground font-medium shadow-xs"
                          : "text-foreground/80 hover:bg-muted/50"
                      }`}
                    >
                      <span className="shrink-0">{item.icon}</span>
                      <span className="flex-1 truncate">{item.label}</span>
                      {item.hint && (
                        <span className="text-xs text-muted-foreground font-normal truncate max-w-[200px]">
                          {item.hint}
                        </span>
                      )}
                      {item.kbd && <Kbd>{item.kbd}</Kbd>}
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Terminal Footer Legend */}
        <div className="flex h-10 items-center justify-between border-t border-border/60 bg-muted/30 px-4 text-[11px] text-muted-foreground">
          <div className="flex items-center gap-3 font-mono">
            <span>
              <Kbd className="me-1">↑↓</Kbd> {t("للتنقل")}
            </span>
            <span>
              <Kbd className="me-1">↵</Kbd> {t("للاختيار")}
            </span>
            <span>
              <Kbd className="me-1">ESC</Kbd> {t("للإغلاق")}
            </span>
          </div>
          <span className="font-semibold text-primary/80">{t("ميزان · لوحة القيادة السريعة")}</span>
        </div>
      </DialogContent>
    </Dialog>
  );
}
