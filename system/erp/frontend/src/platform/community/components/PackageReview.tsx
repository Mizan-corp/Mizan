import { ShieldCheck } from "lucide-react";
import { Badge } from "@/components/kit/badge";
import { useErpText } from "@app/lib/erpStrings";
import "../communityStrings";

interface Scope { id: string; text: string; text_en?: string | null; new: boolean }
export interface Summary {
  id: string; name: string; version: string; developer: string; description: string;
  entities: { id: string; name: string; fields: number }[]; scopes: Scope[];
  permissions: { id: string; name: string }[]; sends_to: string | null; installed_version: string | null;
}

/** "حقل واحد", "حقلان", "3 حقول", "11 حقلًا". */
function fieldCount(n: number): string {
  if (n === 1) return "حقل واحد";
  if (n === 2) return "حقلان";
  if (n >= 3 && n <= 10) return `${n} حقول`;
  return `${n} حقلًا`;
}

/** What a community module adds and may access, and the owner's agreement: shown before installing
 * from a file and from the store (#105). */
export function PackageReview({ summary, agreed, onAgree }: { summary: Summary; agreed: boolean; onAgree: (v: boolean) => void }) {
  const { t, tf, en, named } = useErpText();
  return (
    <>
      <p className="text-muted-foreground">
        {tf("من {who} · الإصدار {version}", { who: summary.developer, version: summary.version })}
        {summary.installed_version && ` (${tf("عندك دلوقتي {version}", { version: summary.installed_version })})`}
      </p>
      {summary.description && <p>{summary.description}</p>}
      <div>
        <p className="mb-1 font-semibold">{t("بتضيف")}</p>
        <ul className="list-disc ps-5 text-muted-foreground">
          {summary.entities.map((e) => <li key={e.id}>{tf("سجلات «{name}» ({fields})", { name: e.name, fields: en ? `${e.fields} ${e.fields === 1 ? "field" : "fields"}` : fieldCount(e.fields) })}</li>)}
        </ul>
      </div>
      <div className="rounded-lg border border-line p-3">
        <p className="mb-1.5 flex items-center gap-1.5 font-semibold"><ShieldCheck className="size-4 text-primary" /> {t("محتاجة توصل لـ")}</p>
        {summary.scopes.length ? (
          <ul className="space-y-1">
            {summary.scopes.map((s) => (
              <li key={s.id} className="flex items-center gap-2">
                <span>• {named(s.text, s.text_en)}</span>
                {s.new && <Badge variant="warning">{t("جديد")}</Badge>}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-muted-foreground">{t("سجلاتها هي بس، ومش بتشوف بياناتك التانية.")}</p>
        )}
        {summary.sends_to && (
          <p className="mt-2 text-xs text-muted-foreground">
            {t("بتبعت اللي بيحصل لسيرفر المطوّر:")} <span className="code" dir="ltr">{summary.sends_to}</span>
          </p>
        )}
      </div>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1 size-4" checked={agreed} onChange={(e) => onAgree(e.target.checked)} />
        <span>{t("موافق على اللي هتوصله، وواثق في اللي عملها.")}</span>
      </label>
    </>
  );
}
