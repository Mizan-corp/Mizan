// What the owner can change of one section: the words its layout draws, what the layout doesn't draw but is kept, and how it looks.
import type { ReactNode } from 'react';
import { t } from '../simpleStrings';
import { drawn, pick, withField, type Lang, type Place, type Section, type SectionType } from './document';
import { FieldControl, hasControl } from './fields';

const PLACES: [string, Place[]][] = [['الاتنين', ['phone', 'computer']], ['الموبايل بس', ['phone']], ['الكمبيوتر بس', ['computer']]];

export default function SectionForm({ section, type, ui, onChange }: {
  section: Section; type: SectionType; ui: Lang; onChange: (next: Section, field: string) => void;
}) {
  const { shown, kept } = drawn(type, section);
  const fields = (names: string[]): ReactNode => names.filter((name) => hasControl(type.content.properties[name])).map((name) => (
    <FieldControl key={`${section.id}.${name}`} name={name} path={name} field={type.content.properties[name]!} value={section.content[name]}
      onChange={(value) => onChange({ ...section, content: withField(section.content, name, value) }, `${section.id}.${name}`)} />
  ));
  const layout = type.variants.find((v) => v.id === section.variant);
  const spare = fields(kept);
  return (
    <div className="se-form">
      {type.variants.length > 1 && layout && <p className="se-layout">{t('الشكل:')} <b>{pick(layout.name, ui)}</b></p>}
      {fields(shown)}
      {Array.isArray(spare) && spare.length > 0 && (
        <details className="se-more">
          <summary>{t('مش ظاهر في الشكل ده')}</summary>
          <p className="se-hint">{t('الكلام ده محفوظ، وبيرجع يظهر لو غيّرت الشكل.')}</p>
          {spare}
        </details>
      )}
      <h3>{t('الشكل')}</h3>
      {type.settings['x-order'].filter((name) => hasControl(type.settings.properties[name])).map((name) => (
        <FieldControl key={`${section.id}:${name}`} name={name} path={name} field={type.settings.properties[name]!} value={section.settings[name]}
          onChange={(value) => onChange({ ...section, settings: withField(section.settings, name, value) }, `${section.id}:${name}`)} />
      ))}
      <div className="se-field" role="group" aria-label={t('يظهر على')}>
        <span className="se-label">{t('يظهر على')}</span>
        <div className="se-options">
          {PLACES.map(([label, places]) => (
            <button key={label} type="button" className="se-option" aria-pressed={places.length === section.show_on.length && places.every((p) => section.show_on.includes(p))}
              onClick={() => onChange({ ...section, show_on: places }, '')}>{t(label)}</button>
          ))}
        </div>
      </div>
    </div>
  );
}
