import {cardProblem,assertCardScope} from './nativeCards';
import {iconNames} from './nativeIcons';
import {bindingProblem,itemBindingProblem,itemBindingSchema,itemRouteBindingProblem,itemRouteBindingSchema,repeatProblem,cardRepeatProblem,cardSlotProblem,repeatCardSchema,repeatCategorySchema,type NativeCardRepeat} from './nativeBindings';
import type { PageNode } from './pagetree';

export type NativeDevice = 'desktop' | 'tablet' | 'mobile';
export type NativeIconItem = { icon: string; text: string };
export type NativeEdit = { kind: 'content'; id: string; lang: 'en'|'ar'; field: string; value: string } | { kind: 'setting'; id: string; device: NativeDevice; field: string; value: string|number|boolean|number[]|null } | { kind: 'icons'; id: string; lang: 'en'|'ar'; items: NativeIconItem[] };
const ICON_NAME = /^[A-Z][A-Za-z0-9]{1,40}$/;
export function iconItemsProblem(value: unknown): string | null {
  if (!Array.isArray(value) || value.length > 24) return 'Icon items must be a list of at most 24 entries.';
  for (const entry of value) {
    if (!entry || typeof entry !== 'object' || Array.isArray(entry)) return 'Each icon item must be an object.';
    const e = entry as Record<string, unknown>;
    if (typeof e.icon !== 'string' || !ICON_NAME.test(e.icon)) return 'Icon names use the bounded set, e.g. Check.';
    if (typeof e.text !== 'string' || e.text.length > 120) return 'Icon item text must be at most 120 characters.';
    if (Object.keys(e).some(k => !['icon','text'].includes(k))) return 'Icon items carry icon and text only.';
  }
  return null;
}
const spacing = ['none','xs','s','m','l','xl'];
const align = ['start','center','end'];
const shadow = ['s','m','l'];
const gradient = ['soft','brand','dark'];
const hover = ['lift','glow'];
const widthBasic = ['auto','full','half','third','two_thirds','fit'];
const widthFull = ['auto','full','half','third','two_thirds','three_fifths','fit'];
// A card that is one link may not hold a control the anchor would swallow. Mirrors
// CARD_LINK_CONFLICTS in the shared page-tree manifest (system/core/backend/app/framework).
const CARD_LINK_CONFLICTS=new Map<string,string>([['button','a button'],['form','a form'],['add_to_cart','an add-to-cart button']]);
// Deliberately bounded authoring subset, not the complete platform validator.
const settings: Record<string, Record<string, readonly (string|number|boolean)[]>> = {
  section:{visible:[true,false],padding:spacing,shadow,gradient,gap:spacing,background:['background','card','primary','dark','dark_raised'],max_width:['narrow','normal','wide','full'],background_dim:['none','soft','strong']},
  columns:{visible:[true,false],columns:[1,2,3,4,5,6],gap:spacing,stack:[true,false],reverse:[true,false],bleed:[true,false],background:['background','card','primary','dark','dark_raised']},
  column:{visible:[true,false],width:widthBasic,shadow,gradient,hover,padding:spacing,align,background:['background','card','primary','dark','dark_raised'],border:['none','hairline','strong','brand'],rounded:[true,false],min_height:['s','m','l'],background_dim:['none','soft','strong'],background_fit:['cover','end_band'],content_width:['full','three_fifths']},
  card:{visible:[true,false],border:['none','hairline','strong','brand'],padding:spacing,background:['background','card','primary','dark','dark_raised'],shadow,rounded:[true,false],hover},
  heading:{visible:[true,false],level:[1,2,3,4,5,6],align,width:widthFull,size:['auto','s','m','l'],wrap:['normal','balance'],tone:['primary','muted','on_dark'],icon:iconNames()},
  text:{visible:[true,false],align,width:widthFull,variant:['body','eyebrow','note','check_list','bullet_list','number_list'],tone:['primary','muted','on_dark']},
  image:{visible:[true,false],width:widthBasic,shadow,hover,rounded:[true,false],frame:['none','square'],art:['none','sculpture','sculpture_alt']},
  button:{visible:[true,false],style:['primary','secondary','ghost','soft'],align,hover},
  icon_list:{visible:[true,false],gap:spacing},
  gallery:{visible:[true,false],mode:['grid','slider'],gap:spacing},
  video_embed:{visible:[true,false],aspect:['16:9','4:3','1:1']},
  spacer:{visible:[true,false],height:spacing},divider:{visible:[true,false],style:['solid','dashed','dotted']},
  icon:{visible:[true,false],icon:iconNames(),size:['s','m','l'],tone:['none','primary','dark','card'],align},
  form:{visible:[true,false],field_name:[true,false],field_phone:[true,false],field_email:[true,false],layout:['stack','inline'],align:['start','center']},
  cart:{visible:[true,false]},
  add_to_cart:{visible:[true,false],style:['primary','secondary','ghost','soft'],align},
  // Projection-generated, never authored: the storefront appends one save-for-later
  // control per rendered product card (manifest wishlist_toggle, design D9). The studio
  // has to know the type because the live preview validates and renders the projected
  // tree, and a type this map does not list is refused as an unsupported node. Keep it in
  // step with projectionNodeTypes in nativeCards.ts and with card_projection.py; the
  // platform test test_projection_types_are_known_to_the_studio fails when they drift.
  wishlist_toggle:{visible:[true,false],style:['primary','secondary','ghost','soft']},
  checkout:{visible:[true,false]},
  maintenance_track:{visible:[true,false]},
  account:{visible:[true,false]},
  account_addresses:{visible:[true,false]},
  account_orders:{visible:[true,false]},
  account_wishlist:{visible:[true,false]},
  services_catalog:{visible:[true,false]},service_request:{visible:[true,false]},
  // ADR-020: the page title band and the empty state (mirrors the shared manifest).
  page_band:{visible:[true,false],size:['normal','compact'],surface:['dark','primary','card'],crumbs:[true,false]},
  empty_state:{visible:[true,false],icon:iconNames(),search:[true,false]},
  // ADR-020 Phase 2: the shop's blocks, drawn on the canvas by the server (P2-D7), and the home hero.
  product_listing:{visible:[true,false],per_page:['12','24'],filters:[true,false],sort:['new','price_asc','price_desc','name'],scope:['all','route']},
  product_detail:{visible:[true,false],related:[true,false],whatsapp:[true,false]},
  product_rail:{visible:[true,false],source:['new','category'],limit:[3,4,5,6,7,8,9,10,11,12]},
  category_tiles:{visible:[true,false],limit:[3,4,5,6,7,8,9,10,11,12]},
  module_strip:{visible:[true,false],limit:[2,3,4,5,6]},
  shop_hero:{visible:[true,false],surface:['dark','primary'],f1_icon:iconNames(),f2_icon:iconNames(),f3_icon:iconNames(),f4_icon:iconNames()},
};
// Content keys that hold a URL: an image source (`src`, the title band's `image`) or a link
// (`href` and the empty state's `*_href`). Mirrors the manifest's "url" and "href" kinds.
const urlKind=(key:string):'image'|'link'|null=>key==='src'||key==='image'?'image':(key==='href'||key.endsWith('_href'))?'link':null;
const fields: Record<string, Record<string, number>> = {section:{},columns:{},column:{},card:{href:2000},heading:{text:600,href:2000},text:{html:40000},image:{src:2000,alt:500,href:2000},button:{label:120,href:2000},icon_list:{},gallery:{},video_embed:{},module_strip:{title:120},spacer:{},divider:{},icon:{},form:{title:120,name_label:40,email_label:40,phone_label:40,message_label:40,submit_label:40,success_message:200},cart:{title:120,empty_message:200,qty_label:40,update_label:40,remove_label:40,total_label:40},checkout:{title:120,name_label:40,phone_label:40,address_label:40,notes_label:40,submit_label:40,success_message:200,order_label:40},maintenance_track:{title:120,code_label:40,phone_label:40,submit_label:40,not_found_text:200},account:{title:120,phone_label:40,send_label:40,code_label:40,verify_label:40,signed_in_message:200,signout_label:40,error_text:200},account_addresses:{title:120,empty_text:200,label_label:40,name_label:40,phone_label:40,address_label:40,save_label:40,delete_label:40,default_label:40,default_badge:40,saved_text:200,error_text:200,full_text:200,signin_text:200},account_orders:{title:120,empty_text:200,signin_text:200,status_pending:40,status_confirmed:40,status_preparing:40,status_out_for_delivery:40,status_completed:40,status_cancelled:40},account_wishlist:{title:120,empty_text:200,signin_text:200,remove_label:40},add_to_cart:{label:80,product:80},wishlist_toggle:{label:80,product:80},services_catalog:{title:120,empty_message:200,starting_price_label:40},page_band:{title:120,lead:300,image:2000,image_alt:120},empty_state:{title:120,text:300,primary_label:40,primary_href:2000,secondary_label:40,secondary_href:2000},product_listing:{title:120,empty_message:200},product_detail:{related_title:120},product_rail:{title:120,more_label:40,more_href:2000},category_tiles:{title:120,more_label:40,more_href:2000},shop_hero:{eyebrow:80,title:120,lead:300,primary_label:40,primary_href:2000,secondary_label:40,secondary_href:2000,f1_title:60,f1_text:160,f1_href:2000,f2_title:60,f2_text:160,f2_href:2000,f3_title:60,f3_text:160,f3_href:2000,f4_title:60,f4_text:160,f4_href:2000},service_request:{title:120,intro:300,name_label:40,phone_label:40,service_label:40,note_label:40,submit_label:40,success_message:200,empty_message:200}};
// Content a page may already carry that this editor keeps as it is and doesn't change: a video's or a
// map's address, and a gallery's pictures. The same rules as the manifest's "embed" and "images" kinds.
const EMBED=/^https:\/\/((www\.youtube|www\.youtube-nocookie)\.com\/embed\/|(www|maps)\.google\.com\/maps\/embed)[^\s\\<>"']*$/;
const kept: Record<string,(key:string,value:unknown)=>boolean> = {
  video_embed:(key,value)=>key==='url'&&typeof value==='string'&&value.length<=2000&&EMBED.test(value),
  gallery:(key,value)=>key==='images'&&Array.isArray(value)&&value.length<=24&&value.every(x=>!!x&&typeof x==='object'&&Object.keys(x).every(k=>k==='src'||k==='alt')
    &&typeof x.src==='string'&&safeNativeUrl(x.src,true)&&(x.alt===undefined||typeof x.alt==='string'&&x.alt.length<=300)),
};
// Free-text URL settings (validated with safeNativeUrl, image rules), rendered as text
// inputs in the inspector instead of choice selects. Mirrored from the manifest's "url" kind.
const urlSettings: Record<string, readonly string[]> = {section:['background_image'],column:['background_image']};
// Free numeric settings written by border/divider drags (never arbitrary CSS). A null edit
// removes the key, resetting the block to content-based sizing. Mirrored from the manifest.
const tracksRule=(v:unknown)=>Array.isArray(v)&&v.length>=2&&v.length<=12&&v.every(x=>typeof x==='number'&&Number.isFinite(x)&&x>=0.2&&x<=8);
const minHeightPxRule=(v:unknown)=>typeof v==='number'&&Number.isInteger(v)&&v>=40&&v<=1200;
const widthPctRule=(v:unknown)=>typeof v==='number'&&Number.isInteger(v)&&v>=10&&v<=100;
const freeSettings: Record<string, Record<string,(v:unknown)=>boolean>> = {};
for(const type of Object.keys(settings))freeSettings[type]={min_height_px:minHeightPxRule};
for(const type of ['heading','text','image','button','gallery','video_embed','icon_list'])freeSettings[type]={...freeSettings[type],width_pct:widthPctRule};
freeSettings.columns={...freeSettings.columns,tracks:tracksRule};
freeSettings.module_strip={...freeSettings.module_strip,pages:v=>typeof v==='string'&&v.length<=200};  // the address of the module's pages
const motion={animation:['none','fade','rise','slide','zoom'],animation_speed:['quick','normal','slow'],animation_delay:['none','short','long']};
for(const schema of Object.values(settings))Object.assign(schema,motion);
export function safeNativeUrl(value: string, image = false): boolean {
  if (!value) return true;
  // An apostrophe is a legal URL character (a sub-delimiter), so ?text=I'd is accepted as typed
  // instead of having to be hand-encoded as %27. It never breaks markup: every href is emitted
  // inside a double-quoted attribute, and an image address stays strict because it can land in a
  // style value. This mirrors page_url in app/framework/manifest.py.
  const breaking = image ? /[\x00-\x20\x7f\\<>"']/ : /[\x00-\x20\x7f\\<>"]/;
  if (breaking.test(value) || value.startsWith('//')) return false;
  if (value.startsWith('/')) return true;
  if (!image && value.startsWith('#')) return true;
  try { const u=new URL(value); return ['http:','https:'].includes(u.protocol) && !u.username && !u.password && (!u.port || ['80','443'].includes(u.port)); } catch { return false; }
}
export function nativeSettingChoices(type: string) { return settings[type] ?? {}; }
export function nativeSettingTypes(): string[] { return Object.keys(settings); }
// A field that refuses text must say so. The inspector shows this the moment a value reaches
// its limit, so a rejected fill is visible instead of silently dropped.
export function fieldLimitNotice(length: number, max: number, ar: boolean): string | null {
  if (!Number.isFinite(max) || max <= 0) return null;
  if (length >= max) {
    return ar
      ? `الحد الأقصى ${max} حرف. النص الطويل مكانه بلوك نص.`
      : `Limit reached: ${max} characters. Long copy belongs in a text block.`;
  }
  if (length > max * 0.8) return `${length}/${max}`;
  return null;
}
export function nativeSettingUrls(type: string) { return urlSettings[type] ?? []; }
export function nativeContentFields(type: string) { return fields[type] ?? {}; }
export function nativeNodes(tree: PageNode): PageNode[] { return [tree,...(tree.children ?? []).flatMap(nativeNodes)]; }

export function assertNativeTree(tree: PageNode): void {
  if (new TextEncoder().encode(JSON.stringify(tree)).length > 200000) throw Error('Tree exceeds the native editor limit.');
  const ids = new Set<string>(); let count=0;
  const visit=(n: PageNode, parent: string|null, depth: number) => {
    if (!n || typeof n !== 'object' || !settings[n.type] || !/^n_[a-z0-9]{4,16}$/.test(n.id) || ids.has(n.id) || ++count > 500 || depth > 12) throw Error('Unsupported node, duplicate ID or tree limit.');
    if(n.bindings!==undefined){const kind=n.bindings.schema===itemBindingSchema?'item':n.bindings.schema===itemRouteBindingSchema?'route':'scalar';const problem=kind==='item'?itemBindingProblem(n.bindings,n.type):kind==='route'?itemRouteBindingProblem(n.bindings,n.type):bindingProblem(n.bindings,n.type);if(problem)throw Error('Unsupported dynamic binding. Source is protected.');}
    if(n.repeat!==undefined){
      const cardRepeat=(n.repeat.schema===repeatCardSchema||n.repeat.schema===repeatCategorySchema)?(n.repeat as NativeCardRepeat):undefined;
      const problem=cardRepeat?cardRepeatProblem(cardRepeat,n.type)||cardSlotProblem(n.children,cardRepeat.slots)||(n.children??[]).some(c=>c.bindings||c.repeat||c.card):repeatProblem(n.repeat,n.type);
      if(problem||n.bindings)throw Error('Unsupported repeat template.');
    }
    if(n.card!==undefined&&(cardProblem(n.card,n.type)||n.bindings||n.repeat))throw Error('Unsupported product card.');
    ids.add(n.id);
    if (Object.keys(n).some(k=>!['id','type','settings','content','children','bindings','repeat','card'].includes(k))) throw Error('Unsupported node metadata. Source is protected.');
    if (parent === null ? n.type !== 'section' : parent === 'section' ? n.type !== 'columns' : parent === 'columns' ? n.type !== 'column' : parent === 'column' ? ['section','columns','column'].includes(n.type) : parent === 'card' ? ['section','columns','column','card'].includes(n.type) : true) throw Error('Unsupported composition.');
    // A card that is one link cannot also hold a button, a form or the add-to-cart block: a
    // link inside a link is not valid HTML, and the browser would break the card open.
    // Mirrors page_problems().
    if (n.type==='card' && Object.values(n.content).some(c=>!!c && typeof c==='object' && typeof (c as Record<string,unknown>).href==='string' && !!(c as Record<string,unknown>).href)) {
      const clash=(n.children??[]).find(c=>CARD_LINK_CONFLICTS.has(c.type));
      if (clash) throw Error(`A card that is one link cannot also hold ${CARD_LINK_CONFLICTS.get(clash.type)}.`);
    }
    if (!n.settings || !n.content || typeof n.settings !== 'object' || typeof n.content !== 'object' || Array.isArray(n.settings) || Array.isArray(n.content)) throw Error('Malformed node fields.');
    for (const [device,values] of Object.entries(n.settings)) {
      if (!['desktop','tablet','mobile'].includes(device) || !values || typeof values!=='object' || Array.isArray(values)) throw Error('Unsupported device settings.');
      for (const [key,value] of Object.entries(values)) {
        if ((urlSettings[n.type] ?? []).includes(key)) {
          if (typeof value !== 'string' || !safeNativeUrl(value, true) || /[();]/.test(value)) throw Error('Unsupported image address. Source is protected.');
        } else if (freeSettings[n.type]?.[key]) {
          if (!freeSettings[n.type][key](value)) throw Error('Unsupported setting. Source is protected.');
        } else if (!settings[n.type][key]?.includes(value as string|number|boolean)) throw Error('Unsupported setting. Source is protected.');
      }
    }
    for (const [lang,values] of Object.entries(n.content)) {
      if (!['en','ar'].includes(lang) || !values || typeof values!=='object' || Array.isArray(values)) throw Error('Unsupported language content.');
      for (const [key,value] of Object.entries(values)) {
        if (n.type==='icon_list'&&key==='items') {
          if (iconItemsProblem(value)) throw Error('Unsupported icon list.');
          continue;
        }
        if (kept[n.type]?.(key,value)) continue;
        if (!(key in fields[n.type]) || typeof value!=='string' || value.length > fields[n.type][key]) throw Error('Unsupported content field.');
        if (urlKind(key) && !safeNativeUrl(value,urlKind(key)==='image')) throw Error('Unsupported URL.');
      }
    }
    if (n.children !== undefined && !Array.isArray(n.children)) throw Error('Malformed children.');
    if (!['section','columns','column','card'].includes(n.type) && n.children?.length) throw Error('Leaf node has children.');
    if (n.type==='columns' && ((n.children?.length ?? 0)<1 || (n.children?.length ?? 0)>12)) throw Error('A row needs one to twelve columns.');
    for(const child of n.children ?? []) visit(child,n.type,depth+1);
  };
  visit(tree,null,0);
  assertCardScope(tree);
  const repeated=nativeNodes(tree).filter(n=>n.repeat);if(repeated.length>1)throw Error('Only one bounded repeat template is supported.');
}
export function editNativeTree(tree: PageNode, edit: NativeEdit): PageNode {
  assertNativeTree(tree);
  const next=structuredClone(tree), node=nativeNodes(next).find(n=>n.id===edit.id);
  if(!node) throw Error('Node not found.');
  if(edit.kind==='content') {
    if(!['en','ar'].includes(edit.lang) || !(edit.field in fields[node.type]) || edit.value.length>fields[node.type][edit.field]) throw Error('Unsupported content edit.');
    if(urlKind(edit.field)&&!safeNativeUrl(edit.value,urlKind(edit.field)==='image')) throw Error('Use a safe URL.');
    node.content={...node.content,[edit.lang]:{...node.content[edit.lang],[edit.field]:edit.value}};
  } else if (edit.kind==='icons') {
    if(!['en','ar'].includes(edit.lang) || node.type!=='icon_list' || iconItemsProblem(edit.items)) throw Error('Unsupported icon list edit.');
    node.content={...node.content,[edit.lang]:{...node.content[edit.lang],items:edit.items.map(e=>({icon:e.icon,text:e.text}))}};
  } else {
    if(!['desktop','tablet','mobile'].includes(edit.device)) throw Error('Unsupported setting edit.');
    if((urlSettings[node.type]??[]).includes(edit.field)){
      if(typeof edit.value!=='string'||!safeNativeUrl(edit.value,true)||/[();]/.test(edit.value)) throw Error('Use a safe URL.');
    } else if(edit.value!==null&&freeSettings[node.type]?.[edit.field]){
      if(!freeSettings[node.type][edit.field](edit.value)) throw Error('Unsupported setting edit.');
    } else if(edit.value!==null&&!settings[node.type][edit.field]?.includes(edit.value as string)) throw Error('Unsupported setting edit.');
    const deviceSettings: PageNode['settings'][string]={...node.settings[edit.device]};
    if(edit.value===null)delete deviceSettings[edit.field];else deviceSettings[edit.field]=edit.value;
    node.settings={...node.settings,[edit.device]:deviceSettings};
  }
  assertNativeTree(next);return next;
}
export type NativeHistory = { tree: PageNode; past: PageNode[]; future: PageNode[] };
export function nativeChange(state: NativeHistory, edit: NativeEdit): NativeHistory {
  const tree=editNativeTree(state.tree,edit);
  if(JSON.stringify(tree)===JSON.stringify(state.tree))return state;
  return {tree,past:[...state.past.slice(-29),state.tree],future:[]};
}
export function nativeUndo(s: NativeHistory): NativeHistory { const tree=s.past.at(-1);return tree?{tree,past:s.past.slice(0,-1),future:[s.tree,...s.future]}:s; }
export function nativeRedo(s: NativeHistory): NativeHistory { const tree=s.future[0];return tree?{tree,past:[...s.past,s.tree],future:s.future.slice(1)}:s; }

export function nativeTreeKey(value: unknown): string {
  const canonical=(v:unknown):unknown=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b)).map(([k,x])=>[k,canonical(x)])):v;
  return JSON.stringify(canonical(value));
}
