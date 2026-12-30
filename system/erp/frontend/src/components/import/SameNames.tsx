import { useI18nStore } from "@/i18n";
import type { ImportAsNew, SameName } from "./importApi";

const EXAMPLES = 3;

type Text = [string, string];
interface Kind { unclear: boolean; title: Text; about: Text; stay: [Text, Text]; add: [Text, Text] }

const KINDS: Kind[] = [
  {
    unclear: false,
    title: ["أصناف من غير باركود، واسمها موجود عندك", "Products without a barcode whose name is already there"],
    about: ["لقيناها بالاسم. هي نفس الأصناف؟", "They were found by their name. Are they the same products?"],
    stay: [["أيوه، نفس الأصناف", "Yes, the same products"],
           ["مش هتتكرر، والرصيد الافتتاحي المسجل مش هيتضاف تاني", "They aren't added again, nor is opening stock already recorded"]],
    add: [["لا، أصناف تانية بنفس الاسم", "No, other products with the same name"],
          ["هتتضاف أصناف جديدة برصيدها الافتتاحي", "They are added as new products, with their opening stock"]],
  },
  {
    unclear: true,
    title: ["أسماء متكررة من غير باركود", "Repeated names without a barcode"],
    about: ["الاسم متكرر في الملف أو عندك، فمش واضح السطر ده أنهي صنف.", "The name is repeated in the file or among your products, so it isn't clear which product each row is."],
    stay: [["سيبها برّه", "Leave them out"],
           ["اكتب لكل صنف باركود أو اسم مختلف وارفعها تاني", "Give each product a barcode or its own name, then upload them again"]],
    add: [["ضيف كل سطر صنف جديد", "Add each row as a new product"],
          ["برصيده الافتتاحي", "With its opening stock"]],
  },
];

/** Rows without a barcode whose name is there already, or is in the file more than once: what they are is asked
 * once for each of the two kinds. Until the person says, nothing is added a second time. */
export function SameNames({ rows, asNew, disabled, onAnswer }: {
  rows: SameName[]; asNew: ImportAsNew; disabled: boolean; onAnswer: (next: ImportAsNew) => void;
}) {
  const en = useI18nStore((s) => s.locale) === "en";
  const t = ([ar, english]: Text) => (en ? english : ar);
  return KINDS.map((kind) => {
    const mine = rows.filter((r) => r.unclear === kind.unclear);
    if (!mine.length) return null;
    const added = mine.every((r) => asNew[r.line] === r.seen);
    const answer = (add: boolean) => {
      const next = { ...asNew };
      for (const r of mine) {
        if (add) next[r.line] = r.seen;
        else delete next[r.line];
      }
      onAnswer(next);
    };
    const name = kind.unclear ? "import-unclear-names" : "import-same-names";
    return (
      <fieldset key={name} disabled={disabled} className="flex flex-col gap-2 rounded-xl border border-line p-3 text-sm">
        <legend className="px-1 font-bold">
          {t(kind.title)} <span className="font-medium text-muted-foreground">({mine.length === 1 ? t(["سطر واحد", "1 row"]) : t([`${mine.length} سطر`, `${mine.length} rows`])})</span>
        </legend>
        <p className="text-xs text-muted-foreground">{t(kind.about)}</p>
        <ul className="flex flex-col gap-0.5 text-xs text-muted-foreground">
          {mine.slice(0, EXAMPLES).map((r) => (
            <li key={r.line}>{t([`السطر ${r.line}: `, `Line ${r.line}: `])}<bdi className="font-medium text-foreground">{r.name}</bdi></li>
          ))}
          {mine.length > EXAMPLES && <li>{t([`و${mine.length - EXAMPLES} كمان`, `and ${mine.length - EXAMPLES} more`])}</li>}
        </ul>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {([[false, kind.stay], [true, kind.add]] as const).map(([add, [label, help]]) => (
            <label key={String(add)} className="flex cursor-pointer items-start gap-2 rounded-lg border border-line p-3 has-checked:border-primary has-checked:bg-primary/5">
              <input type="radio" name={name} className="mt-1 accent-primary" checked={added === add} onChange={() => answer(add)} />
              <span className="flex min-w-0 flex-col gap-1">
                <span className="font-medium">{t(label)}</span>
                <span className="text-xs text-muted-foreground">{t(help)}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
    );
  });
}
