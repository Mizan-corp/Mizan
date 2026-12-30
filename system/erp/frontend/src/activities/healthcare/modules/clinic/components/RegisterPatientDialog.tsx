import { useState } from "react";
import { UserPlus } from "lucide-react";
import { api } from "@/lib/api";
import { parseNumber } from "@/lib/format";
import { Input } from "@/components/kit/input";
import { useDialogMutation } from "../useClinicActions";
import { ClinicModal, ModalActions } from "./ClinicModal";
import NumberBox from "./NumberBox";
import { labelClass, selectClass } from "./formStyles";

const BLOOD_GROUPS = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];

// Opens a patient's file in the master patient index (POST /clinic/patients, clinic:manage).
export default function RegisterPatientDialog({ onClose }: { onClose: () => void }) {
  const { run, busy } = useDialogMutation();
  const [form, setForm] = useState({
    full_name: "",
    national_id: "",
    phone: "",
    gender: "",
    date_of_birth: "",
    blood_group: "",
    allergies: "",
    chronic_conditions: "",
    insurance_provider: "",
    insurance_policy_no: "",
    copay_percent: "0",
  });
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    const mrn = `MRN-${new Date().getFullYear()}-${Math.floor(1000 + Math.random() * 9000)}`;
    const ok = await run(
      () => api.post("/clinic/patients", {
        patient_mrn: mrn,
        full_name: form.full_name,
        national_id: form.national_id,
        phone: form.phone,
        gender: form.gender,
        date_of_birth: form.date_of_birth,
        blood_group: form.blood_group,
        allergies: form.allergies,
        chronic_conditions: form.chronic_conditions,
        insurance_provider: form.insurance_provider,
        insurance_policy_no: form.insurance_policy_no || "N/A",
        copay_percent: parseNumber(form.copay_percent, 2)?.toNumber() ?? 0,
      }),
      `تم فتح ملف المريض بنجاح برقم: ${mrn}`,
      "تعذر حفظ ملف المريض على الخادم",
      ["patients", "summary"],
    );
    if (ok) onClose(); // on an error the form stays open to correct it
  };

  return (
    <ClinicModal
      title="تسجيل ملف مريض جديد"
      icon={<UserPlus className="size-5 text-primary" />}
      onClose={onClose}
      size="lg"
      scroll
    >
      <form onSubmit={submit} className="space-y-3.5 text-xs">
        <div>
          <label className={labelClass}>الاسم الرباعي للمريض *</label>
          <Input required placeholder="مثال: يوسف حسام الدين كمال" value={form.full_name}
            onChange={(e) => set({ full_name: e.target.value })} className="h-9 text-xs" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className={labelClass}>الرقم القومي (14 رقم) *</label>
            <Input required placeholder="29801010101234" value={form.national_id}
              onChange={(e) => set({ national_id: e.target.value })} className="h-9 text-xs font-mono" />
          </div>
          <div>
            <label className={labelClass}>رقم الهاتف للتواصل *</label>
            <Input required placeholder="01012345678" value={form.phone}
              onChange={(e) => set({ phone: e.target.value })} className="h-9 text-xs font-mono" />
          </div>
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div>
            <label htmlFor="patient-gender" className={labelClass}>النوع *</label>
            <select id="patient-gender" required value={form.gender} onChange={(e) => set({ gender: e.target.value })} className={selectClass}>
              <option value="">اختر</option>
              <option value="ذكر">ذكر</option>
              <option value="أنثى">أنثى</option>
            </select>
          </div>
          <div>
            <label htmlFor="patient-born" className={labelClass}>تاريخ الميلاد</label>
            <Input id="patient-born" type="date" value={form.date_of_birth}
              onChange={(e) => set({ date_of_birth: e.target.value })} className="h-9 text-xs font-mono" />
          </div>
          <div>
            <label htmlFor="patient-blood" className={labelClass}>فصيلة الدم</label>
            <select id="patient-blood" value={form.blood_group} onChange={(e) => set({ blood_group: e.target.value })} className={selectClass}>
              <option value="">غير معروفة</option>
              {BLOOD_GROUPS.map((bg) => (
                <option key={bg} value={bg}>{bg}</option>
              ))}
            </select>
          </div>
        </div>

        <div>
          <label className={labelClass}>الحساسيات الدوائية والغذائية</label>
          <Input placeholder="مثال: حساسية البنسلين، حساسية السلفا..." value={form.allergies}
            onChange={(e) => set({ allergies: e.target.value })} className="h-9 text-xs" />
        </div>

        <div>
          <label className={labelClass}>الأمراض المزمنة والتاريخ المرضي</label>
          <Input placeholder="مثال: سكري، ضغط، ربو..." value={form.chronic_conditions}
            onChange={(e) => set({ chronic_conditions: e.target.value })} className="h-9 text-xs" />
        </div>

        <div className="grid grid-cols-3 gap-3">
          <div className="col-span-2">
            <label className={labelClass}>الجهة الضامنة / التأمين الطبي</label>
            <Input placeholder="بوبا / أكسا / نقدي" value={form.insurance_provider}
              onChange={(e) => set({ insurance_provider: e.target.value })} className="h-9 text-xs" />
          </div>
          <div>
            <label htmlFor="patient-copay" className={labelClass}>التأمين بيدفع %</label>
            <NumberBox id="patient-copay" value={form.copay_percent} onChange={(copay_percent) => set({ copay_percent })}
              max={100} wrong="اكتب رقم من 0 لـ 100 بس." className="h-9 text-xs font-mono" />
          </div>
        </div>

        <ModalActions busy={busy} onCancel={onClose} submitLabel="تسجيل الملف الطبي" />
      </form>
    </ClinicModal>
  );
}
