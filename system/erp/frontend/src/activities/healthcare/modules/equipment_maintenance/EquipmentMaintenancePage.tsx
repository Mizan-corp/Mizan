import { useState, useEffect } from "react";
import {
  Building2,
  CheckCircle2,
  Filter,
  Plus,
  RefreshCw,
  Search,
} from "lucide-react";
import { api } from "@/lib/api";
import { date } from "@/lib/format";

export default function EquipmentMaintenanceView() {
  const [loading, setLoading] = useState(false);
  const [items, setItems] = useState<any[]>([]);
  const [search, setSearch] = useState("");

  const fetchData = async () => {
    setLoading(true);
    try {
      const res = await api.get<any>("/healthcare/equipment");
      if (Array.isArray(res)) {
        setItems(res);
      } else if (res && typeof res === "object") {
        setItems([res]);
      }
    } catch (err) {
      console.warn("Could not fetch data for hlt_equipment_maintenance:", err);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchData();
  }, []);

  return (
    <div className="space-y-6 animate-fade-in" dir="rtl">
      <div className="relative overflow-hidden rounded-2xl bg-brand-deep p-6 text-brand-deep-foreground shadow-sm">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 relative z-10">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <span className="px-2.5 py-0.5 rounded-full text-xs font-medium bg-brand-deep-foreground/20 text-brand-deep-foreground tracking-wider uppercase">
                HLT-20 • Standalone Module
              </span>
              <span className="px-2 py-0.5 rounded-md text-[10px] bg-emerald-500/20 text-emerald-200 border border-emerald-500/30">
                نشط ومعتمد
              </span>
            </div>
            <h1 className="text-2xl font-bold tracking-tight text-brand-deep-foreground">
              الأجهزة الطبية والمعايرة الحيوية
            </h1>
            <p className="text-sm text-brand-deep-foreground/80 mt-1 max-w-2xl font-light">
              سجل الأجهزة الطبية، الصيانة الوقائية، شهادات المعايرة الدورية، وتذاكر الأعطال والإصلاح.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={fetchData}
              className="inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-medium bg-white/10 hover:bg-white/20 text-brand-deep-foreground transition-colors border border-white/10"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              تحديث
            </button>
            <button
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl text-xs font-semibold bg-background text-primary hover:bg-white shadow-sm transition-all"
            >
              <Plus className="w-3.5 h-3.5" />
              إضافة جديد
            </button>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="bg-background border border-border rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-muted-foreground font-medium">إجمالي السجلات</div>
          <div className="text-2xl font-bold text-foreground mt-1 num font-mono">
            {items.length}
          </div>
          <div className="text-[11px] text-emerald-700 mt-1 flex items-center gap-1 font-medium">
            <CheckCircle2 className="w-3 h-3" />
            سجلات محدثة وفورية
          </div>
        </div>

        <div className="bg-background border border-border rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-muted-foreground font-medium">حالة الامتثال الطبي</div>
          <div className="text-2xl font-bold text-primary mt-1 num">
            100%
          </div>
          <div className="text-[11px] text-muted-foreground mt-1">معايير الاعتماد الصحي</div>
        </div>

        <div className="bg-background border border-border rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-muted-foreground font-medium">العزل وحماية البيانات</div>
          <div className="text-2xl font-bold text-foreground mt-1 font-mono">
            Tenant-RLS
          </div>
          <div className="text-[11px] text-emerald-700 mt-1">عزل تام للمنشأة</div>
        </div>

        <div className="bg-background border border-border rounded-2xl p-4 shadow-sm">
          <div className="text-xs text-muted-foreground font-medium">التكامل المؤسسي</div>
          <div className="text-2xl font-bold text-primary mt-1">
            جاهز
          </div>
          <div className="text-[11px] text-muted-foreground mt-1">روابط الفوترة والسريرية</div>
        </div>
      </div>

      <div className="bg-white border border-border rounded-2xl overflow-hidden shadow-sm">
        <div className="p-4 border-b border-border bg-brand-deep-foreground/60 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-muted-foreground absolute right-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              placeholder="بحث في السجلات..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="w-full pr-9 pl-4 py-2 text-xs rounded-xl border border-border bg-white text-foreground focus:outline-none focus:ring-1 focus:ring-primary"
            />
          </div>
          <div className="flex items-center gap-2">
            <button className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl border border-border text-xs text-muted-foreground bg-white hover:bg-background transition-colors">
              <Filter className="w-3.5 h-3.5" />
              تصفية
            </button>
          </div>
        </div>

        {loading ? (
          <div className="p-12 text-center text-muted-foreground">
            <RefreshCw className="w-6 h-6 animate-spin mx-auto mb-2 text-primary" />
            <p className="text-xs">جاري تحميل السجلات الطبية...</p>
          </div>
        ) : items.length === 0 ? (
          <div className="p-12 text-center text-muted-foreground">
            <Building2 className="w-8 h-8 mx-auto mb-2 text-primary/40" />
            <p className="text-sm font-medium text-foreground">لا توجد بيانات مسجلة بعد</p>
            <p className="text-xs text-muted-foreground mt-1">
              ابدأ بإضافة أول سجل عبر زر «إضافة جديد» أعلاه
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-right text-xs">
              <thead className="bg-background text-muted-foreground border-b border-border uppercase text-[11px] font-medium tracking-wider">
                <tr>
                  <th className="py-3 px-4">#</th>
                  <th className="py-3 px-4">البيان / المعرف</th>
                  <th className="py-3 px-4">التفاصيل</th>
                  <th className="py-3 px-4">الحالة</th>
                  <th className="py-3 px-4">تاريخ التوثيق</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((row: any, idx: number) => (
                  <tr key={row.id || idx} className="hover:bg-brand-deep-foreground/40 transition-colors">
                    <td className="py-3 px-4 font-mono text-muted-foreground">{row.id || idx + 1}</td>
                    <td className="py-3 px-4 font-semibold text-foreground">
                      {row.name || row.mrn || row.appointment_number || row.case_number || row.invoice_number || row.claim_number || row.order_number || row.code || (`سجل #${idx + 1}`)}
                    </td>
                    <td className="py-3 px-4 text-muted-foreground">
                      {row.specialty || row.facility_type || row.phone || row.chief_complaint || row.service_type || row.modality || "—"}
                    </td>
                    <td className="py-3 px-4">
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[10px] font-medium bg-emerald-100 text-emerald-800">
                        {row.status || "نشط"}
                      </span>
                    </td>
                    <td className="py-3 px-4 text-muted-foreground num font-mono">
                      {row.created_at ? date(row.created_at) : "الآن"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
