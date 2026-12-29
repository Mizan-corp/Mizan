// What belongs to the whole site: its look, its name and logo, its menus, its languages, and whether Google may show it.
import { t } from '../simpleStrings';
import { pick, withField, type Lang, type SiteOffer, type SiteSheet, type Words } from './document';
import { BoolField, FieldControl, LANGUAGE } from './fields';
import Picture from './Picture';
import { Choice } from './SectionForm';

export const SITE_PARTS: [string, string][] = [['theme', 'شكل الموقع'], ['identity', 'الاسم واللوجو'], ['menus', 'القوايم'], ['languages', 'اللغات'], ['search_engines', 'الظهور في جوجل']];
const COLORS: [string, string][] = [['primary', 'اللون الأساسي'], ['ink', 'اللون الغامق'], ['background', 'خلفية الصفحات'], ['accent', 'لون التمييز']];
const MENUS: Record<string, string> = { main: 'القايمة الرئيسية', footer: 'لينكات آخر الموقع' };

export default function SiteForm({ sheet, part, offer, ui, onChange }: {
  sheet: SiteSheet; part: string; offer: SiteOffer; ui: Lang; onChange: (next: SiteSheet, field: string) => void;
}) {
  if (part === 'theme') return <ThemeForm sheet={sheet} offer={offer} ui={ui} onChange={onChange} />;
  if (part === 'identity') {
    return (
      <div className="se-form">
        {offer.identity['x-order'].map((name) => (
          <FieldControl key={name} name={name} path={name} field={offer.identity.properties[name]!} value={sheet.identity[name]}
            onChange={(value) => onChange({ ...sheet, identity: withField(sheet.identity, name, value) }, `identity.${name}`)} />
        ))}
      </div>
    );
  }
  if (part === 'menus') {
    const menus = sheet.menus ?? {};
    return (
      <div className="se-form">
        {Object.keys({ main: 0, footer: 0, ...menus }).map((key) => (
          <section key={key} className="se-form"><h3>{MENUS[key] ? t(MENUS[key]) : pick(menus[key]?.name, ui) || key}</h3>
            <FieldControl name="items" path={`menus.${key}`} field={offer.menu} value={menus[key]?.items ?? []}
              onChange={(items) => onChange({ ...sheet, menus: { ...menus, [key]: { ...menus[key], items: (items as unknown[] | undefined) ?? [] } } }, `menus.${key}`)} />
          </section>
        ))}
      </div>
    );
  }
  if (part === 'languages') {
    const { list, default: first } = sheet.languages;
    const put = (next: Lang[], start: Lang) => onChange({ ...sheet, languages: { list: next, default: next.includes(start) ? start : next[0]! } }, '');
    return (
      <div className="se-form">
        <Choice label={t('لغات الموقع')} value={list.length > 1 ? 'both' : list[0]!} options={[['both', t('العربي والإنجليزي')], ['ar', t('العربي بس')], ['en', t('الإنجليزي بس')]]}
          onPick={(picked) => put(picked === 'both' ? ['ar', 'en'] : [picked as Lang], first)} />
        {list.length > 1 && <Choice label={t('اللغة اللي الموقع بيفتح بيها')} value={first} options={list.map((lang) => [lang, LANGUAGE[lang]])} onPick={(lang) => put(list, lang as Lang)} />}
        <p className="se-hint">{t('اللي كتبته بلغة قفلتها بيفضل محفوظ، وبيرجع لو فتحتها تاني.')}</p>
      </div>
    );
  }
  return (
    <div className="se-form">
      <BoolField name="search_engines" path="" field={{ 'x-kind': 'bool', 'x-label': { ar: 'يظهر في جوجل', en: 'Show it in Google' } }} value={sheet.search_engines} onChange={(on) => onChange({ ...sheet, search_engines: on === true }, '')} />
      <p className="se-hint">{t('وهو مقفول، جوجل ومحركات البحث مش بتعرض موقعك، واللي معاه اللينك بيفتحه عادي. الظهور بياخد أيام بعد ما تفتحه وتنشر.')}</p>
    </div>
  );
}

function ThemeForm({ sheet, offer, ui, onChange }: { sheet: SiteSheet; offer: SiteOffer; ui: Lang; onChange: (next: SiteSheet, field: string) => void }) {
  const { theme } = sheet, own = theme.overrides ?? {}, base = offer.themes.find((one) => one.id === theme.id);
  const put = (name: string, value: unknown) => onChange({ ...sheet, theme: { ...theme, overrides: withField(own, name, value) } }, `theme.${name}`);
  const faces = (script: string): [string, string][] => [['', t('زي الشكل')], ...offer.typefaces.filter((face) => face.scripts.includes(script)).map((face): [string, string] => [face.id, face.name])];
  const choice = (label: string, name: string, options: [string, string][]) => <Choice label={label} value={String(own[name] ?? '')} options={options} onPick={(id) => put(name, id || undefined)} />;
  return (
    <div className="se-form">
      <ul className="se-gallery is-small" aria-label={t('الأشكال')}>
        {offer.themes.map((one) => (
          <li key={one.id}><button type="button" className="se-card" aria-pressed={one.id === theme.id} onClick={() => onChange({ ...sheet, theme: { ...theme, id: one.id } }, '')}>
            <Picture theme={one.id} /><b>{pick(one.name, ui)}</b><small>{pick(one.says, ui)}</small></button></li>
        ))}
      </ul>
      <h3>{t('ألوانك')}</h3>
      <p className="se-hint">{t('غيّر لون، وباقي الألوان بتتظبط لوحدها عشان الكلام يفضل مقروء.')}</p>
      {COLORS.map(([name, says]) => <Color key={name} label={t(says)} own={own[name] as string | undefined} base={base?.colors[name] ?? null} onChange={(color) => put(name, color)} />)}
      <BoolField name="workspace_colors" path="" field={{ 'x-kind': 'bool', 'x-label': WORKSPACE_COLORS }} value={own.workspace_colors} onChange={(on) => put('workspace_colors', on || undefined)} />
      <h3>{t('الخطوط')}</h3>
      {choice(t('خط العربي'), 'arabic', faces('arabic'))}
      {choice(t('خط الإنجليزي'), 'latin', faces('latin'))}
      <h3>{t('الحركة')}</h3>
      {choice(t('حركة الموقع'), 'motion', [['', t('زي الشكل')], ['lively', t('حيّة')], ['calm', t('هادية')], ['none', t('من غير حركة')]])}
      <Choice label={t('نزول ناعم بالماوس')} value={own.smooth_scroll === undefined ? '' : String(own.smooth_scroll)} options={[['', t('زي الشكل')], ['true', t('شغّال')], ['false', t('مش شغّال')]]}
        onPick={(id) => put('smooth_scroll', id === '' ? undefined : id === 'true')} />
      <BoolField name="reduce_motion" path="" field={{ 'x-kind': 'bool', 'x-label': REDUCE }} value={theme.reduce_motion}
        onChange={(on) => { const { reduce_motion: _was, ...rest } = theme; onChange({ ...sheet, theme: on ? { ...rest, reduce_motion: true } : rest }, ''); }} />
    </div>
  );
}
const WORKSPACE_COLORS: Words = { ar: 'امشي على ألوان المحل في ميزان', en: 'Follow the shop’s colours in Mizan' };
const REDUCE: Words = { ar: 'قلّل الحركة لكل الزوار', en: 'Less motion for every visitor' };

function Color({ label, own, base, onChange }: { label: string; own?: string; base: string | null; onChange: (color: string | undefined) => void }) {
  return (
    <div className="se-color">
      <label><input type="color" value={(own ?? base ?? '#808080').toLowerCase()} onChange={(e) => onChange(e.target.value.toUpperCase())} /> <span>{label}</span></label>
      {own ? <><small dir="ltr">{own}</small><button type="button" className="se-text-button" onClick={() => onChange(undefined)}>{t('رجّعه زي الشكل')}</button></> : <small>{t('زي الشكل')}</small>}
    </div>
  );
}
