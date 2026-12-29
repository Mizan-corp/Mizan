import { type FormEvent, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button, Input, Modal } from "@/components/ui";
import { api } from "@/lib/api";
import { CLINIC_KEYS } from "../useClinicData";
import { useDebounced } from "../useDebounced";
import type { Page, Patient } from "../types";
import PickTime, { PICKED } from "./PickTime";
import type { DayDoctor, When } from "./types";
import { useChange } from "./useDay";
import { oclock, useSay } from "./words";

/** Someone at the desk (`now`), or an appointment: a name, a phone and which doctor. A name that has a file here offers it,
 *  so nobody gets a second one. */
export default function AddPerson({ now, waits, doctors, doctor, today, warehouse_id, onClose }: {
  now: boolean;
  waits: boolean;
  doctors: DayDoctor[];
  /** The doctor the list is filtered to. */
  doctor: string | null;
  today: string;
  warehouse_id: string | null | undefined;
  onClose: () => void;
}) {
  const { L } = useSay();
  const known = doctors.filter((d) => d.user_id);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [patient, setPatient] = useState<Pick<Patient, "id" | "full_name" | "phone"> | null>(null);
  const [to, setTo] = useState(known.length === 1 ? known[0].user_id : known.find((d) => d.user_id === doctor)?.user_id ?? null);
  const [at, setAt] = useState<When | null>(null);
  const [missing, setMissing] = useState(false);
  const typed = useDebounced((phone.trim().length > 4 ? phone : name).trim(), 300);
  const found = useQuery<Page<Patient>>({
    queryKey: [...CLINIC_KEYS.patients, "day", typed],
    queryFn: () => api.get("/clinic/patients", { search: typed, page_size: 4 }),
    enabled: !patient && typed.length > 1,
  });
  const files = !patient && typed.length > 1 ? found.data?.items ?? [] : [];
  const add = useChange(
    () => api.post("/clinic/day/people", {
      ...(patient ? { patient_id: patient.id } : { name: name.trim(), phone: phone.trim() }), doctor_user_id: to, at: now ? null : at, warehouse_id: warehouse_id || null,
    }),
    () => now ? (waits ? L("بقى في الانتظار", "Added to the waiting list") : L("اتضاف ليوم العيادة", "Added to today")) : L(`اتحجز ${oclock(at?.time ?? "")}`, `Booked for ${oclock(at?.time ?? "")}`),
    onClose,
  );
  const wrong = [
    !patient && !name.trim() && L("الاسم", "the name"),
    !patient && !phone.trim() && L("الموبايل", "the phone"),
    !to && L("الدكتور", "the doctor"),
    !now && !at && L("المعاد", "the time"),
  ].filter((w): w is string => !!w);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setMissing(!!wrong.length);
    if (!wrong.length && !add.isPending) add.mutate(undefined);
  };
  const title = now ? L("مريض من غير معاد", "Walk-in") : L("احجز معاد", "Book an appointment");

  return (
    <Modal open onClose={onClose} title={title}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        {patient ? (
          <div className="flex items-center justify-between gap-3 rounded-xl border border-line p-3">
            <span><strong className="block font-semibold">{patient.full_name}</strong><span dir="ltr" className="num text-sm text-muted">{patient.phone}</span></span>
            <Button type="button" variant="ghost" className="h-11 text-primary" onClick={() => setPatient(null)}>{L("حد تاني", "Someone else")}</Button>
          </div>
        ) : (
          <>
            <div>
              <label htmlFor="add-name" className="font-semibold">{L("الاسم", "Name")}</label>
              <Input id="add-name" autoFocus autoComplete="off" maxLength={128} value={name} onChange={(e) => setName(e.target.value)} className="mt-2 h-11" />
            </div>
            <div>
              <label htmlFor="add-phone" className="font-semibold">{L("الموبايل", "Phone")}</label>
              <Input id="add-phone" type="tel" dir="ltr" autoComplete="off" maxLength={32} value={phone} onChange={(e) => setPhone(e.target.value)} className="num mt-2 h-11 text-start" />
            </div>
            {!!files.length && (
              <div role="group" aria-label={L("ملفات موجودة هنا", "They have a file here")}>
                <p className="text-sm text-muted">{L("واحد من دول؟", "Is it one of these?")}</p>
                <ul className="mt-1 divide-y divide-line rounded-xl border border-line">
                  {files.map((p) => (
                    <li key={p.id}>
                      <button type="button" className="flex min-h-11 w-full items-center justify-between gap-3 px-3 py-2 text-start hover:bg-accent" onClick={() => setPatient(p)}>
                        <span className="font-semibold">{p.full_name}</span><span dir="ltr" className="num text-sm text-muted">{p.phone}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
        <div role="group" aria-labelledby="add-doctor">
          <h3 id="add-doctor" className="font-semibold">{L("لأنهي دكتور؟", "Which doctor?")}</h3>
          <div className="mt-2 flex flex-wrap gap-2">
            {known.map((d) => (
              <Button key={d.user_id} type="button" variant="outline" className={`h-11 font-normal ${PICKED}`} aria-pressed={to === d.user_id} onClick={() => { setTo(d.user_id); setAt(null); }}>{d.name}</Button>
            ))}
            {!known.length && <p className="text-sm">{L("مفيش دكتور ليه حساب هنا. ضيف دكتور من المستخدمين الأول.", "No doctor has an account here. Add one from Users first.")}</p>}
          </div>
        </div>
        {!now && to && (
          <div>
            <h3 className="mb-2 font-semibold">{L("امتى؟", "When?")}</h3>
            <PickTime key={to} id="add" doctor={to} doctorName={known.find((d) => d.user_id === to)?.name ?? ""} today={today} value={at} onPick={setAt} />
          </div>
        )}
        {missing && !!wrong.length && <p role="alert" className="text-sm text-destructive-ink">{L(`ناقص: ${wrong.join("، ")}.`, `Missing: ${wrong.join(", ")}.`)}</p>}
        <Button type="submit" className="h-12 w-full text-base font-semibold" disabled={add.isPending}>
          {now ? (waits ? L("ضيف للانتظار", "Add to the waiting list") : L("ضيف", "Add")) : at ? L(`احجز ${oclock(at.time)}`, `Book ${oclock(at.time)}`) : L("احجز", "Book")}
        </Button>
      </form>
    </Modal>
  );
}
