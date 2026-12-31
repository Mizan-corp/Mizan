// The guide's text: headings, bold, two kinds of list and links. It edits HTML the server cuts down to what the
// website draws (framework/rich_text.py).
import { useEffect, useRef, useState } from "react";
import { Bold, Heading, Link2, List, ListOrdered } from "lucide-react";
import { Button } from "@/components/kit/button";
import { Input } from "@/components/kit/input";
import { cn } from "@/lib/utils";
import { useErpText } from "@app/lib/erpStrings";
import "../guidesStrings";
import { bare, linkOf, type Side } from "../lib";

const TOOLS = [
  { does: "heading", label: "عنوان جوه الكلام", Icon: Heading },
  { does: "bold", label: "تقيل", Icon: Bold },
  { does: "insertUnorderedList", label: "نقط", Icon: List },
  { does: "insertOrderedList", label: "خطوات مرقّمة", Icon: ListOrdered },
  { does: "link", label: "لينك", Icon: Link2 },
] as const;
const HINT: Record<Side, string> = { ar: "اكتبه زي ما بتشرح للزبون قدامك.", en: "Write it the way you'd explain it to a customer." };
const run = (command: string, value?: string) => { document.execCommand?.(command, false, value); };

export default function BodyEditor({ id, side, value, onChange, labelledBy, describedBy, invalid }: {
  id: string; side: Side; value: string; onChange: (html: string) => void; labelledBy: string; describedBy?: string; invalid?: boolean;
}) {
  const { t } = useErpText();
  const box = useRef<HTMLDivElement>(null);
  const last = useRef<string | null>(null);
  const drawn = useRef<string | null>(null); // the value as the browser writes it, so a visit with no change isn't one
  const picked = useRef<Range | null>(null);
  const [link, setLink] = useState<{ text: string; bad: boolean } | null>(null);

  // Only a value from outside (another language, a discarded change) replaces the content, so the caret never
  // jumps while typing.
  useEffect(() => {
    if (box.current && value !== last.current) {
      box.current.innerHTML = value;
      last.current = value;
      drawn.current = box.current.innerHTML;
    }
  }, [value]);

  const report = () => {
    const el = box.current;
    if (!el || el.innerHTML === drawn.current) return;
    drawn.current = null;
    const next = bare(el.innerHTML) ? el.innerHTML : "";
    if (!next && el.innerHTML) el.innerHTML = "";
    if (next === last.current) return;
    last.current = next;
    onChange(next);
  };
  const press = (does: (typeof TOOLS)[number]["does"]) => {
    box.current?.focus();
    run("defaultParagraphSeparator", "p");
    if (does === "link") {
      const chosen = window.getSelection();
      picked.current = chosen?.rangeCount ? chosen.getRangeAt(0).cloneRange() : null;
      setLink({ text: "", bad: false });
      return;
    }
    if (does === "heading") run("formatBlock", document.queryCommandValue?.("formatBlock") === "h3" ? "p" : "h3");
    else run(does);
    report();
  };
  const addLink = () => {
    const href = linkOf(link?.text ?? "");
    if (!href) { setLink({ text: link?.text ?? "", bad: true }); return; }
    box.current?.focus();
    const chosen = window.getSelection();
    if (picked.current && chosen) { chosen.removeAllRanges(); chosen.addRange(picked.current); }
    if (picked.current?.collapsed ?? true) run("insertHTML", `<a href="${href.replace(/"/g, "%22")}">${href.replace(/&/g, "&amp;").replace(/</g, "&lt;")}</a>`);
    else run("createLink", href);
    setLink(null);
    report();
  };

  return (
    <div className={cn("overflow-hidden rounded-lg border bg-card focus-within:border-ring focus-within:ring-3 focus-within:ring-ring/30", invalid ? "border-destructive" : "border-input")}>
      <div className="flex gap-0.5 border-b border-border px-1.5 py-1" role="toolbar" aria-label={t("شكل الكلام")}>
        {TOOLS.map(({ does, label, Icon }) => (
          <Button key={does} type="button" variant="ghost" size="icon-lg" className="text-muted-foreground pointer-coarse:size-11" aria-label={t(label)} title={t(label)}
                  onMouseDown={(e) => e.preventDefault()} onClick={() => press(does)}>
            <Icon className="size-4.5" aria-hidden />
          </Button>
        ))}
      </div>
      {link && (
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-secondary/40 px-3 py-2">
          <Input autoFocus dir="ltr" value={link.text} aria-label={t("حط اللينك")} aria-invalid={link.bad} placeholder="https://" className="h-9 min-w-0 flex-1 pointer-coarse:h-11"
                 onChange={(e) => setLink({ text: e.target.value, bad: false })}
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addLink(); } else if (e.key === "Escape") { e.stopPropagation(); setLink(null); box.current?.focus(); } }} />
          <Button type="button" variant="outline" className="h-9 pointer-coarse:h-11" onClick={addLink}>{t("حطه")}</Button>
          {link.bad && <p role="alert" className="w-full text-[13px] text-destructive-ink">{t("ده مش لينك")}</p>}
        </div>
      )}
      <div ref={box} id={id} role="textbox" aria-multiline="true" aria-labelledby={labelledBy} aria-describedby={describedBy} aria-invalid={invalid} lang={side} dir={side === "ar" ? "rtl" : "ltr"}
           contentEditable suppressContentEditableWarning data-hint={HINT[side]}
           className="min-h-56 px-3.5 py-3 text-[15px] leading-relaxed outline-none empty:before:text-muted-foreground empty:before:content-[attr(data-hint)] max-sm:text-base [&_a]:text-primary [&_a]:underline [&_h3]:mt-3 [&_h3]:mb-1 [&_h3]:font-semibold [&_li]:my-0.5 [&_ol]:my-2 [&_ol]:list-decimal [&_ol]:ps-6 [&_p]:my-1.5 [&_ul]:my-2 [&_ul]:list-disc [&_ul]:ps-6"
           onInput={report} onBlur={report}
           onPaste={(e) => {
             // Pasted pages bring their styles and scripts: only the text comes in.
             e.preventDefault();
             run("insertText", e.clipboardData.getData("text/plain"));
             report();
           }} />
    </div>
  );
}
