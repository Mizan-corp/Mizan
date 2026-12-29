// Which records a section shows: the ones that come by themselves, or the owner's own choice in his own order.
import { useContext, useEffect, useState } from 'react';
import { readAmount } from '@/lib/format';
import { t, tf } from '../simpleStrings';
import type { SiteRecord } from './api';
import { pick, type Binding, type Slot } from './document';
import { FormContext } from './fields';

/** How many show at most. What can't be read stays in the box, said, and changes nothing. */
function CountBox({ count, most, onChange }: { count: number; most: number; onChange: (count: number) => void }) {
  const [typed, setTyped] = useState(String(count));
  const read = (text: string) => { const n = readAmount(text, 0)?.toNumber(); return n && n <= most ? n : null; };
  useEffect(() => setTyped((now) => (read(now) === count ? now : String(count))), [count]);
  const wrong = read(typed) === null;
  return (
    <>
      <label className="se-amount"><span>{t('أقصى عدد يظهر')}</span>
        <input className="se-input" inputMode="numeric" dir="ltr" value={typed} aria-invalid={wrong}
          onChange={(e) => { setTyped(e.target.value); const n = read(e.target.value); if (n) onChange(n); }} /></label>
      {wrong && <small role="alert">{tf('اكتب عدد من 1 لحد {n}.', { n: most })}</small>}
    </>
  );
}

/** Looks for a record by name and gives the one that is pressed. */
export function RecordSearch({ source, name, taken = [], onPick }: { source: string; name: string; taken?: string[]; onPick: (record: SiteRecord) => void }) {
  const { records } = useContext(FormContext);
  const [q, setQ] = useState('');
  const [found, setFound] = useState<{ offered: boolean; items: SiteRecord[] } | 'failed' | null>(null);
  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(() => {
      records(source, { q: q.trim() }).then((answer) => { if (current) setFound(answer); }, () => { if (current) setFound('failed'); });
    }, q ? 250 : 0);
    return () => { current = false; window.clearTimeout(timer); };
  }, [records, source, q]);
  const items = found && found !== 'failed' ? found.items.filter((one) => !taken.includes(one.id)) : [];
  return (
    <div className="se-find">
      <input className="se-input" type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label={tf('دوّر في {name}', { name })} placeholder={tf('دوّر في {name}', { name })} />
      {found === null && <small role="status">{t('بندوّر…')}</small>}
      {found === 'failed' && <small role="alert">{t('البحث ما اشتغلش. جرّب تاني.')}</small>}
      {found && found !== 'failed' && !items.length && <small>{found.offered ? t('مفيش حاجة بالاسم ده على الموقع.') : tf('{name} مش معروضة على الموقع دلوقتي.', { name })}</small>}
      {items.length > 0 && <ul>{items.map((one) => <li key={one.id}><button type="button" onClick={() => onPick(one)}><Row record={one} /></button></li>)}</ul>}
    </div>
  );
}

const Row = ({ record }: { record: SiteRecord }) => <>{record.image ? <img src={record.image} alt="" loading="lazy" /> : <span className="se-find-none" aria-hidden="true" />}<bdi>{record.name}</bdi></>;

/** The records with these ids, by name; one the site no longer shows has none. */
export function useRecords(source: string, ids: string[]): Map<string, SiteRecord> | null {
  const { records } = useContext(FormContext);
  const [known, setKnown] = useState<Map<string, SiteRecord> | null>(null);
  const wanted = ids.join(',');
  useEffect(() => {
    if (!wanted) return;
    let current = true;
    records(source, { ids: wanted.split(',') }).then(({ items }) => { if (current) setKnown(new Map(items.map((one) => [one.id, one]))); }, () => undefined);
    return () => { current = false; };
  }, [records, source, wanted]);
  return known;
}

export default function RecordsField({ slot, value, onChange }: { slot: Slot; value: Binding | undefined; onChange: (next: Binding | undefined) => void }) {
  const { offers, ui } = useContext(FormContext);
  const from = slot.sources.map((source) => offers.find((one) => one.source === source)).filter((one) => one !== undefined);
  const chosen = value?.mode === 'pick' ? value.ids ?? [] : [];
  const known = useRecords(value?.source ?? '', chosen);
  if (!from.length) return null; // their module is off: nothing to choose, and what was chosen is kept
  const own = from.at(-1)!, name = pick(own.name, ui);
  const now = !value ? '' : value.mode === 'pick' ? 'pick' : value.source;
  const options: [string, string][] = [
    ...(slot.modes.includes('query') ? from.map((one): [string, string] => [one.source, pick(one.first, ui)]) : []),
    ...(slot.modes.includes('pick') ? [['pick', t('أختارها بنفسي')] as [string, string]] : []),
    ['', slot.by_hand ? t('أكتبها بنفسي') : t('من غيرها')],
  ];
  const put = (ids: string[]) => onChange({ source: value!.source, mode: 'pick', ids });
  const swap = (n: number, by: number) => { const next = [...chosen]; [next[n], next[n + by]] = [next[n + by]!, next[n]!]; put(next); };
  const count = value?.limit ?? slot.limit;
  return (
    <div className="se-field" role="group" aria-label={name}>
      <span className="se-label">{name}</span>
      <div className="se-options">
        {options.map(([id, says]) => (
          <button key={id} type="button" className="se-option" aria-pressed={now === id}
            onClick={() => onChange(id === '' ? undefined : id === 'pick' ? { source: own.source, mode: 'pick', ids: chosen } : { source: id, mode: 'query', ...(value?.limit ? { limit: value.limit } : {}) })}>{says}</button>
        ))}
      </div>
      {value?.mode === 'query' && slot.limit > 1 && (
        <CountBox count={count} most={slot.limit} onChange={(limit) => onChange({ ...value, limit })} />
      )}
      {value?.mode === 'pick' && (
        <>
          <ol className="se-chosen">
            {chosen.map((id, n) => {
              const record = known?.get(id), says = record?.name ?? (known ? t('مبقتش على الموقع') : '…');
              return (
                <li key={id}>{record ? <Row record={record} /> : <><span className="se-find-none" aria-hidden="true" /><em>{says}</em></>}
                  <button type="button" disabled={n === 0} aria-label={tf('طلّع «{name}» لفوق', { name: says })} onClick={() => swap(n, -1)}>↑</button>
                  <button type="button" disabled={n === chosen.length - 1} aria-label={tf('نزّل «{name}» لتحت', { name: says })} onClick={() => swap(n, 1)}>↓</button>
                  <button type="button" aria-label={tf('شيل «{name}»', { name: says })} onClick={() => put(chosen.filter((other) => other !== id))}>×</button></li>
              );
            })}
          </ol>
          {chosen.length < slot.limit ? <RecordSearch source={value.source} name={name} taken={chosen} onPick={(record) => put([...chosen, record.id])} />
            : <small>{tf('أقصى عدد هنا {n}.', { n: slot.limit.toLocaleString(ui === 'ar' ? 'ar-EG' : 'en') })}</small>}
        </>
      )}
    </div>
  );
}
