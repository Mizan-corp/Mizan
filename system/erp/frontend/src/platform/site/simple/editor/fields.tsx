// One control for each kind of field a section type declares (sections/kinds.py), Arabic and English side by side.
// Nothing here knows a section type: names, limits and options come with the field (GET /site/sections).
import { createContext, useContext, useEffect, useId, useRef, useState, type ReactNode } from 'react';
import { mediaClient, type MediaItem } from '../../studio/mediaLibrary';
import { SiteApiError } from '../../studio/sitePages';
import { NOT_A_PICTURE, opensAsPicture } from '@app/lib/pictures';
import { t, tf } from '../simpleStrings';
import LinkField from './LinkField';
import type { FindRecords } from './api';
import { newId, pick, withField, withWords, type Binding, type Field, type Lang, type Offer, type Slot, type Words } from './document';
import RecordsField from './RecordsField';

/** What every field needs to know of the screen it is on. */
export const FormContext = createContext<{
  ui: Lang; languages: Lang[]; icons: Record<string, string>; photo: (file: string) => string; where: (link: Link) => string;
  pages: [id: string, title: string][]; sections: [id: string, title: string][];
  offers: Offer[]; records: FindRecords;
  writing: (lang: Lang) => void; // he writes in this language: the page beside the form shows it
}>({ ui: 'ar', languages: ['ar', 'en'], icons: {}, photo: (file) => file, where: () => '', pages: [], sections: [], offers: [], records: async () => ({ offered: false, items: [] }), writing: () => {} });

/** Where the section being edited takes its records from (SectionType.data), for the lists whose items have their own. */
export const SlotsContext = createContext<{ slots: Record<string, Slot>; data: Record<string, unknown>; put: (key: string, binding: Binding | undefined) => void }>({ slots: {}, data: {}, put: () => undefined });

/** The records of the section itself (`under` empty) or of one item of a list (`under`: `<list>.<item id>`). */
export function SlotFields({ under = '' }: { under?: string }) {
  const { slots, data, put } = useContext(SlotsContext);
  const [list, item] = under.split('.');
  return Object.entries(slots).filter(([key]) => (under ? key.startsWith(`${list}.*.`) : !key.includes('*'))).map(([key, slot]) => {
    const own = key.replace('*', item ?? '');
    return <RecordsField key={own} slot={slot} value={data[own] as Binding | undefined} onChange={(binding) => put(own, binding)} />;
  });
}

export type Link = { label?: Words; to: { kind: string; [key: string]: unknown }; style?: string };
type Photo = { file: string; kind: string; focal?: [number, number]; alt?: Words; by_lang?: unknown };
type Item = Record<string, unknown> & { id: string };
export type Props = { name: string; field: Field; value: unknown; onChange: (next: unknown) => void; path: string };

export const LANGUAGE: Record<Lang, string> = { ar: 'عربي', en: 'English' };

export function useLabel(name: string, field: Field): string {
  const { ui } = useContext(FormContext);
  return pick(field['x-label'], ui) || t(name);
}

/** The field's name over one box per language of the site. */
function PerLanguage({ label, field, children }: { label: string; field: Field; children: (lang: Lang, labelledBy: string) => ReactNode }) {
  const { languages, writing } = useContext(FormContext);
  const id = useId();
  return (
    <div className="se-field" role="group" aria-labelledby={id}>
      <span className="se-label" id={id}>{label}{field['x-required'] && <i aria-hidden="true" title={t('لازم يتكتب')}> *</i>}</span>
      <div className={languages.length > 1 ? 'se-pair' : undefined}>
        {languages.map((lang) => (
          <div key={lang} className="se-lang" onInput={() => writing(lang)}>
            {languages.length > 1 && <small id={`${id}-${lang}`}>{LANGUAGE[lang]}</small>}
            {children(lang, languages.length > 1 ? `${id} ${id}-${lang}` : id)}
          </div>
        ))}
      </div>
    </div>
  );
}

function Count({ length, max }: { length: number; max?: number }) {
  if (!max || length < max * 0.8) return null;
  return <small className={length > max ? 'se-count is-over' : 'se-count'} dir="ltr">{length}/{max}</small>;
}

export function TextField({ name, field, value, onChange }: Props) {
  const words = value as Words | undefined, max = field['x-max'];
  return (
    <PerLanguage label={useLabel(name, field)} field={field}>
      {(lang, by) => (
        <>
          <textarea className="se-input" rows={1} dir={lang === 'ar' ? 'rtl' : 'ltr'} lang={lang} aria-labelledby={by} value={words?.[lang] ?? ''}
            aria-invalid={!!max && (words?.[lang]?.length ?? 0) > max}
            onChange={(e) => onChange(withWords(words, lang, e.target.value.replace(/\s*\n\s*/g, ' ')))} />
          <Count length={words?.[lang]?.length ?? 0} max={max} />
        </>
      )}
    </PerLanguage>
  );
}

const MARKS = [['bold', 'b', 'خط تقيل', 'B'], ['italic', 'i', 'مايل', 'I'], ['insertUnorderedList', 'ul', 'قايمة نقط', '•'], ['insertOrderedList', 'ol', 'قايمة أرقام', '1.']] as const;

/** Text with bold, italics and, where the field takes them, lists. The server keeps only what the field allows. */
function RichBox({ lang, labelledBy, html, marks, onChange }: { lang: Lang; labelledBy: string; html: string; marks: string[]; onChange: (html: string) => void }) {
  const box = useRef<HTMLDivElement | null>(null);
  const [on, setOn] = useState(false);
  // The box is the browser's while it is typed in; anything else (undo, another section) is put in it.
  useEffect(() => { if (box.current && box.current.innerHTML !== html) box.current.innerHTML = html; }, [html]);
  const read = () => {
    const el = box.current;
    if (el) onChange(el.textContent?.trim() ? el.innerHTML.replace(/<div>/g, '<p>').replace(/<\/div>/g, '</p>') : '');
  };
  return (
    <div className="se-rich" onFocus={() => setOn(true)} onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget)) setOn(false); }}>
      <div ref={box} className="se-input se-rich-text" contentEditable suppressContentEditableWarning role="textbox" aria-multiline="true" tabIndex={0}
        dir={lang === 'ar' ? 'rtl' : 'ltr'} lang={lang} aria-labelledby={labelledBy} onInput={read}
        onFocus={() => document.execCommand('defaultParagraphSeparator', false, 'p')}
        onPaste={(e) => { e.preventDefault(); document.execCommand('insertText', false, e.clipboardData.getData('text/plain')); }} />
      {on && (
        <div className="se-marks" role="toolbar" aria-label={t('شكل الكلام')}>
          {MARKS.filter(([, tag]) => marks.includes(tag)).map(([command, tag, says, sign]) => (
            <button key={tag} type="button" title={t(says)} aria-label={t(says)} onMouseDown={(e) => e.preventDefault()}
              onClick={() => { box.current?.focus(); document.execCommand(command); read(); }}><span aria-hidden="true" className={`is-${tag}`}>{sign}</span></button>
          ))}
        </div>
      )}
    </div>
  );
}

function RichField({ name, field, value, onChange }: Props) {
  const words = value as Words | undefined;
  return (
    <PerLanguage label={useLabel(name, field)} field={field}>
      {(lang, by) => <RichBox lang={lang} labelledBy={by} html={words?.[lang] ?? ''} marks={field['x-marks'] ?? []} onChange={(html) => onChange(withWords(words, lang, html))} />}
    </PerLanguage>
  );
}

const optionName = (names: Record<string, Words> | undefined, option: string | number, ui: Lang) => pick(names?.[String(option)], ui) || String(option);

export function ChoiceField({ name, field, value, onChange }: Props) {
  const { ui } = useContext(FormContext);
  const options = field.enum ?? [], chosen = value ?? field.default, id = useId();
  const say = (option: string | number) => (typeof option === 'number' ? option.toLocaleString(ui === 'ar' ? 'ar-EG' : 'en') : optionName(field['x-names'], option, ui));
  return (
    <div className="se-field" role="group" aria-labelledby={id}>
      <span className="se-label" id={id}>{useLabel(name, field)}</span>
      <div className="se-options">
        {options.map((option) => (
          <button key={option} type="button" aria-pressed={chosen === option} className={field['x-kind'] === 'surface' ? `se-option is-surface-${option}` : 'se-option'}
            onClick={() => onChange(option)}>{say(option)}</button>
        ))}
      </div>
    </div>
  );
}

export function BoolField({ name, field, value, onChange }: Props) {
  return (
    <label className="se-check">
      <input type="checkbox" checked={(value ?? field.default) === true} onChange={(e) => onChange(e.target.checked)} />
      <span>{useLabel(name, field)}</span>
    </label>
  );
}

/** Some of a fixed set, in the order the page shows them. */
function OptionsField({ name, field, value, onChange }: Props) {
  const { ui } = useContext(FormContext);
  const chosen = Array.isArray(value) ? (value as string[]) : [], options = field.items?.enum ?? [], id = useId();
  return (
    <div className="se-field" role="group" aria-labelledby={id}>
      <span className="se-label" id={id}>{useLabel(name, field)}</span>
      <div className="se-options">
        {[...chosen, ...options.filter((o) => !chosen.includes(o))].map((option) => (
          <button key={option} type="button" aria-pressed={chosen.includes(option)} className="se-option"
            onClick={() => onChange(chosen.includes(option) ? chosen.filter((o) => o !== option) : [...chosen, option])}>{optionName(field.items?.['x-names'], option, ui)}</button>
        ))}
      </div>
    </div>
  );
}

function IconField({ name, field, value, onChange }: Props) {
  const { icons } = useContext(FormContext);
  const label = useLabel(name, field), id = useId();
  return (
    <details className="se-field se-icons">
      <summary aria-label={label}><span className="se-label" id={id}>{label}</span>
        <span className="se-icon" dangerouslySetInnerHTML={{ __html: icons[String(value)] ?? '' }} />{!value && <small>{t('من غير')}</small>}</summary>
      <div className="se-icon-grid" role="group" aria-labelledby={id}>
        {!field['x-required'] && <button type="button" aria-pressed={!value} onClick={() => onChange(undefined)}>{t('من غير')}</button>}
        {(field.enum ?? []).map((icon) => (
          <button key={icon} type="button" aria-pressed={value === icon} aria-label={String(icon)} title={String(icon)} onClick={() => onChange(icon)}
            dangerouslySetInnerHTML={{ __html: icons[String(icon)] ?? '' }} />
        ))}
      </div>
    </details>
  );
}

function PhotoField({ name, field, value, onChange }: Props) {
  const { photo } = useContext(FormContext);
  const now = value as Photo | undefined, label = useLabel(name, field), id = useId();
  const [busy, setBusy] = useState(false), [wrong, setWrong] = useState('');
  async function upload(file: File | undefined) {
    if (!file) return;
    setWrong('');
    if (!(await opensAsPicture(file))) return setWrong(t(NOT_A_PICTURE));
    setBusy(true);
    try {
      const kept = (await mediaClient()!.upload(file)) as MediaItem;
      onChange({ file: kept.url, kind: 'image', ...(now?.alt ? { alt: now.alt } : {}) });
    } catch (error) {
      setWrong(error instanceof SiteApiError && error.detail ? error.detail : t('الصورة ما اترفعتش. حاول تاني.'));
    } finally {
      setBusy(false);
    }
  }
  const [x, y] = now?.focal ?? [0.5, 0.5];
  return (
    <div className="se-field" role="group" aria-labelledby={id}>
      <span className="se-label" id={id}>{label}</span>
      {now && (
        <>
          <button type="button" className="se-photo" aria-label={t('أهم حتة في الصورة: دوس عليها عشان تفضل ظاهرة')} title={t('أهم حتة في الصورة: دوس عليها عشان تفضل ظاهرة')}
            onClick={(e) => {
              const box = e.currentTarget.getBoundingClientRect();
              if (e.detail) onChange({ ...now, focal: [e.clientX - box.left, e.clientY - box.top].map((n, i) => Math.round(Math.min(1, Math.max(0, n / (i ? box.height : box.width))) * 100) / 100) });
            }}>
            <img src={photo(now.file)} alt="" /><i aria-hidden="true" style={{ left: `${x * 100}%`, top: `${y * 100}%` }} />
          </button>
          <TextField name="alt" field={{ 'x-kind': 'text', 'x-max': 200, 'x-label': { ar: 'الصورة فيها إيه؟ (للي ما يقدرش يشوفها ولجوجل)', en: 'What is in the photo? (for those who can’t see it, and Google)' } }}
            value={now.alt} onChange={(alt) => onChange(withField({ ...now }, 'alt', alt))} path="" />
        </>
      )}
      <div className="se-row">
        <label className="mz-btn ghost se-upload">{busy ? t('بنرفع الصورة…') : now ? t('غيّر الصورة') : t('ارفع صورة')}
          <input type="file" accept="image/jpeg,image/png,image/gif,image/webp" disabled={busy} onChange={(e) => { void upload(e.target.files?.[0]); e.target.value = ''; }} /></label>
        {now && !field['x-required'] && <button type="button" className="se-text-button" onClick={() => onChange(undefined)}>{t('شيل الصورة')}</button>}
      </div>
      {wrong && <p className="se-wrong" role="alert">{wrong}</p>}
    </div>
  );
}

/** Items the owner adds, orders and takes away: questions, cards, buttons. */
function ListField({ name, field, value, onChange, path }: Props) {
  const { ui } = useContext(FormContext);
  const items = (Array.isArray(value) ? value : []) as Item[], label = useLabel(name, field), id = useId();
  const fields = field.items?.properties ?? {}, order = (field['x-order'] ?? Object.keys(fields)).filter((n) => n !== 'id');
  const [open, setOpen] = useState<string | null>(null);
  const says = (item: Item, n: number) => {
    for (const key of order) {
      const kind = fields[key]?.['x-kind'], inner = item[key];
      const words = kind === 'link' ? (inner as Link | undefined)?.label : kind === 'text' || kind === 'rich_text' ? (inner as Words | undefined) : undefined;
      const text = pick(words, ui).replace(/<[^>]+>/g, ' ').trim();
      if (text) return text;
    }
    return tf('رقم {n}', { n: (n + 1).toLocaleString(ui === 'ar' ? 'ar-EG' : 'en') });
  };
  const place = (from: number, to: number) => { const next = [...items]; next.splice(to, 0, ...next.splice(from, 1)); onChange(next); };
  const add = () => {
    const item: Item = { id: newId('i') };
    for (const key of order) {
      const kind = fields[key]?.['x-kind'];
      if ((kind === 'choice' || kind === 'surface') && fields[key]?.default === undefined && fields[key]?.['x-required']) item[key] = fields[key]?.enum?.[0];
    }
    onChange([...items, item]);
    setOpen(item.id);
  };
  const least = field['x-min'] ?? 0, most = field.maxItems ?? 40;
  return (
    <div className="se-field se-list" role="group" aria-labelledby={id}>
      <span className="se-label" id={id}>{label}</span>
      <ol>
        {items.map((item, n) => {
          const text = says(item, n), shown = open === item.id;
          return (
            <li key={item.id} className={shown ? 'is-open' : undefined}>
              <div className="se-item">
                <button type="button" className="se-item-name" aria-expanded={shown} onClick={() => setOpen(shown ? null : item.id)}><bdi>{text}</bdi></button>
                <button type="button" disabled={n === 0} aria-label={tf('طلّع «{name}» لفوق', { name: text })} onClick={() => place(n, n - 1)}>↑</button>
                <button type="button" disabled={n === items.length - 1} aria-label={tf('نزّل «{name}» لتحت', { name: text })} onClick={() => place(n, n + 1)}>↓</button>
                <button type="button" disabled={items.length <= least} aria-label={tf('شيل «{name}»', { name: text })} onClick={() => onChange(items.filter((i) => i !== item))}>×</button>
              </div>
              {shown && (
                <div className="se-item-form">
                  {order.map((key) => (
                    <FieldControl key={key} name={key} field={fields[key]!} value={item[key]} path={`${path}.${item.id}.${key}`}
                      onChange={(next) => onChange(items.map((i) => (i === item ? (withField(i, key, next) as Item) : i)))} />
                  ))}
                  <SlotFields under={`${path}.${item.id}`} />
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {items.length < most && <button type="button" className="se-add" onClick={add}>{t('+ ضيف واحد')}</button>}
      {items.length >= most && <small>{tf('أقصى عدد هنا {n}.', { n: most.toLocaleString(ui === 'ar' ? 'ar-EG' : 'en') })}</small>}
    </div>
  );
}

const CONTROLS: Record<string, (props: Props) => ReactNode> = {
  text: TextField, token_text: TextField, rich_text: RichField, choice: ChoiceField, surface: ChoiceField, bool: BoolField,
  options: OptionsField, icon: IconField, media: PhotoField, link: LinkField, list: ListField,
};

export function FieldControl(props: Props) {
  const Control = CONTROLS[props.field['x-kind']];
  return Control ? <Control {...props} /> : null;
}
export const hasControl = (field: Field | undefined): boolean => !!field && field['x-kind'] in CONTROLS;
