import {it,expect} from 'vitest';
import {appearanceSaveQuestion,chromeCatalog,chromePreset,chromeProblems,logoAltNotice,pruneBlankLinks} from './sharedChrome';
import {setUILang,t} from './uiStrings';
import type {SiteSettingsValue} from './sitePages';
const value:SiteSettingsValue={colors:{light:{primary:'#123456'}},typography:{family:'serif'},shape:{radius:12},header:{brand:'Brand',links:[{label:'About',href:'/about'}],actions:[]},footer:{lines:['A real footer'],links:[]}};
it('every shared variant preserves content, links and unrelated theme without body nodes',()=>{for(const c of chromeCatalog){const next=chromePreset(value,c.id);expect(chromeProblems(next)).toEqual([]);expect(next.colors).toEqual(value.colors);expect(next.typography).toEqual(value.typography);expect(next.shape).toEqual(value.shape);expect(next.header?.brand).toBe('Brand');expect(next.footer?.lines).toEqual(value.footer?.lines);expect(next.header?.links).toEqual(value.header?.links);expect(next).not.toHaveProperty('children')}expect(value.header).not.toHaveProperty('layout')});
it('the navigation band shape sets the band layout and keeps every link',()=>{const next=chromePreset(value,'header_band');expect(next.header?.layout).toBe('band');expect(next.header?.links).toEqual(value.header?.links);expect(next.header?.actions).toEqual(value.header?.actions);expect(chromeProblems(next)).toEqual([]);const bad=structuredClone(value);(bad.header as any).layout='wide';expect(chromeProblems(bad).some(e=>e.includes('layout'))).toBe(true)});
it('refuses lossy nested metadata, normalization and unsafe shared links',()=>{for(const mutate of [(v:any)=>v.colors.dark={},(v:any)=>v.colors.light.other='#123456',(v:any)=>v.typography.other=1,(v:any)=>v.shape.other=1,(v:any)=>v.header.other=1,(v:any)=>v.header.links[0].other=1,(v:any)=>v.header.links[0].label=' About ',(v:any)=>v.header.links[0].href='//evil.test',(v:any)=>v.footer.lines=Array(5).fill('Line')]){const next=structuredClone(value);mutate(next);expect(chromeProblems(next).length).toBeGreaterThan(0)}});
it('fresh empty settings get complete lossless chrome with variants',()=>{for(const c of chromeCatalog)expect(chromeProblems(chromePreset({},c.id))).toEqual([])});

import {stageDesignIdentity} from './library/design/apply';
it('coordinated design staging preserves all shared content and source immutability',()=>{const before=structuredClone(value);const staged=stageDesignIdentity(value,'builtin.design.ink');expect(staged.header).toEqual(value.header);expect(staged.footer).toEqual(value.footer);expect(staged.colors?.light?.primary).toBe('#263F36');expect(staged.typography?.family).toBe('serif');expect(chromeProblems(staged)).toEqual([]);expect(value).toEqual(before);expect(()=>stageDesignIdentity(value,'missing')).toThrow()});

it('blocks unreadable foreground/background and button color pairs',()=>{const next=structuredClone(value);next.colors={light:{foreground:'#FFFFFF',background:'#FFFFFF'}};expect(chromeProblems(next).some(e=>e.includes('contrast'))).toBe(true);expect(()=>stageDesignIdentity({...value,typography:{family:'serif',extra:true}as never},'builtin.design.ink')).toThrow()});

it('a safe built-in identity can repair bad contrast without losing content',()=>{const low={...value,colors:{light:{foreground:'#FFFFFF',background:'#FFFFFF'}}};expect(chromeProblems(stageDesignIdentity(low,'builtin.design.ink'))).toEqual([])});

it('accepts a safe header logo and footer link groups losslessly',()=>{const next=structuredClone(value);next.header!.logo='https://cdn.example.com/logo.svg';next.footer!.groups=[{title:'Company',links:[{label:'About',href:'/about'},{label:'Contact',href:'/contact'}]}];expect(chromeProblems(next)).toEqual([])});
it('refuses unsafe logo values and invalid group shapes',()=>{for(const mutate of [(v:any)=>v.header.logo='javascript:alert(1)',(v:any)=>v.header.logo='//evil.test/x.png',(v:any)=>v.header.logo=' padded.png',(v:any)=>v.header.logo='x'.repeat(301),(v:any)=>v.footer.groups=[{title:'A',links:[]},{title:'B',links:[]},{title:'C',links:[]},{title:'D',links:[]},{title:'E',links:[]}],(v:any)=>v.footer.groups=[{title:' padded ',links:[{label:'L',href:'/x'}]}],(v:any)=>v.footer.groups=[{title:'G',links:Array(7).fill({label:'L',href:'/x'})}],(v:any)=>v.footer.groups=[{title:'G',links:[{label:'L',href:'http://x.test'}],other:1}],(v:any)=>v.footer.groups=[]]){const next=structuredClone(value);mutate(next);expect(chromeProblems(next).length).toBeGreaterThan(0)}});
it('accepts header appearance variants losslessly and rejects unsupported values',()=>{const next=structuredClone(value);next.header!.search_style='outline';next.header!.bar_style='plain';next.header!.density='compact';next.header!.row_align='evenly';next.header!.row_gap='wide';next.header!.gap_px=20;next.header!.element_order=['icons','search','brand'];next.header!.tablet={density:'compact',hide_search:true};next.header!.mobile={hide_bar:true};expect(chromeProblems(next)).toEqual([]);for(const mutate of [(v:any)=>v.header.search_style='fancy',(v:any)=>v.header.bar_style='fancy',(v:any)=>v.header.density='tight',(v:any)=>v.header.row_align='middle',(v:any)=>v.header.row_gap='huge',(v:any)=>v.header.gap_px=65,(v:any)=>v.header.gap_px=-1,(v:any)=>v.header.gap_px=1.5,(v:any)=>v.header.tablet={density:'tall'},(v:any)=>v.header.mobile={hide_search:'yes'},(v:any)=>v.header.tablet={unknown:1},(v:any)=>v.header.mobile='x',(v:any)=>v.header.element_order=['brand','brand'],(v:any)=>v.header.element_order=['brand','nav'],(v:any)=>v.header.element_order='brand']){const bad=structuredClone(value);mutate(bad);expect(chromeProblems(bad).length).toBeGreaterThan(0)}});
it('accepts a sticky header and refuses a non-boolean value',()=>{const next=structuredClone(value);next.header!.sticky=true;expect(chromeProblems(next)).toEqual([]);const bad=structuredClone(next);(bad.header as any).sticky='yes';expect(chromeProblems(bad).length).toBeGreaterThan(0)});
it('accepts the self-hosted text and heading families and refuses unknown ones',()=>{const both=structuredClone(value);both.typography={family:'plex-arabic',display:'cairo'};expect(chromeProblems(both)).toEqual([]);const textOnly=structuredClone(value);textOnly.typography={family:'plex-arabic'};expect(chromeProblems(textOnly)).toEqual([]);const badFamily=structuredClone(value);badFamily.typography={family:'comic'};expect(chromeProblems(badFamily).length).toBeGreaterThan(0);const badDisplay=structuredClone(value);badDisplay.typography={family:'serif',display:'comic'};expect(chromeProblems(badDisplay).length).toBeGreaterThan(0)});
it('preserves the server-owned follow_workspace flag without blocking saves',()=>{const next:SiteSettingsValue={...structuredClone(value),follow_workspace:true};expect(chromeProblems(next)).toEqual([]);const bad=structuredClone(next);(bad as Record<string,unknown>).follow_workspace='yes';expect(chromeProblems(bad).some(e=>e.includes('follow_workspace'))).toBe(true)});

it('warns while a logo has no alt text and no site name to stand in for it',()=>{
 const logoOnly=structuredClone(value);
 logoOnly.header!.logo='https://cdn.example.com/logo.svg';
 delete logoOnly.header!.brand;
 expect(logoAltNotice(logoOnly)).toMatch(/نص بديل/);
 expect(logoAltNotice({...logoOnly,header:{...logoOnly.header!,logo_alt:'Allwirya'}})).toBe(null);
 expect(logoAltNotice({...logoOnly,header:{...logoOnly.header!,brand:'Allwirya'}})).toBe(null);
 expect(logoAltNotice(value)).toBe(null);
});

it('accepts the show-brand-with-logo switch losslessly and refuses a non-boolean',()=>{
 const next=structuredClone(value);
 next.header!.logo='https://cdn.example.com/logo.svg';
 next.header!.show_brand_with_logo=true;
 expect(chromeProblems(next)).toEqual([]);
 const bad=structuredClone(next);
 (bad.header as any).show_brand_with_logo='yes';
 expect(chromeProblems(bad)).not.toEqual([]);
});

it('refuses a nav link that has no name of its own',()=>{
 // The add buttons used to prefill "New link", so an untouched link shipped to the
 // public header labelled "New link" pointing at the site root. The label starts
 // empty now and this guard is what stops it reaching a save.
 const next=structuredClone(value);
 next.header!.links=[{label:'',href:'/'}];
 expect(chromeProblems(next)).not.toEqual([]);
 const named=structuredClone(value);
 named.header!.links=[{label:'Store',href:'/'}];
 expect(chromeProblems(named)).toEqual([]);
});

const withLinks = (links: unknown[]) => ({ header: { brand: "Shop", links, actions: [] } }) as never;

it('drops a row the owner added and has not filled in, instead of blocking the save',()=>{
  const typed = withLinks([{label:'About',href:'/about'},{label:'',href:'/'}]);
  // As typed, the blank row is a problem the panel would report...
  expect(chromeProblems(typed).length).toBeGreaterThan(0);
  // ...but it carries nothing, so it is dropped before checking and saving.
  const pruned = pruneBlankLinks(typed);
  expect(pruned.header!.links).toEqual([{label:'About',href:'/about'}]);
  expect(chromeProblems(pruned)).toEqual([]);
});

it('keeps a row that has a label, and still refuses it while its link is wrong',()=>{
  const pruned = pruneBlankLinks(withLinks([{label:'Careers',href:'javascript:alert(1)'}]));
  expect(pruned.header!.links).toHaveLength(1);
  expect(chromeProblems(pruned).some((p) => p.includes('navigation row 1'))).toBe(true);
});

it('names the row that needs attention',()=>{
  const problems = chromeProblems(withLinks([{label:'About',href:'/about'},{label:'',href:'/'}]));
  expect(problems.some((p) => p.includes('navigation row 2'))).toBe(true);
});

// The panel writes the label of the language being edited into `labels` and leaves the plain
// `label` empty, so a row named only per language is a named row everywhere the save looks.
it('accepts nav, footer, bar and icon rows named only per language',()=>{
  const next:SiteSettingsValue={header:{brand:'Shop',links:[{label:'',labels:{ar:'الرئيسية',en:'Home'},href:'/'}],actions:[],
    bar_links:[{label:'',labels:{en:'Parts'},href:'/shop/parts'}],icons:[{icon:'cart',label:'',labels:{ar:'السلة'},href:'/cart'}],
    bar_cta_labels:{ar:'احجز',en:'Book'},bar_cta_href:'/contact'},
   footer:{lines:[],links:[{label:'',labels:{ar:'السياسات',en:'Policies'},href:'/policies'}],groups:[{title:'',title_labels:{en:'Shop'},links:[{label:'',labels:{ar:'كل المنتجات'},href:'/shop'}]}]}};
  expect(chromeProblems(next)).toEqual([]);
  expect(pruneBlankLinks(next)).toEqual(next);
});

it('still refuses a row with no label in any language, and names it',()=>{
  for(const row of [{label:'',labels:{},href:'/x'},{label:'',href:'/x'},{href:'/x'}]){
    const problems=chromeProblems(withLinks([{label:'About',href:'/about'},row]));
    expect(problems.some(p=>p.includes('navigation row 2')&&p.includes('label'))).toBe(true);
  }
  const icon={header:{brand:'Shop',links:[],actions:[],icons:[{icon:'cart',label:'',href:'/cart'}]}} as never;
  expect(chromeProblems(icon).length).toBeGreaterThan(0);
});

it('keeps a Home row at / that is named only per language instead of pruning it as blank',()=>{
  const pruned=pruneBlankLinks(withLinks([{label:'',labels:{ar:'الرئيسية'},href:'/'},{label:'',labels:{ar:'',en:''},href:'/'}]));
  expect(pruned.header!.links).toEqual([{label:'',labels:{ar:'الرئيسية'},href:'/'}]);
});

it('saves per-language labels trimmed, with a cleared language dropped',()=>{
  const typed={header:{brand:'Shop',links:[{label:'',labels:{ar:'المتجر ',en:''},href:'/shop'}],actions:[],
    icons:[{icon:'cart',label:'',labels:{ar:'',en:' Cart'},href:'/cart'},{icon:'globe',label:'',href:'/'}],bar_cta_labels:{ar:'',en:'Book '}}} as never;
  expect(chromeProblems(typed).length).toBeGreaterThan(0);
  const tidy=pruneBlankLinks(typed);
  expect(tidy.header!.links).toEqual([{label:'',labels:{ar:'المتجر'},href:'/shop'}]);
  expect(tidy.header!.icons).toEqual([{icon:'cart',label:'',labels:{en:'Cart'},href:'/cart'}]);
  expect(tidy.header!.bar_cta_labels).toEqual({en:'Book'});
  expect(chromeProblems(tidy)).toEqual([]);
});

// The appearance save used to ask about "the test workspace" and say "No public production site
// is connected here" on a live shop. It now says what the save does on this site.
it('the appearance save question says when public pages change, in both interface languages',()=>{
 const follows=appearanceSaveQuestion({follow_workspace:true});
 const own=appearanceSaveQuestion({});
 expect(follows).toContain('على طول');
 expect(own).toContain('لما تنشرها تاني');
 setUILang('en');
 try{
  expect(t(follows)).toBe("Save the site appearance for every page? It is shared by all pages and is not saved in this page's draft. Pages that are already public show it right away.");
  expect(t(own)).toBe("Save the site appearance for every page? It is shared by all pages and is not saved in this page's draft. Each public page shows it the next time you publish that page.");
  for(const text of [t(follows),t(own),follows,own]){expect(text).not.toMatch(/test workspace|production site/i);expect(text).not.toContain('التجريبية')}
 }finally{setUILang('en')}
});
