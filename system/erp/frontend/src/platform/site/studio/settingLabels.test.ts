// The inspector's setting labels: one map covers every setting the schema offers, and the
// tokens a dropdown shows read as words instead of "m" or "true". Anything unmapped falls back
// to the raw key or token, so a new setting is never blank and the panel never breaks.
import {describe,expect,it} from 'vitest';
import {settingLabel,tokenLabel,settingLabelKeys,tokenLabelKeys} from './settingLabels';
import {nativeSettingChoices,nativeSettingTypes} from './nativeTree';

describe('inspector setting labels',()=>{
 it('has a label for every setting of every block, in both panel languages',()=>{
  const missing:string[]=[];
  for(const type of nativeSettingTypes())
   for(const field of Object.keys(nativeSettingChoices(type)))
    if(settingLabel(field,'ar')===field||settingLabel(field,'en')===field) missing.push(`${type}.${field}`);
  expect(missing).toEqual([]);
 });

 it('reads the size and on-off tokens as words',()=>{
  expect(['s','m','l'].map(t=>tokenLabel(t,'ar'))).toEqual(['خفيف','متوسط','قوي']);
  expect(['s','m','l'].map(t=>tokenLabel(t,'en'))).toEqual(['Light','Medium','Strong']);
  expect(tokenLabel('true','ar')).toBe('نعم');
  expect(tokenLabel('false','ar')).toBe('لا');
  expect(tokenLabel('true','en')).toBe('Yes');
 });

 it('falls back to the raw key or token for anything unmapped',()=>{
  expect(settingLabel('not_a_setting','ar')).toBe('not_a_setting');
  expect(settingLabel('not_a_setting','en')).toBe('not_a_setting');
  expect(tokenLabel('hairline','ar')).toBe('hairline');
  expect(tokenLabel('xl','en')).toBe('xl');
 });

 it('names the settings the panel used to print raw',()=>{
  expect(settingLabel('shadow','ar')).toBe('الظل');
  expect(settingLabel('border','ar')).toBe('الحد');
  expect(settingLabel('padding','ar')).toBe('الحشو الداخلي');
  expect(settingLabel('animation_delay','ar')).toBe('تأخير الحركة');
  expect(settingLabelKeys()).toContain('shadow');
  expect(tokenLabelKeys()).toEqual(['s','m','l','true','false']);
 });
});
