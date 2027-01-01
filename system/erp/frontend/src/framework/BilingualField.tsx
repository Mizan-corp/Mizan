// One form control for a record's Arabic and English (E1-06, ERP-GAPS G5): the two side by side
// where the control has the room (stacked on a phone or in a narrow column), each in its own
// direction and language. The Arabic is the record's own
// value; the English is optional, and the English site shows the Arabic where it is empty
// (ADR-021 D11). `rich` edits HTML the server sanitizes (app/framework/rich_text.py).
import { useEffect, useRef } from "react";
import type { ReactNode } from "react";
import { Bold, Italic, List, ListOrdered } from "lucide-react";
import { Input } from "@/components/ui";
import { Textarea } from "@/components/kit/textarea";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "./formStrings";

export type Bilingual = { ar: string; en: string };
type Lang = keyof Bilingual;
const SIDES: { lang: Lang; dir: "rtl" | "ltr"; tag: string }[] = [
  { lang: "ar", dir: "rtl", tag: "عربي" },
  { lang: "en", dir: "ltr", tag: "إنجليزي (اختياري)" },
];

export function BilingualField({ id, label, value, onChange, kind = "text", required = false, maxLength, ariaLabels, disabled, autoFocus, controlClassName }: {
  /** The Arabic control's id (a form label's htmlFor); the English one is `${id}_en`. */
  id: string;
  /** Shown above both; leave it out where the form draws the field's label itself. */
  label?: string;
  value: Bilingual;
  onChange: (value: Bilingual) => void;
  kind?: "text" | "textarea" | "rich";
  required?: boolean;
  maxLength?: number;
  ariaLabels?: Bilingual;
  disabled?: boolean;
  /** Focus the Arabic control when the form opens. */
  autoFocus?: boolean;
  /** Added to each line or paragraph control, to match a screen's own inputs. */
  controlClassName?: string;
}) {
  const name = label ?? "";
  const { t, tf } = useErpText();
  return (
    <div className="@container flex min-w-0 flex-col gap-1.5">
      {label && <span className="text-xs font-semibold">{label}{required && " *"}</span>}
      <div className="grid min-w-0 grid-cols-1 gap-2 @md:grid-cols-2">
        {SIDES.map(({ lang, dir, tag }) => {
          const props = {
            id: lang === "ar" ? id : `${id}_${lang}`, lang, dir,
            "aria-label": ariaLabels?.[lang] ?? tf(lang === "ar" ? "{name} بالعربي" : "{name} بالإنجليزي", { name }).trim(),
            value: value[lang], disabled,
            onValue: (v: string) => onChange({ ...value, [lang]: v }),
          };
          let control: ReactNode;
          if (kind === "rich") control = <RichTextInput {...props} />;
          else if (kind === "textarea") {
            control = <Textarea id={props.id} lang={lang} dir={dir} aria-label={props["aria-label"]} rows={3} maxLength={maxLength}
                                required={required && lang === "ar"} disabled={disabled} value={value[lang]} className={controlClassName}
                                onChange={(e) => props.onValue(e.target.value)} />;
          } else {
            control = <Input id={props.id} lang={lang} dir={dir} aria-label={props["aria-label"]} maxLength={maxLength} autoFocus={autoFocus && lang === "ar"}
                             required={required && lang === "ar"} disabled={disabled} value={value[lang]} className={controlClassName}
                             onChange={(e) => props.onValue(e.target.value)} />;
          }
          return (
            <div key={lang} className="flex min-w-0 flex-col gap-1">
              <span className="text-[11px] text-muted-foreground" aria-hidden="true">{t(tag)}</span>
              {control}
            </div>
          );
        })}
      </div>
    </div>
  );
}

const TOOLS = [
  { command: "bold", label: "عريض", Icon: Bold },
  { command: "italic", label: "مائل", Icon: Italic },
  { command: "insertUnorderedList", label: "قائمة نقاط", Icon: List },
  { command: "insertOrderedList", label: "قائمة مرقمة", Icon: ListOrdered },
] as const;

function escapeHtml(text: string): string {
  return text.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

const WRITTEN: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&nbsp;": " " };
/** One line typed here with no marks is stored as the browser writes it (framework/rich_text.py reads it the same). */
const typed = (text: string): string => text.replace(/&(?:amp|lt|gt|nbsp);/g, (written) => WRITTEN[written]!);

/** What the editor shows: HTML as it is; plain text (written before the editor) as its lines. */
function toEditable(value: string): string {
  if (/<\/?[a-z][a-z0-9]*(\s[^<>]*)?\/?>/i.test(value)) return value;
  return typed(value).split("\n").filter((line) => line.trim()).map((line) => `<p>${escapeHtml(line.trim())}</p>`).join("");
}

function RichTextInput({ id, lang, dir, value, onValue, disabled, ...rest }: {
  id: string; lang: Lang; dir: "rtl" | "ltr"; value: string; onValue: (v: string) => void; disabled?: boolean; "aria-label": string;
}) {
  const { t, tf } = useErpText();
  const box = useRef<HTMLDivElement>(null);
  const last = useRef<string | null>(null);
  // Only a value from outside (open another record, clear the form) replaces the content, so the
  // caret never jumps while typing.
  useEffect(() => {
    if (box.current && value !== last.current) {
      box.current.innerHTML = toEditable(value);
      last.current = value;
    }
  }, [value]);
  const report = () => {
    const el = box.current;
    if (!el) return;
    const next = (el.textContent ?? "").trim() ? el.innerHTML : "";
    last.current = next;
    onValue(next);
  };
  const run = (command: string) => {
    box.current?.focus();
    document.execCommand?.("defaultParagraphSeparator", false, "p");
    document.execCommand?.(command, false);
    report();
  };
  return (
    <div className={cn("rounded-md border border-input bg-card shadow-xs focus-within:border-ring focus-within:ring-[3px] focus-within:ring-ring/30",
                       disabled && "opacity-50")}>
      <div className="flex gap-0.5 border-b border-input px-1 py-0.5" role="toolbar" aria-label={tf("{name}: تنسيق", { name: rest["aria-label"] })}>
        {TOOLS.map(({ command, label, Icon }) => (
          <button key={command} type="button" aria-label={t(label)} title={t(label)} disabled={disabled}
                  className="inline-flex size-7 items-center justify-center rounded text-muted-foreground hover:bg-muted hover:text-foreground max-sm:size-11"
                  onMouseDown={(e) => e.preventDefault()} onClick={() => run(command)}>
            <Icon className="size-4" />
          </button>
        ))}
      </div>
      <div ref={box} id={id} role="textbox" aria-multiline="true" aria-label={rest["aria-label"]} lang={lang} dir={dir}
           contentEditable={!disabled} suppressContentEditableWarning
           className="min-h-24 px-3 py-2 text-sm outline-none [&_ol]:list-decimal [&_ol]:ps-5 [&_p]:my-1 [&_ul]:list-disc [&_ul]:ps-5"
           onInput={report} onBlur={report}
           onPaste={(e) => {
             // Pasted pages bring their styles and scripts: only the text comes in.
             e.preventDefault();
             document.execCommand?.("insertText", false, e.clipboardData.getData("text/plain"));
             report();
           }} />
    </div>
  );
}
