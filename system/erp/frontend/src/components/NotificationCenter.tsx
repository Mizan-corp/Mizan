/**
 * NotificationCenter.tsx — In-App Real-Time Notification Center & Operational Alerts.
 *
 * Displays live system notifications:
 * - Storefront customer web orders (instant dispatch).
 * - Low stock warnings (reorder points).
 * - Trial expiry & billing alerts.
 * - Shift & Cashier alerts.
 */
import { type ComponentProps, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Bell,
  CheckCheck,
  RefreshCw,
  ShoppingBag,
  MessageSquare,
  Truck,
  Wrench,
  AlertTriangle,
  CreditCard,
  Info,
  CheckCircle2,
  Trash2,
  ExternalLink,
  Clock,
} from "lucide-react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useI18nStore } from "@/i18n";
import { sound } from "@/lib/sound";
import { useScrollRow } from "@/lib/useScrollRow";
import { useTenantNav } from "@app/lib/tenant";
import { counted, type CountForms } from "@app/lib/countForm";
import { dataLang, erpNamed } from "@app/lib/erpStrings";
import { Button } from "@/components/kit/button";
import { Badge } from "@/components/kit/badge";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/kit/popover";
import { toast } from "sonner";

export interface InAppNotification {
  id: string;
  type: "storefront_order" | "low_stock" | "invoice_overdue" | "shift_alert" | "billing_alert" | "site_message" | "site_request" | "transfer_coming" | "transfer_difference" | "sold_short" | "kept_sale_deleted" | "shift_rest" | "request_new" | "request_refused" | "request_lowered" | "request_cancelled" | "system";
  severity: "info" | "warning" | "error" | "success";
  title: string;
  body: string;
  /** The English Mizan wrote beside them (v170); none on notifications from before, which show
   * their Arabic. */
  title_en?: string | null;
  body_en?: string | null;
  link: string | null;
  data: Record<string, unknown>;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

interface NotificationsResponse {
  unread_count: number;
  total_count: number;
  items: InAppNotification[];
}

// How old an alert is and how many there are, in Arabic: one, two, three to ten, eleven up.
const MINUTES: CountForms = ["دقيقة", "دقيقتين", "{n} دقايق", "{n} دقيقة"];
const HOURS: CountForms = ["ساعة", "ساعتين", "{n} ساعات", "{n} ساعة"];
const DAYS: CountForms = ["يوم", "يومين", "{n} أيام", "{n} يوم"];
const NEW: CountForms = ["واحد جديد", "اتنين جداد", "{n} جديدة", "{n} جديد"];
const UNREAD: CountForms = ["تنبيه مش مقروء", "تنبيهين مش مقروءين", "{n} تنبيهات مش مقروءة", "{n} تنبيه مش مقروء"];

function formatRelativeTime(dateStr: string, en = false): string {
  try {
    const d = new Date(dateStr);
    const diffSec = Math.floor((Date.now() - d.getTime()) / 1000);
    if (diffSec < 60) return en ? "just now" : "دلوقتي";
    const diffMin = Math.floor(diffSec / 60);
    if (diffMin < 60) return en ? `${diffMin} min ago` : `من ${counted(diffMin, MINUTES)}`;
    const diffHours = Math.floor(diffMin / 60);
    if (diffHours < 24) return en ? `${diffHours} h ago` : `من ${counted(diffHours, HOURS)}`;
    const diffDays = Math.floor(diffHours / 24);
    return en ? `${diffDays} ${diffDays === 1 ? "day" : "days"} ago` : `من ${counted(diffDays, DAYS)}`;
  } catch {
    return "";
  }
}

function FilterRow({ chosen, ...props }: { chosen: string } & ComponentProps<"div">) {
  return <div ref={useScrollRow<HTMLDivElement>(chosen)} {...props} />;
}

export function NotificationCenter() {
  const [open, setOpen] = useState(false);
  const [filterType, setFilterType] = useState<string>("all");
  const queryClient = useQueryClient();
  const { tenantTo } = useTenantNav();
  const locale = useI18nStore((s) => s.locale);
  const en = locale === "en";
  const L = (ar: string, english: string) => (en ? english : ar);

  // 1. Fetch Notifications with Auto-Refetch
  const { data, isLoading, isFetching, refetch } = useQuery<NotificationsResponse>({
    queryKey: ["notifications"],
    queryFn: async () => {
      const res = await api.get<NotificationsResponse>("/notifications?limit=50");
      return res;
    },
    refetchInterval: 30000, // Sync every 30 seconds
    staleTime: 10000,
  });

  // Run alert scanner once on mount, and show what it found
  useEffect(() => {
    api.post<{ generated_count: number }>("/notifications/generate-system-alerts", {})
      .then((r) => { if (r.generated_count) void queryClient.invalidateQueries({ queryKey: ["notifications"] }); })
      .catch(() => {});
  }, [queryClient]);

  // 2. Mark Single as Read
  const markReadMutation = useMutation({
    mutationFn: async (id: string) => {
      await api.post(`/notifications/${id}/read`, {});
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  // 3. Mark All as Read
  const markAllReadMutation = useMutation({
    mutationFn: async () => {
      await api.post("/notifications/read-all", {});
    },
    onSuccess: () => {
      sound.click();
      toast.success(L("كل التنبيهات اتعلّمت كمقروءة", "All notifications are marked as read"));
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  // 4. Delete Notification
  const deleteMutation = useMutation({
    mutationFn: async (id: string) => {
      await api.del(`/notifications/${id}`);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  // 5. Trigger System Alert Scan Manually
  const generateAlertsMutation = useMutation({
    mutationFn: async () => {
      return await api.post<{ generated_count: number; message: string }>("/notifications/generate-system-alerts", {});
    },
    onSuccess: (res) => {
      sound.click();
      const found = res.generated_count;
      toast.success(en ? (found ? `${found} new ${found === 1 ? "alert" : "alerts"}` : "No new alerts") : res.message);
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
  });

  const unreadCount = data?.unread_count ?? 0;
  const items = data?.items ?? [];

  // Filter items
  const filteredItems = items.filter((n) => {
    if (filterType === "unread") return !n.is_read;
    if (filterType === "storefront_order") return n.type === "storefront_order";
    if (filterType === "low_stock") return n.type === "low_stock";
    if (filterType === "billing") return n.type === "billing_alert" || n.type === "invoice_overdue";
    return true;
  });

  function getNotificationIcon(type: string, severity: string) {
    if (type === "storefront_order") {
      return <ShoppingBag aria-hidden="true" className="size-4 text-emerald-600 dark:text-emerald-400" />;
    }
    if (type === "site_message") {
      return <MessageSquare aria-hidden="true" className="size-4 text-emerald-600 dark:text-emerald-400" />;
    }
    if (type === "site_request") {
      return <Wrench aria-hidden="true" className="size-4 text-emerald-600 dark:text-emerald-400" />;
    }
    if (type === "low_stock") {
      return <AlertTriangle aria-hidden="true" className="size-4 text-amber-500" />;
    }
    if (type.startsWith("transfer_") || type.startsWith("request_")) {
      return <Truck aria-hidden="true" className={severity === "warning" ? "size-4 text-amber-500" : "size-4 text-primary"} />;
    }
    if (type === "billing_alert") {
      return <CreditCard aria-hidden="true" className="size-4 text-primary" />;
    }
    if (severity === "success") {
      return <CheckCircle2 aria-hidden="true" className="size-4 text-emerald-500" />;
    }
    return <Info aria-hidden="true" className="size-4 text-blue-500" />;
  }

  function getSeverityBadge(severity: string) {
    switch (severity) {
      case "error":
        return <Badge variant="destructive" className="text-[9px] px-1 py-0">{L("مهم جدًا", "Urgent")}</Badge>;
      case "warning":
        return <Badge variant="outline" className="text-[9px] px-1 py-0 text-amber-600 border-amber-500/30">{L("تحذير", "Warning")}</Badge>;
      case "success":
        return <Badge variant="outline" className="text-[9px] px-1 py-0 text-emerald-600 border-emerald-500/30">{L("تم", "Done")}</Badge>;
      default:
        return null;
    }
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        render={
          <button
            onClick={() => sound.click()}
            title={L("مركز التنبيهات والإشعارات", "Notification centre")}
            aria-label={
              unreadCount > 0
                ? L(`التنبيهات: ${counted(unreadCount, UNREAD)}`, `Notifications, ${unreadCount} unread`)
                : L("التنبيهات", "Notifications")
            }
            className="flex h-8 w-8 max-lg:size-11 max-sm:border-transparent items-center justify-center rounded-md border border-border/80 text-muted-foreground transition hover:bg-accent hover:text-foreground"
          />
        }
      >
        {/* The number sits on the bell itself: on the 44 px button's corner it floated off it and was cut. */}
        <span className="relative">
          <Bell aria-hidden="true" className="size-4" />
          {unreadCount > 0 && (
            <span className="absolute -top-2 -end-2 lg:-top-3 lg:-end-3 flex size-4 items-center justify-center rounded-full bg-primary text-[10px] font-black text-primary-foreground num ring-2 ring-background animate-pulse">
              {unreadCount > 9 ? "9+" : unreadCount}
            </span>
          )}
        </span>
      </PopoverTrigger>

      <PopoverContent
        align="end"
        sideOffset={6}
        className="w-[360px] max-w-[calc(100vw-1rem)] sm:w-[420px] gap-0 p-0 rounded-2xl bg-popover border border-border shadow-2xl overflow-hidden text-start"
        dir={en ? "ltr" : "rtl"}
      >
        {/* Header */}
        <div className="p-3.5 max-lg:py-1.5 border-b border-border bg-muted/30 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bell aria-hidden="true" className="size-4 text-primary" />
            <h3 className="text-sm font-black text-foreground">{L("مركز التنبيهات", "Notifications")}</h3>
            {unreadCount > 0 && (
              <Badge variant="outline" className="text-[10px] text-primary border-primary/30 tabular-nums font-bold">
                {L(counted(unreadCount, NEW), `${unreadCount} new`)}
              </Badge>
            )}
          </div>

          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="icon-xs"
              className="max-lg:size-11"
              onClick={() => {
                refetch();
                generateAlertsMutation.mutate();
              }}
              disabled={generateAlertsMutation.isPending || isFetching}
              title={L("شوف التنبيهات الجديدة", "Check and refresh notifications")}
              aria-label={L("شوف التنبيهات الجديدة", "Check and refresh notifications")}
            >
              <RefreshCw aria-hidden="true" className={`size-3.5 ${isFetching ? "animate-spin text-primary" : ""}`} />
            </Button>

            {unreadCount > 0 && (
              <Button
                variant="ghost"
                size="xs"
                onClick={() => markAllReadMutation.mutate()}
                disabled={markAllReadMutation.isPending}
                className="max-lg:h-11 text-[11px] font-bold gap-1 text-primary hover:text-primary"
              >
                <CheckCheck aria-hidden="true" className="size-3.5" />
                <span>{L("قراءة الكل", "Mark all read")}</span>
              </Button>
            )}
          </div>
        </div>

        {/* Filter Pills */}
        <FilterRow chosen={filterType} className="px-3 pt-2.5 pb-2 max-lg:py-1.5 flex items-center gap-1.5 overflow-x-auto text-[11px] border-b border-border/60 bg-muted/10 no-scrollbar">
          {[
            { id: "all", label: L("الكل", "All"), count: items.length },
            { id: "unread", label: L("غير مقروءة", "Unread"), count: unreadCount },
            { id: "storefront_order", label: L("الطلبات", "Orders") },
            { id: "low_stock", label: L("المخزون", "Stock") },
            { id: "billing", label: L("المالية", "Billing") },
          ].map((tab) => (
            <button
              key={tab.id}
              onClick={() => {
                sound.click();
                setFilterType(tab.id);
              }}
              aria-pressed={filterType === tab.id}
              className={`px-2.5 py-1 max-lg:min-h-11 max-lg:min-w-11 rounded-lg font-bold transition-all whitespace-nowrap ${
                filterType === tab.id
                  ? "bg-primary text-primary-foreground shadow-xs"
                  : "bg-muted/50 text-muted-foreground hover:bg-muted hover:text-foreground"
              }`}
            >
              <span>{tab.label}</span>
              {tab.count !== undefined && tab.count > 0 && (
                <span className="ms-1 font-mono text-[10px] num opacity-80">
                  ({tab.count})
                </span>
              )}
            </button>
          ))}
        </FilterRow>

        {/* Notification Items List */}
        <div className="max-h-[380px] overflow-y-auto divide-y divide-border/60">
          {isLoading ? (
            <div className="py-12 text-center text-muted-foreground space-y-2">
              <span className="size-5 inline-block animate-spin rounded-full border-2 border-primary border-t-transparent" />
              <p className="text-xs">{L("بنحمّل التنبيهات…", "Loading notifications…")}</p>
            </div>
          ) : filteredItems.length === 0 ? (
            <div className="py-12 text-center text-muted-foreground space-y-2 px-4">
              <div className="size-10 rounded-full bg-muted/60 text-muted-foreground/60 mx-auto flex items-center justify-center">
                <CheckCircle2 aria-hidden="true" className="size-5" />
              </div>
              <p className="text-xs font-bold text-foreground">{L("مفيش تنبيهات جديدة", "No new notifications")}</p>
              <p className="text-[11px] text-muted-foreground">
                {L("الطلبات الجديدة والأصناف اللي قرّبت تخلص هتظهر هنا.", "New orders and products running low will show up here.")}
              </p>
            </div>
          ) : (
            filteredItems.map((n) => {
              // One from before v170 has only its Arabic: an English screen shows it marked as such. An
              // English text may hold the shop's Arabic names, even first (a customer's): it stays
              // English, left to right.
              const title = erpNamed(locale, n.title, n.title_en);
              const body = erpNamed(locale, n.body, n.body_en);
              const titleLang = en && n.title_en ? undefined : dataLang(locale, title);
              const bodyLang = en && n.body_en ? undefined : dataLang(locale, body);
              return (
              <div
                key={n.id}
                className={`p-3 transition-colors flex items-start gap-3 hover:bg-muted/30 ${
                  !n.is_read ? "bg-primary/5" : "bg-transparent"
                }`}
              >
                {/* Type Icon Badge */}
                <div className="size-8 rounded-xl bg-card border border-border shadow-xs flex items-center justify-center shrink-0 mt-0.5">
                  {getNotificationIcon(n.type, n.severity)}
                </div>

                {/* Content */}
                <div className="flex-1 min-w-0 space-y-1">
                  <div className="flex items-center justify-between gap-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <h4 dir={en && n.title_en ? "ltr" : "auto"} lang={titleLang} className={`text-xs ${!n.is_read ? "font-black text-foreground" : "font-medium text-muted-foreground"}`}>
                        {title}
                      </h4>
                      {getSeverityBadge(n.severity)}
                    </div>
                    {!n.is_read && (
                      <span
                        className="size-2 rounded-full bg-primary shrink-0"
                        role="img"
                        title={L("غير مقروء", "Unread")}
                        aria-label={L("غير مقروء", "Unread")}
                      />
                    )}
                  </div>

                  <p dir={en && n.body_en ? "ltr" : "auto"} lang={bodyLang} className="text-[11px] text-muted-foreground leading-relaxed line-clamp-2">
                    {body}
                  </p>

                  <div className="flex items-center justify-between pt-1 max-lg:-mt-1 max-lg:pt-0 max-lg:-mb-2 max-lg:-me-2 text-[10px]">
                    <span className="text-muted-foreground/80 flex items-center gap-1">
                      <Clock aria-hidden="true" className="size-3" />
                      <span>{formatRelativeTime(n.created_at, en)}</span>
                    </span>

                    <div className="flex items-center gap-1">
                      {n.link && (
                        <Link
                          to={tenantTo(n.link)}
                          onClick={() => {
                            if (!n.is_read) markReadMutation.mutate(n.id);
                            setOpen(false);
                          }}
                          aria-label={L(`عرض التنبيه: ${title}`, `View notification: ${title}`)}
                          className="font-bold text-primary hover:underline flex items-center justify-center gap-0.5 px-1.5 min-h-6 max-lg:h-11 max-lg:min-w-11 rounded hover:bg-primary/10 transition"
                        >
                          <span>{L("عرض", "View")}</span>
                          <ExternalLink aria-hidden="true" className="size-2.5" />
                        </Link>
                      )}

                      {!n.is_read && (
                        <button
                          onClick={() => markReadMutation.mutate(n.id)}
                          title={L("علّمه كمقروء", "Mark as read")}
                          aria-label={L(`علّمه كمقروء: ${title}`, `Mark as read: ${title}`)}
                          className="flex size-6 max-lg:size-11 items-center justify-center text-muted-foreground hover:text-foreground rounded hover:bg-muted transition"
                        >
                          <CheckCheck aria-hidden="true" className="size-3 max-lg:size-4" />
                        </button>
                      )}

                      <button
                        onClick={() => deleteMutation.mutate(n.id)}
                        title={L("امسح التنبيه", "Delete notification")}
                        aria-label={L(`امسح التنبيه: ${title}`, `Delete notification: ${title}`)}
                        className="flex size-6 max-lg:size-11 items-center justify-center text-muted-foreground hover:text-destructive-ink rounded hover:bg-muted transition"
                      >
                        <Trash2 aria-hidden="true" className="size-3 max-lg:size-4" />
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            ); })
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}
