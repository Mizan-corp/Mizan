import { useQuery } from "@tanstack/react-query";
import type { SettingsViewProps } from "@app/framework/settings/types";
import { api } from "@/lib/api";
import { useText } from "../strings";

/** `records`: what the shop's answer is now (null: it never gave one). `then`: what the other one would do to its months. */
interface Said { records: boolean | null; then: { ar: string; en: string } | null }

/** Under «المحل بيسجّل حضور؟», when the answer is changed and before it is saved: which months it changes, and which stay. */
export default function Turning({ values }: SettingsViewProps) {
  const { L } = useText();
  const said = useQuery({ queryKey: ["hr-attendance", "turning"], queryFn: () => api.get<Said>("/hr/attendance/turning") }).data;
  const answer = values["hr.records_attendance"];
  if (!said?.then || !answer || answer === (said.records ? "yes" : "no")) return null;
  return <p role="status" className="px-1 text-sm leading-relaxed">{L(said.then.ar, said.then.en)}</p>;
}
