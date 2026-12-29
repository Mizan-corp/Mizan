// Where a link or a button leads: a page of the site, a section of this page, the shop's own WhatsApp, phone, email or map, or
// one of the few outside addresses a site may link to (site/outside_links.py). What would be refused is said here and not saved.
import { useContext, useEffect, useState } from 'react';
import { trustedWebLink } from '../../studio/outsideLinks';
import { t, tf } from '../simpleStrings';
import { pick, withField, type Field } from './document';
import { ChoiceField, FormContext, TextField, useLabel, type Link, type Props } from './fields';
import { RecordSearch, useRecords } from './RecordsField';

const SHOP: [string, string][] = [['whatsapp', 'واتساب المحل'], ['phone', 'مكالمة للمحل'], ['email', 'إيميل للمحل'], ['map', 'مكان المحل على الخريطة'], ['outside', 'لينك برّه الموقع']];
const PHONE = /^\+?[0-9][0-9 ]{2,19}$/, EMAIL = /^[^@\s<>"']{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}$/;

const keyOf = (to: Link['to'] | undefined): string =>
  !to ? '' : to.kind === 'page' ? `page:${to.page}` : to.kind === 'anchor' ? `anchor:${to.section}` : to.kind === 'record' ? `record:${to.source}` : to.kind;

/** One line that is kept only once it is right. */
function Checked({ label, hint, value, right, wrong, onChange }: {
  label: string; hint?: string; value: string; right: (value: string) => boolean; wrong: string; onChange: (value: string) => void;
}) {
  const [typed, setTyped] = useState(value);
  useEffect(() => setTyped(value), [value]);
  const bad = typed.trim() !== '' && !right(typed.trim());
  return (
    <label className="se-field"><span className="se-label">{label}</span>
      <input className="se-input" dir="ltr" value={typed} aria-invalid={bad}
        onChange={(e) => { setTyped(e.target.value); const next = e.target.value.trim(); if (next === '' || right(next)) onChange(next); }} />
      {bad ? <small className="se-wrong" role="alert">{wrong}</small> : hint && <small>{hint}</small>}
    </label>
  );
}

export default function LinkField({ name, field, value, onChange }: Props) {
  const { pages, sections, where, offers, ui } = useContext(FormContext);
  const link = value as Link | undefined, label = useLabel(name, field);
  const [asked, setAsked] = useState(''); // an outside link or a record was chosen, and which one isn't said yet
  const now = asked || keyOf(link?.to), words = field['x-words'] ?? 60;
  const put = (to: Link['to']) => onChange({ ...link, to });
  const linked = offers.filter((one) => one.link), record = linked.find((one) => `record:${one.source}` === now);
  const recordId = link?.to.kind === 'record' && !asked ? String(link.to.id) : '';
  const found = useRecords(record?.source ?? '', recordId ? [recordId] : []);
  const known = now === '' || !!record || SHOP.some(([kind]) => kind === now) || pages.some(([id]) => `page:${id}` === now) || sections.some(([id]) => `anchor:${id}` === now);
  function choose(key: string) {
    setAsked(key === 'outside' || key.startsWith('record:') ? key : '');
    if (key === '') onChange(undefined);
    else if (key.startsWith('page:')) put({ kind: 'page', page: key.slice(5) });
    else if (key.startsWith('anchor:')) put({ kind: 'anchor', section: key.slice(7) });
    else if (key !== 'outside' && !key.startsWith('record:')) put({ kind: key });
  }
  const style = field.properties?.style as Field | undefined;
  return (
    <div className="se-link" role="group" aria-label={label}>
      {link && words > 0 && (
        <TextField name="label" field={{ 'x-kind': 'text', 'x-max': words, 'x-label': { ar: `${label}: الكلام`, en: `${label}: words` } }} value={link.label}
          onChange={(said) => onChange(withField({ ...link }, 'label', said))} path="" />
      )}
      <label className="se-field"><span className="se-label">{words > 0 ? tf('{name}: بيروح فين؟', { name: label }) : label}</span>
        <select className="se-input" value={now} onChange={(e) => choose(e.target.value)}>
          {(!field['x-required'] || !link) && <option value="">{t('من غير لينك')}</option>}
          {!known && link && <option value={now}>{where(link)}</option>}
          <optgroup label={t('صفحات موقعك')}>{pages.map(([id, title]) => <option key={id} value={`page:${id}`}>{title}</option>)}</optgroup>
          {linked.length > 0 && <optgroup label={t('حاجة من المحل')}>{linked.map((one) => <option key={one.source} value={`record:${one.source}`}>{pick(one.link, ui)}</option>)}</optgroup>}
          {sections.length > 0 && <optgroup label={t('قسم في الصفحة دي')}>{sections.map(([id, title]) => <option key={id} value={`anchor:${id}`}>{title}</option>)}</optgroup>}
          <optgroup label={t('تواصل')}>{SHOP.map(([kind, says]) => <option key={kind} value={kind}>{t(says)}</option>)}</optgroup>
        </select></label>
      {record && (
        <>
          {recordId && <p className="se-hint"><bdi>{found?.get(recordId)?.name ?? (found ? t('مبقتش على الموقع، فاللينك مش بيظهر.') : '…')}</bdi></p>}
          <RecordSearch source={record.source} name={pick(record.name, ui)} taken={recordId ? [recordId] : []} onPick={(one) => { setAsked(''); put({ kind: 'record', source: record.source, id: one.id }); }} />
        </>
      )}
      {now === 'whatsapp' && (
        <TextField name="text" field={{ 'x-kind': 'text', 'x-max': 500, 'x-label': { ar: 'الرسالة المكتوبة جاهزة', en: 'The message, ready written' } }} value={link?.to.text}
          onChange={(text) => put(withField({ ...link!.to }, 'text', text) as Link['to'])} path="" />
      )}
      {now === 'phone' && <Checked label={t('رقم تاني غير رقم المحل')} hint={t('سيبه فاضي عشان يبقى رقم المحل.')} value={String(link?.to.number ?? '')} right={(v) => PHONE.test(v)} wrong={t('الرقم مش مظبوط.')}
        onChange={(number) => put(withField({ ...link!.to }, 'number', number || undefined) as Link['to'])} />}
      {now === 'email' && <Checked label={t('إيميل تاني غير إيميل المحل')} hint={t('سيبه فاضي عشان يبقى إيميل المحل.')} value={String(link?.to.address ?? '')} right={(v) => EMAIL.test(v)} wrong={t('الإيميل مش مظبوط.')}
        onChange={(address) => put(withField({ ...link!.to }, 'address', address || undefined) as Link['to'])} />}
      {now === 'outside' && <Checked label={t('اللينك')} value={link?.to.kind === 'outside' ? String(link.to.url) : ''} right={trustedWebLink}
        wrong={t('الموقع بيودّي برّه على واتساب وخرايط جوجل وفيسبوك وإنستجرام بس، واللينك يبدأ بـ https://')}
        onChange={(url) => { if (url) { setAsked(''); put({ kind: 'outside', url }); } }} />}
      {style?.enum && style.enum.length > 1 && link && words > 0 && (
        <ChoiceField name="style" field={{ ...style, 'x-label': { ar: 'شكله', en: 'Its look' } }} value={link.style ?? 'link'} onChange={(next) => onChange({ ...link, style: next })} path="" />
      )}
    </div>
  );
}
