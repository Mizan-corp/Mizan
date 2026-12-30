import { useState } from "react";
import { Pill } from "lucide-react";
import { useI18nStore } from "@/i18n";
import { useBranch } from "@app/components/AppShell";
import { api, ApiError } from "@/lib/api";
import { readAmount } from "@/lib/format";
import { Input } from "@/components/kit/input";
import { AmountInput } from "@app/components/AmountInput";
import { amountProblem } from "@app/lib/amount";
import { useDialogMutation } from "../useClinicActions";
import type { PatientRef } from "../types";
import { ClinicModal, ModalActions } from "./ClinicModal";
import DoctorSelect, { useSignedInDoctor } from "./DoctorSelect";
import PatientPicker from "./PatientPicker";
import { labelClass } from "./formStyles";
import { localToday } from "../dates";

const DAYS = { places: 0, min: 1, max: 3650 };

/** Why the server refused a medicine that is in the patient's allergies; empty for any other error. */
function allergyRefusal(err: unknown): string {
  const said = err instanceof ApiError ? err.body as { code?: string; detail?: string; detail_en?: string } | undefined : undefined;
  if (said?.code !== "allergy") return "";
  return (useI18nStore.getState().locale === "en" && said.detail_en) || said.detail || "";
}

// Issues an e-prescription to the pharmacy queue (POST /clinic/prescriptions, clinic:doctor).
export default function PrescriptionDialog({ patient, onClose }: { patient?: PatientRef; onClose: () => void }) {
  const { run, busy } = useDialogMutation();
  const { branchId } = useBranch();
  const me = useSignedInDoctor();
  const [form, setForm] = useState({
    doctor_user_id: me,
    issue_date: localToday(),
    medication_name: "",
    dosage: "",
    frequency: "",
    duration_days: "",
    instructions: "",
  });
  const [picked, setPicked] = useState<PatientRef | null>(patient ?? null);
  const [refused, setRefused] = useState("");
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!picked || amountProblem(form.duration_days, DAYS)) return;
    const ok = await run(
      () => api.post("/clinic/prescriptions", {
        warehouse_id: branchId,
        patient_id: picked.id,
        patient_name: picked.full_name,
        doctor_user_id: form.doctor_user_id,
        issue_date: form.issue_date,
        medication_name: form.medication_name,
        dosage: form.dosage,
        frequency: form.frequency,
        duration_days: readAmount(form.duration_days, 0)?.toNumber(),
        instructions: form.instructions,
      }),
      "تم إصدار الروشتة الطبية وتوجيهها للصيدلية",
      "تعذر إصدار الروشتة على الخادم",
      ["prescriptions"],
      (err) => {
        const why = allergyRefusal(err);
        setRefused(why);
        return !!why;
      },
    );
    if (ok) onClose(); // on an error the form stays open to correct it
  };

  return (
    <ClinicModal title="إصدار روشتة طبية رقمية" icon={<Pill className="size-5 text-primary" />} onClose={onClose}>
      <form onSubmit={submit} className="space-y-3.5 text-xs">
        <PatientPicker id="rx-patient" value={picked} onChange={(next) => { setPicked(next); setRefused(""); }} />
        {typeof picked?.allergies === "string" && (
          <div className="rounded-md border border-border px-3 py-2">
            <p className="text-sm font-semibold">{picked.allergies.trim() ? `الحساسية المكتوبة في ملفه: ${picked.allergies}` : "ما اتسألش عن الحساسية"}</p>
            <p className="mt-0.5 text-xs text-muted-foreground">التنبيه بيقارن الكلام المكتوب بس، والقرار للدكتور.</p>
          </div>
        )}
        <DoctorSelect id="rx-doctor" value={form.doctor_user_id} onChange={(doctor_user_id) => set({ doctor_user_id })} />

        <div>
          <label className={labelClass}>اسم الدواء والمادة الفعالة *</label>
          <Input required placeholder="مثال: أوجمنتين 1 جم (Augmentin 1g)" value={form.medication_name}
            onChange={(e) => { set({ medication_name: e.target.value }); setRefused(""); }} className="h-9 text-xs"
            aria-invalid={!!refused} aria-describedby={refused ? "rx-refused" : undefined} />
          {refused && <p id="rx-refused" role="alert" dir="auto" className="mt-1.5 text-start text-sm font-medium text-destructive-ink">{refused}</p>}
        </div>

        <div className="grid grid-cols-3 gap-2">
          <div>
            <label htmlFor="rx-dosage" className={labelClass}>الجرعة *</label>
            <Input id="rx-dosage" required placeholder="مثال: 500mg" value={form.dosage} onChange={(e) => set({ dosage: e.target.value })} className="h-9 text-xs" />
          </div>
          <div>
            <label htmlFor="rx-frequency" className={labelClass}>التكرار *</label>
            <Input id="rx-frequency" required placeholder="مثال: كل 12 ساعة" value={form.frequency} onChange={(e) => set({ frequency: e.target.value })} className="h-9 text-xs" />
          </div>
          <div>
            <label htmlFor="rx-days" className={labelClass}>المدة (أيام) *</label>
            <AmountInput id="rx-days" required {...DAYS} value={form.duration_days} onChange={(duration_days) => set({ duration_days })} className="h-9 text-xs" />
          </div>
        </div>

        <div>
          <label className={labelClass}>تعليمات الصيدلي والمريض</label>
          <Input placeholder="مثال: بعد الأكل" value={form.instructions} onChange={(e) => set({ instructions: e.target.value })} className="h-9 text-xs" />
        </div>

        <ModalActions busy={busy} onCancel={onClose} submitLabel="إصدار وإرسال للصيدلية" />
      </form>
    </ClinicModal>
  );
}
