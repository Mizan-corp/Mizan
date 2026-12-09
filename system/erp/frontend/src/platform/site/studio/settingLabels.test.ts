// The inspector's setting labels: one map covers every setting the schema offers, another
// covers every token a dropdown can show, and nothing is left in raw English in the Arabic
// panel. Anything unmapped falls back to the raw key or token, so a new setting is never
// blank and the panel never breaks.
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

 it('names every token a dropdown can show, so no raw English survives in the Arabic panel',()=>{
  const raw:string[]=[];
  for(const type of nativeSettingTypes())
   for(const [field,choices] of Object.entries(nativeSettingChoices(type)))
    for(const choice of choices){
     if(typeof choice==='number') continue;  // 1, 2, 3 columns read the same in both languages
     const token=String(choice);
     if(tokenLabel(token,'ar',field)===token) raw.push(`${type}.${field}=${token}`);
     if(!tokenLabel(token,'en',field)) raw.push(`${type}.${field}=${token} (no English label)`);
    }
  expect(raw).toEqual([]);
 });

 it('reads the size scale and the on/off tokens as words',()=>{
  expect(['s','m','l'].map(t=>tokenLabel(t,'ar'))).toEqual(['خفيف','متوسط','قوي']);
  expect(['s','m','l'].map(t=>tokenLabel(t,'en'))).toEqual(['Light','Medium','Strong']);
  expect(tokenLabel('true','ar')).toBe('نعم');
  expect(tokenLabel('false','ar')).toBe('لا');
  expect(tokenLabel('true','en')).toBe('Yes');
 });

 it('says a token in the setting it belongs to, not somewhere else',()=>{
  // A border's "strong" is a thick line, the size scale's is قوي, and the gradient's "soft"
  // is a quiet wash rather than a small one.
  expect(tokenLabel('strong','ar','border')).toBe('عريض');
  expect(tokenLabel('hairline','ar','border')).toBe('رفيع');
  expect(tokenLabel('strong','ar','background_dim')).toBe('قوي');
  expect(tokenLabel('full','ar','content_width')).toBe('كامل');
  expect(tokenLabel('full','ar','max_width')).toBe('كامل العرض');
  expect(tokenLabel('cover','ar','background_fit')).toBe('تغطية');
  expect(tokenLabel('quick','ar','animation_speed')).toBe('سريع');
  expect(tokenLabel('none','ar','border')).toBe('بدون');
 });

 it('falls back to the raw key or token for anything unmapped',()=>{
  expect(settingLabel('not_a_setting','ar')).toBe('not_a_setting');
  expect(settingLabel('not_a_setting','en')).toBe('not_a_setting');
  expect(tokenLabel('hairline_unmapped','ar')).toBe('hairline_unmapped');
  expect(tokenLabel('xl','en','border')).toBe('Largest');
  expect(settingLabelKeys()).toContain('shadow');
  expect(tokenLabelKeys()).toContain('m');
 });

 it('names the settings the panel used to print raw',()=>{
  expect(settingLabel('shadow','ar')).toBe('الظل');
  expect(settingLabel('border','ar')).toBe('الحد');
  expect(settingLabel('padding','ar')).toBe('الحشو الداخلي');
  expect(settingLabel('animation_delay','ar')).toBe('تأخير الحركة');
 });
});
