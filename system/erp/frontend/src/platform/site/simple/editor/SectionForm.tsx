// What the owner can change of one section: its layout, the words that layout draws, what it doesn't draw but keeps, how it
// looks and moves, and where it shows.
import { useMemo, useState, type ReactNode } from 'react';
import { t } from '../simpleStrings';
import { drawn, pick, relayout, withContent, withField, withRecords, type Binding, type Lang, type Place, type Section, type SectionType, type Words } from './document';
import { FieldControl, hasControl, SlotFields, SlotsContext } from './fields';
import Picture from './Picture';

export default function SectionForm({ section, type, ui, motion, languages, onChange }: {
  section: Section; type: SectionType; ui: Lang; motion: Record<string, Words>; languages: Lang[]; onChange: (next: Section, field: string) => void;
}) {
  const { shown, kept } = drawn(type, section);
  // A list the shop's records fill now isn't written by hand; a slot of a field this layout doesn't draw isn't offered.
  const byRecords = (name: string) => !!section.data?.[name];
  const slots = useMemo(() => Object.fromEntries(Object.entries(type.data ?? {}).filter(([key]) => { const root = key.split('.')[0]!; return !(root in type.content.properties) || shown.includes(root); })),
  // eslint-disable-next-line react-hooks/exhaustive-deps
    [type, section.variant]);
  const fields = (names: string[]): ReactNode => names.filter((name) => hasControl(type.content.properties[name]) && !byRecords(name)).map((name) => (
    <FieldControl key={`${section.id}.${name}`} name={name} path={name} field={type.content.properties[name]!} value={section.content[name]}
      onChange={(value) => onChange(withContent(section, name, value), `${section.id}.${name}`)} />
  ));
  const layout = type.variants.find((v) => v.id === section.variant);
  const phone = type.variants.filter((v) => v.phone_alternative && v.id !== section.variant);
  const [choosing, setChoosing] = useState(false);
  const moves = Object.entries(layout?.motion ?? {}).map(([slot, presets]) => [slot, presets.filter((p) => p !== 'none' && p !== 'off')] as const).filter(([, presets]) => presets.length);
  const move = (slot: string, value: string) => {
    const next = withField({ ...section.motion }, slot, value === 'theme' ? undefined : value) as Record<string, string>;
    const { motion: _was, ...rest } = section;
    onChange(Object.keys(next).length ? { ...rest, motion: next } : rest, '');
  };
  const spare = fields(kept);
  return (
    <SlotsContext.Provider value={{ slots, data: section.data ?? {}, put: (key: string, binding: Binding | undefined) => onChange(withRecords(section, key, binding), `${section.id}.${key}`) }}>
    <div className="se-form">
      {type.variants.length > 1 && (
        <div className="se-field" role="group" aria-label={t('شكل القسم')}>
          <button type="button" className="se-layout" aria-expanded={choosing} onClick={() => setChoosing(!choosing)}>
            <span>{t('شكل القسم')}</span> <b>{pick(layout?.name, ui)}</b> <i>{choosing ? t('اقفل') : t('غيّره')}</i></button>
          {choosing && (
            <ul className="se-gallery is-small">
              {type.variants.map((v) => (
                <li key={v.id}><button type="button" className="se-card" aria-pressed={v.id === section.variant} onClick={() => onChange(relayout(section, v.id), '')}>
                  <Picture section={section.id} variant={v.id} /><b>{pick(v.name, ui)}</b></button></li>
              ))}
            </ul>
          )}
          {(phone.length > 0 || section.variant_phone) && (
            <Choice label={t('على الموبايل')} value={section.variant_phone ?? ''} options={[['', t('نفس الشكل')], ...phone.map((v): [string, string] => [v.id, pick(v.name, ui)])]}
              onPick={(id) => onChange({ ...section, variant_phone: id || null }, '')} />
          )}
        </div>
      )}
      {fields(shown)}
      <SlotFields />
      {Array.isArray(spare) && spare.length > 0 && (
        <details className="se-more">
          <summary>{t('مش ظاهر في الشكل ده')}</summary>
          <p className="se-hint">{t('الكلام ده محفوظ، وبيرجع يظهر لو غيّرت الشكل.')}</p>
          {spare}
        </details>
      )}
      <h3>{t('المظهر')}</h3>
      {type.settings['x-order'].filter((name) => hasControl(type.settings.properties[name])).map((name) => (
        <FieldControl key={`${section.id}:${name}`} name={name} path={name} field={type.settings.properties[name]!} value={section.settings[name]}
          onChange={(value) => onChange({ ...section, settings: withField(section.settings, name, value) }, `${section.id}:${name}`)} />
      ))}
      <Choice label={t('يظهر على')} value={section.show_on.length === 1 ? section.show_on[0]! : ''} options={[['', t('الاتنين')], ['phone', t('الموبايل بس')], ['computer', t('الكمبيوتر بس')]]}
        onPick={(place) => onChange({ ...section, show_on: place ? [place as Place] : ['phone', 'computer'] }, '')} />
      {languages.length > 1 && (
        <Choice label={t('يظهر في')} value={shownIn(section, languages)} options={[['', t('كل اللغات')], ['ar', t('العربي بس')], ['en', t('الإنجليزي بس')]].filter(([id]) => !id || languages.includes(id as Lang)) as [string, string][]}
          onPick={(lang) => onChange({ ...section, languages: lang ? [lang] : [...languages] }, '')} />
      )}
      {moves.length > 0 && (
        <details className="se-more">
          <summary>{t('الحركة')}</summary>
          {moves.map(([slot, presets]) => (
            <Choice key={slot} label={pick(motion[slot], ui)} value={section.motion?.[slot] ?? 'theme'} onPick={(value) => move(slot, value)}
              options={[['theme', t('زي بقية الموقع')], ...presets.map((p): [string, string] => [p, pick(motion[p], ui)]), ['off', t('من غير حركة')]]} />
          ))}
        </details>
      )}
    </div>
    </SlotsContext.Provider>
  );
}

const shownIn = (section: Section, languages: Lang[]): string => {
  const seen = languages.filter((lang) => section.languages.includes(lang));
  return seen.length === 1 ? seen[0]! : '';
};

export function Choice({ label, value, options, onPick }: { label: string; value: string; options: [string, string][]; onPick: (value: string) => void }) {
  return (
    <div className="se-field" role="group" aria-label={label}>
      <span className="se-label">{label}</span>
      <div className="se-options">
        {options.map(([id, says]) => <button key={id} type="button" className="se-option" aria-pressed={value === id} onClick={() => onPick(id)}>{says}</button>)}
      </div>
    </div>
  );
}
