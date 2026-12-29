// «ضيف قسم»: the ready-made sections this page may hold, each as the site itself would draw it.
import { useEffect, useMemo, useRef, useState } from 'react';
import { t, tf } from '../simpleStrings';
import { fits, pick, type Lang, type Preset, type SectionType, type SiteDocument } from './document';
import Picture from './Picture';

const GROUPS: [string, string][] = [
  ['intro', 'أول الصفحة'], ['content', 'كلام وصور'], ['shop', 'منتجات وخدمات'], ['header', 'فوق الصفحة'], ['footer', 'آخر الصفحة'], ['phone', 'خاصة بالموبايل'], ['overlays', 'فوق المحتوى'],
];

// A module's section may name a group of its own: it is offered with the words and photos.
const groupOf = (type: SectionType) => (GROUPS.some(([id]) => id === type.group) ? type.group : 'content');

export default function AddSection({ doc, types, ui, after, onAdd, onClose }: {
  doc: SiteDocument; types: SectionType[]; ui: Lang; after: string; onAdd: (type: SectionType, preset: Preset) => void; onClose: () => void;
}) {
  const offered = useMemo(() => types.filter((type) => fits(type, doc) && type.presets.length > 0), [types, doc]);
  const groups = GROUPS.filter(([id]) => offered.some((type) => groupOf(type) === id));
  const [group, setGroup] = useState(groups[0]?.[0] ?? '');
  const box = useRef<HTMLDialogElement | null>(null);
  useEffect(() => { box.current?.showModal?.(); }, []);
  return (
    <dialog className="se-dialog is-wide" ref={box} aria-labelledby="se-add" onClose={onClose}>
      <div className="se-dialog-head">
        <h2 id="se-add">{t('ضيف قسم')}</h2>
        <button type="button" className="mz-btn ghost" onClick={onClose}>{t('اقفل')}</button>
      </div>
      <p>{after ? tf('هينزل تحت «{name}».', { name: after }) : t('هينزل آخر الصفحة.')} {t('الكلام اللي فيه مثال، غيّره بكلامك.')}</p>
      {groups.length > 1 && (
        <div className="se-options" role="group" aria-label={t('نوع القسم')}>
          {groups.map(([id, says]) => <button key={id} type="button" className="se-option" aria-pressed={group === id} onClick={() => setGroup(id)}>{t(says)}</button>)}
        </div>
      )}
      <ul className="se-gallery">
        {offered.filter((type) => groupOf(type) === group).flatMap((type) => type.presets.map((preset) => (
          <li key={`${type.id}/${preset.id}`}>
            <button type="button" className="se-card" onClick={() => onAdd(type, preset)}>
              <Picture type={type.id} preset={preset.id} />
              <b>{pick(preset.name, ui)}</b> <small>{pick(type.name, ui)}</small>
            </button>
          </li>
        )))}
      </ul>
    </dialog>
  );
}
