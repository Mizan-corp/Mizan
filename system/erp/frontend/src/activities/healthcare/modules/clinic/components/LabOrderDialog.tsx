import { useState } from "react";
import { Microscope } from "lucide-react";
import { useBranch } from "@app/components/AppShell";
import { api } from "@/lib/api";
import { parseNumber } from "@/lib/format";
import { useCurrency } from "@app/lib/currency";
import { Input } from "@/components/kit/input";
import { useDialogMutation } from "../useClinicActions";
import type { PatientRef } from "../types";
import { ClinicModal, ModalActions } from "./ClinicModal";
import DoctorSelect, { useSignedInDoctor } from "./DoctorSelect";
import FeeInput from "./FeeInput";
import PatientPicker from "./PatientPicker";
import { labelClass, selectClass } from "./formStyles";

const LAB_CATEGORIES = [
  { value: "كيمياء حيوية سريرية", label: "كيمياء حيوية سريرية" },
  { value: "أمراض الدم (Hematology)", label: "أمراض الدم" },
  { value: "الأشعة والتصوير الطبي", label: "الأشعة والتصوير" },
  { value: "مناعة ومصليات (Serology)", label: "مناعة ومصليات" },
  { value: "علم الأمراض والأنسجة", label: "علم الأمراض والأنسجة" },
];

// Sends a lab or imaging order to the lab queue (POST /clinic/lab-orders, clinic:doctor).
export default function LabOrderDialog({ patient, onClose }: { patient?: PatientRef; onClose: () => void }) {
  const { run, busy } = useDialogMutation();
  const { branchId } = useBranch();
  const me = useSignedInDoctor();
  const currency = useCurrency();
  const [form, setForm] = useState({
    doctor_user_id: me,
    test_name: "",
    category: "",
    specimen_barcode: "",
    test_fee: "",
  });
  const [picked, setPicked] = useState<PatientRef | null>(patient ?? null);
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!picked) return;
    const ok = await run(
      () => api.post("/clinic/lab-orders", {
        warehouse_id: branchId,
        patient_id: picked.id,
        patient_name: picked.full_name,
        doctor_user_id: form.doctor_user_id,
        test_name: form.test_name,
        category: form.category,
        specimen_barcode: form.specimen_barcode,
        test_fee: parseNumber(form.test_fee, 2)?.toNumber(),
      }),
      "تم إرسال طلب الفحص إلى المختبر الطبي",
      "تعذر إرسال طلب الفحص إلى الخادم",
      ["labs"],
    );
    if (ok) onClose(); // on an error the form stays open to correct it
  };

  return (
    <ClinicModal title="طلب فحص مخبري أو تصوير طبي" icon={<Microscope className="w-5 h-5 text-primary" />} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5 text-xs">
        <PatientPicker id="lab-patient" value={picked} onChange={setPicked} />
        <DoctorSelect id="lab-doctor" label="الطبيب الطالب *" value={form.doctor_user_id} onChange={(doctor_user_id) => set({ doctor_user_id })} />

        <div>
          <label htmlFor="lab-test" className={labelClass}>اسم الفحص أو التحليل *</label>
          <Input id="lab-test" required placeholder="مثال: وظائف كبد كاملة (Liver Function Tests)" value={form.test_name}
            onChange={(e) => set({ test_name: e.target.value })} className="h-9 text-xs" />
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="lab-category" className={labelClass}>القسم المخبري *</label>
            <select id="lab-category" required value={form.category} onChange={(e) => set({ category: e.target.value })} className={selectClass}>
              <option value="">اختر القسم</option>
              {LAB_CATEGORIES.map((c) => (
                <option key={c.value} value={c.value}>{c.label}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor="lab-barcode" className={labelClass}>باركود العينة</label>
            <Input id="lab-barcode" placeholder="رقم الطلب إن تُرك فارغًا" value={form.specimen_barcode}
              onChange={(e) => set({ specimen_barcode: e.target.value })} className="h-9 text-xs" />
          </div>
        </div>

        <FeeInput id="lab-fee" label={`سعر الفحص (${currency}) *`} hint="اكتب 0 إذا كان الفحص مجانيًا."
          value={form.test_fee} onChange={(test_fee) => set({ test_fee })} />

        <ModalActions busy={busy} onCancel={onClose} submitLabel="إرسال أمر الفحص" />
      </form>
    </ClinicModal>
  );
}
