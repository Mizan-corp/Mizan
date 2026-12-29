import { useI18nStore } from "@/i18n";
import type { DecimalMark, ImportNumbers, NumberQuestion } from "./importApi";

const MARKS: [DecimalMark, string, string][] = [
  ["dot", "الفاصلة بتفصل الألوف", "The comma separates thousands"],
  ["comma", "الفاصلة علامة عشرية", "The comma is the decimal point"],
];

/** Columns with numbers like "1,500", which are 1500 or 1.5: what each choice makes of the sheet's own numbers.
 * Nothing is picked beforehand. */
export function NumberQuestions({ questions, answers, disabled, onAnswer }: {
  questions: NumberQuestion[]; answers: ImportNumbers; disabled: boolean; onAnswer: (key: string, mark: DecimalMark) => void;
}) {
  const en = useI18nStore((s) => s.locale) === "en";
  const L = (ar: string, english: string) => (en ? english : ar);
  return questions.map((q) => {
    const label = L(`«${q.label}»`, `“${q.label_en}”`);
    return (
      <fieldset key={q.key} disabled={disabled} className="flex flex-col gap-2 rounded-xl border border-line p-3 text-sm">
        <legend className="px-1 font-bold">{L(`أرقام ${label} بتتقري إزاي؟`, `How are the numbers in ${label} read?`)}</legend>
        <p className="text-xs text-muted-foreground">
          {q.count === 1
            ? L("في العمود ده رقم بيتقري بطريقتين. اختار الصح.", "This column has a number that can be read two ways. Choose the right one.")
            : L(`في العمود ده أرقام بتتقري بطريقتين (${q.count}). اختار الصح مرة واحدة للعمود كله.`, `This column has numbers that can be read two ways (${q.count}). Choose once for the whole column.`)}
        </p>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {MARKS.map(([mark, ar, english]) => (
            <label key={mark} className="flex cursor-pointer items-start gap-2 rounded-lg border border-line p-3 has-checked:border-primary has-checked:bg-primary/5">
              <input type="radio" name={`import-numbers-${q.key}`} className="mt-1 accent-primary" checked={(answers[q.key] ?? q.answer) === mark} onChange={() => onAnswer(q.key, mark)} />
              <span className="flex min-w-0 flex-col gap-1">
                <span className="font-medium">{L(ar, english)}</span>
                {q.examples.map((e) => (
                  <span key={e.line} className="text-xs text-muted-foreground">
                    {L(`السطر ${e.line}: `, `Line ${e.line}: `)}
                    <bdi className="num">{e.text}</bdi> {L("يعني", "is")} <bdi className="num font-semibold text-foreground">{e[mark]}</bdi>
                  </span>
                ))}
              </span>
            </label>
          ))}
        </div>
      </fieldset>
    );
  });
}
