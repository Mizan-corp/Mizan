import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useAuth } from "@/stores/auth";
import type { Clinician } from "../types";
import { errorMessage } from "../useClinicActions";
import { CLINIC_KEYS } from "../useClinicData";
import { labelClass, selectClass } from "./formStyles";
import { InlineRetry } from "./QueryState";

/** The signed-in doctor's id, or "": an admin or manager holds every clinic permission without being the doctor, so they choose. */
export function useSignedInDoctor(): string {
  const { user, can } = useAuth();
  return user && can("clinic:doctor") && !can("clinic") ? user.id : "";
}

// Whose visit, prescription or order it is, from the clinic's own doctors.
export default function DoctorSelect({ id, value, onChange, label = "الطبيب *" }: {
  id: string;
  value: string;
  onChange: (doctorId: string) => void;
  label?: string;
}) {
  const query = useQuery<Clinician[]>({ queryKey: CLINIC_KEYS.clinicians, queryFn: () => api.get("/clinic/clinicians") });
  const doctors = (query.data ?? []).filter((d) => d.is_doctor);
  return (
    <div>
      <label htmlFor={id} className={labelClass}>{label}</label>
      <select id={id} required value={value} onChange={(e) => onChange(e.target.value)} className={selectClass}>
        <option value="">{query.isLoading ? "جارٍ التحميل..." : doctors.length ? "اختر الطبيب" : "لا يوجد أطباء مسجلون كمستخدمين"}</option>
        {doctors.map((d) => <option key={d.id} value={d.id}>{d.full_name}</option>)}
      </select>
      {query.isError && (
        <InlineRetry message={errorMessage(query.error, "تعذر تحميل قائمة الأطباء")} onRetry={() => void query.refetch()} />
      )}
    </div>
  );
}
