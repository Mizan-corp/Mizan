import {nativeTreeKey,safeNativeUrl} from './nativeTree';
import type {SiteSettingsValue} from './sitePages';
export type ChromePart='header'|'footer';
export type ChromeVariant='header_inline'|'header_centered'|'header_band'|'footer_split'|'footer_stacked';
export const chromeCatalog:{id:ChromeVariant;part:ChromePart;name:string}[]=[{id:'header_inline',part:'header',name:'Inline navigation'},{id:'header_centered',part:'header',name:'Centered navigation'},{id:'header_band',part:'header',name:'Navigation band'},{id:'footer_split',part:'footer',name:'Split footer'},{id:'footer_stacked',part:'footer',name:'Stacked footer'}];
export function chromePreset(value:SiteSettingsValue,variant:ChromeVariant):SiteSettingsValue{
 const next=structuredClone(value);
 if(variant.startsWith('header_'))next.header={...next.header,brand:next.header?.brand??'Your brand',links:next.header?.links??[{label:'About',href:'/about'},{label:'Contact',href:'/contact'}],actions:next.header?.actions??[],layout:variant==='header_centered'?'centered':variant==='header_band'?'band':'inline'};
 else next.footer={...next.footer,lines:next.footer?.lines??['Your brand. Your story.'],links:next.footer?.links??[{label:'Contact',href:'/contact'}],layout:variant==='footer_stacked'?'stacked':'split'};
 return next;
}
/** A chrome label value: a plain string or a per-language object {ar?, en?}. */
export function labelProblem(value:unknown,limit=40):string|null{
 if(typeof value==='string')return (!value.trim()||value.length>limit||value!==value.trim())?`Label must be 1-${limit} characters without outer spaces.`:null;
 if(!value||typeof value!=='object'||Array.isArray(value))return 'A per-language label must be an object with ar and/or en.';
 const map=value as Record<string,unknown>;
 for(const key of Object.keys(map)){if(!['ar','en'].includes(key))return 'A per-language label carries ar and en only.';
  const text=map[key];if(typeof text!=='string'||!text.trim()||text.length>limit||text!==text.trim())return `Each language label must be 1-${limit} characters without outer spaces.`;}
 return null;
}
/** True when a chrome row names itself in at least one language: the plain `label` or a
 * per-language `labels` entry. The Studio writes the language being edited into `labels`, so
 * a row typed there has an empty plain label and is still a named row. */
export function hasLinkLabel(link:unknown):boolean{
 if(!link||typeof link!=='object')return false;
 const l=link as Record<string,unknown>;
 if(typeof l.label==='string'&&l.label.trim())return true;
 const labels=l.labels;
 return !!labels&&typeof labels==='object'&&!Array.isArray(labels)&&Object.values(labels as Record<string,unknown>).some(v=>typeof v==='string'&&!!v.trim());
}
/** A link row the owner has added but not filled in yet: no label in any language, and the
 * placeholder href. It carries nothing, so it is dropped before the save is checked and sent -
 * otherwise one added row made the whole shared design unsavable, with nothing in the row itself
 * to say what was wrong. A row named only per language (a Home row pointing at /) is kept. */
export function blankLink(link:unknown):boolean{
 if(!link||typeof link!=='object')return false;
 const l=link as Record<string,unknown>;
 return (l.label===undefined||typeof l.label==='string')&&!hasLinkLabel(l)&&(l.href===undefined||l.href===''||l.href==='/');
}
/** The per-language labels as they are saved: trimmed, a cleared language dropped, and no
 * object at all once both are cleared. The server stores exactly this shape, so the save
 * round-trips instead of reading back as a different value. */
function tidyLabels<T extends Record<string,unknown>>(row:T):T{
 const labels=row.labels;
 if(!labels||typeof labels!=='object'||Array.isArray(labels))return row;
 const kept=Object.fromEntries(Object.entries(labels as Record<string,unknown>).map(([k,v])=>[k,typeof v==='string'?v.trim():v]).filter(([,v])=>v!==''));
 const next:Record<string,unknown>={...row};
 if(Object.keys(kept).length)next.labels=kept;else delete next.labels;
 return next as T;
}
function tidyField(owner:Record<string,unknown>,field:string){
 const raw=owner[field];if(!raw||typeof raw!=='object'||Array.isArray(raw))return;
 const tidy=tidyLabels({labels:raw}).labels;
 if(tidy)owner[field]=tidy;else delete owner[field];
}
const tidyRows=(rows:unknown)=>Array.isArray(rows)?rows.filter(l=>!blankLink(l)).map(l=>l&&typeof l==='object'&&!Array.isArray(l)?tidyLabels({...(l as Record<string,unknown>),label:(l as Record<string,unknown>).label??''}):l):rows;
export function pruneBlankLinks(value:SiteSettingsValue):SiteSettingsValue{
 const next=structuredClone(value) as any;
 for(const part of ['header','footer']as const){const s=next[part];if(!s)continue;
  for(const field of (part==='header'?['links','actions','bar_links','icons']:['links']))if(Array.isArray(s[field]))s[field]=tidyRows(s[field]);
  if(part==='footer'&&Array.isArray(s.groups))s.groups=s.groups.map((g:any)=>{if(!g||typeof g!=='object')return g;const next={...g,links:tidyRows(g.links)};tidyField(next,'title_labels');return next;});
  if(part==='header'){tidyField(s,'bar_cta_labels');tidyField(s,'brand_labels');}
 }
 return next as SiteSettingsValue;
}
/** A link row's own problem, or null. Shared by every chrome row kind. */
function linkRowProblem(l:any):'shape'|'label'|'href'|null{
 if(!l||typeof l!=='object'||Array.isArray(l))return 'shape';
 if(l.labels!==undefined&&!!labelProblem(l.labels))return 'shape';
 if(l.label!==undefined&&(typeof l.label!=='string'||l.label!==l.label.trim()||l.label.length>40))return 'label';
 if(!hasLinkLabel(l))return 'label';
 if(typeof l.href!=='string'||l.href.length>200||!safeNativeUrl(l.href)||!(/^(\/|#|https:\/\/)/.test(l.href)))return 'href';
 return null;
}
/** Refuse a lossy shared save. Unknown metadata stays in memory but is not silently dropped by API normalization. */
export function chromeProblems(value:SiteSettingsValue):string[]{
 const errors:string[]=[];
 const contrast=(a:string,b:string)=>{const luminance=(hex:string)=>{const c=[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);return .2126*c[0]+.7152*c[1]+.0722*c[2]};const x=luminance(a),y=luminance(b);return (Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
 const light=value.colors?.light;
 if(light)for(const [fg,bg]of [['foreground','background'],['foreground','card'],['primary-foreground','primary'],['dark-foreground','dark']]){const a=light[fg],b=light[bg];if(a&&b&&/^#[0-9a-fA-F]{6}$/.test(a)&&/^#[0-9a-fA-F]{6}$/.test(b)&&contrast(a,b)<4.5)errors.push('Increase contrast between '+fg+' and '+bg+' to at least 4.5:1.');}

 const devH=(s:any)=>{if(!s||typeof s!=='object'||Array.isArray(s))return undefined;const o:Record<string,unknown>={};if(s.density==='comfortable'||s.density==='compact')o.density=s.density;if(s.hide_search===true)o.hide_search=true;if(s.hide_bar===true)o.hide_bar=true;return Object.keys(o).length?o:undefined};
 const normalized=structuredClone(value);
 for(const part of ['header','footer']as const){const s=value[part];if(s)normalized[part]=(part==='header'?{brand:(value.header?.brand??'').trim(),links:value.header?.links??[],actions:value.header?.actions??[],...(value.header?.logo_alt?{logo_alt:value.header.logo_alt}:{}),...(value.header?.layout?{layout:value.header.layout}:{}),...(value.header?.surface?{surface:value.header.surface}:{}),...(value.header?.sticky!==undefined?{sticky:value.header.sticky}:{}),...(value.header?.logo?{logo:value.header.logo}:{}),...(value.header?.search_enabled!==undefined?{search_enabled:value.header.search_enabled}:{}),...(value.header?.search_target?{search_target:value.header.search_target}:{}),...(value.header?.search_placeholder?.trim()?{search_placeholder:value.header.search_placeholder.trim()}:{}),...(value.header?.search_style?{search_style:value.header.search_style}:{}),...(value.header?.bar_style?{bar_style:value.header.bar_style}:{}),...(value.header?.density?{density:value.header.density}:{}),...(value.header?.row_align?{row_align:value.header.row_align}:{}),...(value.header?.row_gap?{row_gap:value.header.row_gap}:{}),...(value.header?.element_order?.length?{element_order:value.header.element_order}:{}),...(value.header?.gap_px!==undefined?{gap_px:value.header.gap_px}:{}),...(devH(value.header?.tablet)?{tablet:devH(value.header?.tablet)}:{}),...(devH(value.header?.mobile)?{mobile:devH(value.header?.mobile)}:{}),...(value.header?.icons?{icons:value.header.icons}:{}),...(value.header?.bar_links?{bar_links:value.header.bar_links}:{}),...(value.header?.bar_cta_label?.trim()?{bar_cta_label:value.header.bar_cta_label.trim()}:{}),...(value.header?.bar_cta_labels?{bar_cta_labels:value.header.bar_cta_labels}:{}),...(value.header?.brand_labels?{brand_labels:value.header.brand_labels}:{}),...(value.header?.search_placeholder_labels?{search_placeholder_labels:value.header.search_placeholder_labels}:{}),...(value.header?.bar_cta_href?{bar_cta_href:value.header.bar_cta_href}:{}),...(value.header?.show_brand_with_logo===true?{show_brand_with_logo:true}:{})}:{lines:value.footer?.lines??[],links:value.footer?.links??[],...(value.footer?.layout?{layout:value.footer.layout}:{}),...(value.footer?.surface?{surface:value.footer.surface}:{}),...(value.footer?.groups?.length?{groups:value.footer.groups}:{}),...(value.footer?.socials?.length?{socials:value.footer.socials}:{})})as never;}
 if(nativeTreeKey(normalized)!==nativeTreeKey(value))errors.push('Shared settings are not in the supported lossless format.');

 if(value.colors&&(Object.keys(value.colors).some(k=>k!=='light')||!value.colors.light||Object.entries(value.colors.light).some(([k,v])=>!['background','foreground','card','primary','primary-foreground','dark','dark-foreground','dark-raised'].includes(k)||!/^#[0-9a-fA-F]{6}$/.test(v))))errors.push('Shared colors contain unsupported values.');
 if(value.typography&&(Object.keys(value.typography).some(k=>k!=='family'&&k!=='display')||!['sans-serif','serif','monospace','plex-arabic','exo'].includes(value.typography.family??'')||(value.typography.display!==undefined&&!['cairo','plex-arabic','exo'].includes(value.typography.display))))errors.push('Shared typography is not supported.');
 if(value.shape&&(Object.keys(value.shape).some(k=>k!=='radius')||!Number.isInteger(value.shape.radius)||value.shape.radius!<0||value.shape.radius!>64))errors.push('Shared shape is not supported.');

 if(Object.keys(value).some(k=>!['header','footer','colors','typography','shape','follow_workspace','storefront','seo'].includes(k)))errors.push('Shared settings contain fields this editor cannot preserve.');
 if(value.follow_workspace!==undefined&&typeof value.follow_workspace!=='boolean')errors.push('Shared follow_workspace flag is not a boolean.');
 if(value.seo!==undefined&&(!value.seo||typeof value.seo!=='object'||Object.keys(value.seo).some(k=>k!=='index')||value.seo.index!==true))errors.push('The search engine switch must be on or absent.');
 if(value.storefront!==undefined&&(!value.storefront||typeof value.storefront!=='object'||(value.storefront as {version?:unknown}).version!==1))errors.push('The storefront look must be version 1.');
 for(const part of ['header','footer'] as const){const section=value[part];if(!section)continue;
  if(Object.keys(section).some(k=>!(part==='header'?['brand','logo','logo_alt','links','actions','layout','surface','sticky','search_enabled','search_target','search_placeholder','search_style','bar_style','density','row_align','row_gap','gap_px','element_order','tablet','mobile','icons','bar_links','bar_cta_label','bar_cta_labels','bar_cta_href','search_placeholder_labels','show_brand_with_logo','brand_labels']:['lines','links','groups','socials','layout','surface']).includes(k)))errors.push('Shared '+part+' has unsupported fields.');
  // One message per offending row, naming the row: a single sentence for every link said nothing
  // about which one was wrong, so an added empty row read as a panel that refused to save.
  for(const field of part==='header'?['links','actions','bar_links']:['links']){const links=(section as Record<string,unknown>)[field];if(links===undefined)continue;
   const label=field==='actions'?'action':field==='bar_links'?'category bar row':'navigation row';
   if(!Array.isArray(links)||links.length>(field==='actions'?4:field==='bar_links'?12:8)){errors.push('Too many '+field+': keep it to '+(field==='actions'?4:field==='bar_links'?12:8)+'.');continue;}
   links.forEach((l:any,i:number)=>{const row=i+1;
     const problem=l&&typeof l==='object'&&Object.keys(l).some(k=>!['label','href','labels'].includes(k))?'shape':linkRowProblem(l);
     if(problem==='shape')errors.push('The '+label+' '+row+' carries a field this editor cannot keep. Remove it and add it again.');
     else if(problem==='label')errors.push('The '+label+' '+row+' needs a label of 1-40 characters in at least one language.');
     else if(problem==='href')errors.push('The '+label+' '+row+' needs a /path, #anchor or https:// link.');
   });}
 }
 if(value.header?.brand!==undefined&&(value.header.brand.length>80||value.header.brand!==value.header.brand.trim()))errors.push('Brand must have no outer spaces and at most 80 characters.');
 if(value.header?.logo!==undefined&&(typeof value.header.logo!=='string'||!value.header.logo||value.header.logo!==value.header.logo.trim()||value.header.logo.length>300||!/^(\/|https:\/\/)/.test(value.header.logo)||!safeNativeUrl(value.header.logo,true)))errors.push('استخدم عنوان /مسار أو https:// سليم للوجو، من غير مسافات زيادة.');
 if(value.header?.logo_alt!==undefined&&(typeof value.header.logo_alt!=='string'||!value.header.logo_alt||value.header.logo_alt!==value.header.logo_alt.trim()||value.header.logo_alt.length>120||/[\u0000-\u001f]/.test(value.header.logo_alt)))errors.push('نص بديل اللوجو لازم يكون من غير مسافات زيادة، وبحد أقصى 120 حرف.');
 const footerSocials=value.footer?.socials;
 if(footerSocials!==undefined&&(!Array.isArray(footerSocials)||footerSocials.length>6||footerSocials.some(s=>!s||Object.keys(s).some(k=>!['icon','label','href'].includes(k))||!['whatsapp','facebook','instagram','x','youtube','linkedin'].includes(s.icon as string)||typeof s.label!=='string'||s.label!==s.label.trim()||!s.label.trim()||s.label.length>40||typeof s.href!=='string'||s.href.length>200||!safeNativeUrl(s.href)||!/^(\/|#|https:\/\/)/.test(s.href))))errors.push('كل أيقونة تواصل تحتاج أيقونة مدعومة وتسمية قصيرة ولينك سليم.');
 const footerGroups=value.footer?.groups;
 if(footerGroups!==undefined&&(!Array.isArray(footerGroups)||footerGroups.length>4||footerGroups.some(g=>!g||Object.keys(g).some(k=>!['title','title_labels','links'].includes(k))||(g.title_labels!==undefined&&!!labelProblem(g.title_labels))||typeof g.title!=='string'||g.title!==g.title.trim()||g.title.length>40||(!g.title.trim()&&!hasLinkLabel({labels:g.title_labels}))||!Array.isArray(g.links)||g.links.length>6||g.links.some(l=>!l||Object.keys(l).some(k=>!['label','href','labels'].includes(k))||!!linkRowProblem(l)))))errors.push('كل مجموعة لينكات فوتر تحتاج عنوان قصير وحتى ٦ لينكات سليمة.');
 if(value.header?.search_enabled!==undefined&&typeof value.header.search_enabled!=='boolean')errors.push('Header search flag is not a boolean.');
 if(value.header?.show_brand_with_logo!==undefined&&typeof value.header.show_brand_with_logo!=='boolean')errors.push('Header show-brand-with-logo flag is not a boolean.');
 if(value.footer?.surface!==undefined&&!['default','dark'].includes(value.footer.surface))errors.push('Footer surface is not supported.');
 if(value.header?.search_target!==undefined&&(typeof value.header.search_target!=='string'||value.header.search_target.length>200||!/^\//.test(value.header.search_target)||!safeNativeUrl(value.header.search_target)))errors.push('استخدم مسار /داخلي سليم لصفحة نتائج البحث.');
 if(value.header?.brand_labels!==undefined&&labelProblem(value.header.brand_labels,80))errors.push('اسم البراند لازم يكون من غير مسافات زيادة وبحد أقصى ٨٠ حرف في كل لغة.');
 if(value.header?.bar_cta_labels!==undefined&&labelProblem(value.header.bar_cta_labels))errors.push('تسمية زر الشريط لازم تكون من غير مسافات زيادة وبحد أقصى ٤٠ حرف في كل لغة.');
 if(value.header?.search_placeholder_labels!==undefined&&labelProblem(value.header.search_placeholder_labels,80))errors.push('نص خانة البحث لازم يكون من غير مسافات زيادة وبحد أقصى ٨٠ حرف في كل لغة.');
 if(value.header?.search_placeholder!==undefined&&(typeof value.header.search_placeholder!=='string'||value.header.search_placeholder!==value.header.search_placeholder.trim()||value.header.search_placeholder.length>80))errors.push('نص خانة البحث لازم يكون من غير مسافات زيادة وبحد أقصى ٨٠ حرف.');
  for(const[f,opts]of[['search_style',['filled','outline']],['bar_style',['pills','plain']],['density',['comfortable','compact']],['row_align',['start','center','end','between','around','evenly']],['row_gap',['tight','wide']]]as const){const v=(value.header as Record<string,unknown>|undefined)?.[f];if(v!==undefined&&!(opts as readonly string[]).includes(v as string))errors.push('قيمة '+f+' في الترويسة غير مدعومة.')}
  if(value.header?.gap_px!==undefined&&(typeof value.header.gap_px!=='number'||!Number.isInteger(value.header.gap_px)||value.header.gap_px<0||value.header.gap_px>64))errors.push('قيمة gap_px في الترويسة غير مدعومة.');
  for(const dev of['tablet','mobile']as const){const s=(value.header as any)?.[dev];if(s!==undefined){if(!s||typeof s!=='object'||Array.isArray(s)||Object.keys(s).some(k=>!['density','hide_search','hide_bar'].includes(k)))errors.push('تجاوزات ترويسة الجهاز غير مدعومة.');else{if(s.density!==undefined&&!['comfortable','compact'].includes(s.density))errors.push('قيمة density في تجاوزات الجهاز غير مدعومة.');for(const k of['hide_search','hide_bar']as const)if(s[k]!==undefined&&typeof s[k]!=='boolean')errors.push('قيمة '+k+' في تجاوزات الجهاز غير مدعومة.')}}}
  if(value.header?.element_order!==undefined&&(!Array.isArray(value.header.element_order)||value.header.element_order.length>3||value.header.element_order.some(t=>!['brand','search','icons'].includes(t as string))||new Set(value.header.element_order).size!==value.header.element_order.length))errors.push('ترتيب عناصر الترويسة غير مدعوم.')
 const headerIcons=value.header?.icons;
 if(headerIcons!==undefined&&(!Array.isArray(headerIcons)||headerIcons.length>6||headerIcons.some(ic=>!ic||Object.keys(ic).some(k=>!['icon','label','labels','badge','href'].includes(k))||!['whatsapp','cart','heart','user','phone','globe'].includes(ic.icon)||(ic.badge!==undefined&&typeof ic.badge!=='boolean')||!!linkRowProblem({label:ic.label,labels:ic.labels,href:ic.href}))))errors.push('كل أيقونة ترويسة تحتاج نوع معروف وتسمية قصيرة ورابط سليم.');
 if(value.header?.bar_cta_label!==undefined&&(typeof value.header.bar_cta_label!=='string'||value.header.bar_cta_label!==value.header.bar_cta_label.trim()||value.header.bar_cta_label.length>40))errors.push('تسمية زر الشريط من غير مسافات زيادة وبحد أقصى ٤٠ حرف.');
 if(value.header?.bar_cta_href!==undefined&&(typeof value.header.bar_cta_href!=='string'||value.header.bar_cta_href.length>200||!safeNativeUrl(value.header.bar_cta_href)||!/^(\/|#|https:\/\/)/.test(value.header.bar_cta_href)))errors.push('رابط زر الشريط لازم يكون /مسار أو #عنصر أو https:// سليم.');
 if(value.header?.layout&&!['inline','centered','band'].includes(value.header.layout))errors.push('Unsupported header layout.');
 if(value.header?.surface&&!['default','dark'].includes(value.header.surface))errors.push('Unsupported header surface.');
 if(value.header?.sticky!==undefined&&typeof value.header.sticky!=='boolean')errors.push('Unsupported header sticky.');
 if(value.footer?.layout&&!['split','stacked'].includes(value.footer.layout))errors.push('Unsupported footer layout.');
 if((value.footer?.lines?.length??0)>4)errors.push('Use at most four footer lines.');
 if(value.footer?.lines?.some(l=>labelProblem(l,120)))errors.push('Footer lines must be 1-120 characters without outer spaces, in either language.');
 return errors;
   }

/**
 * A logo with no alt text and no site name to stand in for it prints an unlabelled image
 * on every published page. A published page carries the settings snapshot taken when it
 * was published, so the author has to hear this while editing and at save time rather
 * than from an audit afterwards.
 */
/** The question before the site's appearance is saved. It is shared by every page and is
    not part of a page draft. A site that follows the workspace's look shows the change on
    its public pages right away (the server re-snapshots them on save); a site with its own
    look shows it on each public page the next time that page is published. The sentence
    used to say "test workspace… no public production site is connected here", which was
    false on a live shop. */
export function appearanceSaveQuestion(value:SiteSettingsValue):string{
 return value.follow_workspace===true
  ?'تحفظ شكل الموقع لكل الصفحات؟ الشكل ده مشترك بين كل الصفحات ومش بيتحفظ جوه مسودة الصفحة. الصفحات المنشورة للناس هتظهر بيه على طول.'
  :'تحفظ شكل الموقع لكل الصفحات؟ الشكل ده مشترك بين كل الصفحات ومش بيتحفظ جوه مسودة الصفحة. كل صفحة منشورة للناس هتظهر بيه لما تنشرها تاني.';
}
export function logoAltNotice(value:SiteSettingsValue):string|null{
 const logo=(value.header?.logo??'').trim();
 if(!logo)return null;
 if((value.header?.logo_alt??'').trim())return null;
 if((value.header?.brand??'').trim())return null;
 return 'اللوجو مش معاه نص بديل ولا اسم موقع، فكل صفحة منشورة هتطبع الصورة من غير وصف لقارئ الشاشة. اكتب نص بديل للوجو أو اسم الموقع.';
}
