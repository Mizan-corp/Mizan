import { useState } from "react";
import { HeartPulse } from "lucide-react";
import { useBranch } from "@app/components/AppShell";
import { api } from "@/lib/api";
import { Input } from "@/components/kit/input";
import { useDialogMutation } from "../useClinicActions";
import type { PatientRef } from "../types";
import { ClinicModal, ModalActions } from "./ClinicModal";
import DoctorSelect, { useSignedInDoctor } from "./DoctorSelect";
import PatientPicker from "./PatientPicker";
import { labelClass } from "./formStyles";
import { localToday } from "../dates";
import { VITALS, readVital, type VitalKey } from "../vitals";

// Documents a clinical encounter (POST /clinic/encounters, clinic:doctor + access to the patient).
export default function EncounterDialog({ patient, onClose }: { patient?: PatientRef; onClose: () => void }) {
  const { run, busy } = useDialogMutation();
  const { branchId } = useBranch();
  const me = useSignedInDoctor();
  const [form, setForm] = useState({
    doctor_user_id: me,
    department: "",
    encounter_date: localToday(),
    bp_systolic: "",
    bp_diastolic: "",
    heart_rate: "",
    temperature: "",
    spo2: "",
    blood_glucose: "",
    chief_complaint: "",
    icd10_code: "",
    icd10_description: "",
    clinical_notes: "",
  });
  const [picked, setPicked] = useState<PatientRef | null>(patient ?? null);
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });

  const vitals = Object.fromEntries(VITALS.map((v) => [v.key, readVital(form[v.key], v)])) as Record<VitalKey, number | null | undefined>;
  const wrong = VITALS.filter((v) => vitals[v.key] === undefined);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!picked) return;
    if (wrong.length) return document.getElementById(`enc-${wrong[0].key}`)?.focus();
    const ok = await run(
      () => api.post("/clinic/encounters", {
        warehouse_id: branchId,
        patient_id: picked.id,
        patient_name: picked.full_name,
        doctor_user_id: form.doctor_user_id,
        department: form.department,
        encounter_date: form.encounter_date,
        ...vitals,
        chief_complaint: form.chief_complaint,
        icd10_code: form.icd10_code,
        icd10_description: form.icd10_description,
        clinical_notes: form.clinical_notes,
      }),
      "تم توثيق الكشف السريري والتشخيص بنجاح",
      "تعذر حفظ الكشف السريري على الخادم",
      ["encounters"],
    );
    if (ok) onClose(); // on an error the form stays open to correct it
  };

  return (
    <ClinicModal title="توثيق كشف سريري وتشخيص طبي" icon={<HeartPulse className="size-5 text-primary" />} onClose={onClose} size="lg" scroll>
      <form onSubmit={submit} className="space-y-3.5 text-xs">
        <PatientPicker id="encounter-patient" value={picked} onChange={setPicked} />

        <div className="grid grid-cols-2 gap-3">
          <DoctorSelect id="encounter-doctor" label="الطبيب الفاحص *" value={form.doctor_user_id}
            onChange={(doctor_user_id) => set({ doctor_user_id })} />
          <div>
            <label className={labelClass}>العيادة</label>
            <Input value={form.department} onChange={(e) => set({ department: e.target.value })} className="h-9 text-xs" />
          </div>
        </div>

        <div className="p-2.5 rounded-lg bg-muted/20 border border-border/30 space-y-2">
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            {VITALS.map((v) => (
              <div key={v.key}>
                <label htmlFor={`enc-${v.key}`} className="block text-muted-foreground text-xs mb-1">{v.label}</label>
                <Input id={`enc-${v.key}`} inputMode="decimal" value={form[v.key]} aria-describedby="enc-vitals-note"
                  aria-invalid={vitals[v.key] === undefined || undefined}
                  onChange={(e) => set({ [v.key]: e.target.value })} className="h-9 text-xs num" />
              </div>
            ))}
          </div>
          {wrong.length > 0 ? (
            <p id="enc-vitals-note" role="alert" className="text-xs text-destructive-ink">
              راجع القراءة: {wrong.map((v, i) => <span key={v.key}>{i > 0 && "، "}{v.label} (<bdi className="num">{v.min}–{v.max}</bdi>)</span>)}
            </p>
          ) : (
            <p id="enc-vitals-note" className="text-xs text-muted-foreground">اترك ما لم تقسه فارغًا، وسيظهر في الملف بعلامة «—».</p>
          )}
        </div>

        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className={labelClass}>كود التشخيص الدولي (ICD-10)</label>
            <Input value={form.icd10_code} onChange={(e) => set({ icd10_code: e.target.value })} className="h-9 text-xs font-mono" />
          </div>
          <div>
            <label className={labelClass}>وصف التشخيص</label>
            <Input value={form.icd10_description} onChange={(e) => set({ icd10_description: e.target.value })} className="h-9 text-xs" />
          </div>
        </div>

        <div>
          <label className={labelClass}>الشكوى المرضية</label>
          <Input value={form.chief_complaint} onChange={(e) => set({ chief_complaint: e.target.value })} className="h-9 text-xs" />
        </div>

        <div>
          <label className={labelClass}>الملاحظات السريرية وخطة العلاج</label>
          <textarea
            rows={3}
            value={form.clinical_notes}
            onChange={(e) => set({ clinical_notes: e.target.value })}
            className="w-full rounded-md border border-input bg-background p-2.5 text-xs"
            placeholder="تدوين فحص الطبيب والتوصيات وخطة المتابعة..."
          />
        </div>

        <ModalActions busy={busy} onCancel={onClose} submitLabel="حفظ الكشف الطبي" />
      </form>
    </ClinicModal>
  );
}
