import {it,expect} from 'vitest';
import {toPageTree,type PageNode} from './pagetree';
import {initialProject} from './model';
import {changeStructure} from './nativeStructure';
import {nativeNodes,nativeUndo,assertNativeTree} from './nativeTree';
import {readableName,blockCatalog,createPreset} from './nativePresets';
it('adds editable presets with unique IDs while leaving prior content untouched',()=>{
 const tree=toPageTree(initialProject),original=structuredClone(tree);
 let state={tree,past:[] as typeof tree[],future:[] as typeof tree[]};
 for(const preset of ['hero','story','callout','check_list','icon_list','category_cards'] as const){const before=state;state=changeStructure(state,{kind:'preset',preset});expect(nativeUndo(state).tree).toEqual(before.tree);assertNativeTree(state.tree);}
 expect(state.tree.children!.slice(0,tree.children!.length)).toEqual(tree.children);
 const ids=nativeNodes(state.tree).map(n=>n.id);expect(new Set(ids).size).toBe(ids.length);expect(tree).toEqual(original);
});
it('leads the product card with its image and keeps the text-first order as a preset',()=>{
 const tree=toPageTree(initialProject);
 const kinds=(preset:'product_card'|'product_card_text')=>{
  const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset});
  assertNativeTree(state.tree);
  const row=state.tree.children![state.tree.children!.length-1];
  return (row.children![0].children??[]).map(n=>n.type);
 };
 expect(kinds('product_card')).toEqual(['image','heading','text']);
 expect(kinds('product_card_text')).toEqual(['heading','text','image']);
 expect(blockCatalog.some(b=>b.id==='product_card_text')).toBe(true);
});
it('puts the card picture in a square frame so a row of cards shares one baseline',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'product_card'});
 assertNativeTree(state.tree);
 const row=state.tree.children![state.tree.children!.length-1];
 const picture=(row.children![0].children??[]).find(n=>n.type==='image')!;
 expect(picture.settings.desktop?.frame).toBe('square');
 expect(picture.settings.desktop?.rounded).toBe(true);
});
it('uses readable content names without exposing markup',()=>{
 expect(readableName({id:'n_test',type:'text',settings:{},content:{en:{html:'<p>Hello <b>world</b></p>'}}})).toBe('Hello world');
});
it('contact_form preset is a valid native tree with a real form block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'contact_form'});
 assertNativeTree(state.tree);
 const forms=nativeNodes(state.tree).filter(n=>n.type==='form');
 expect(forms).toHaveLength(1);
 expect(forms[0].settings.desktop?.field_name).toBe(true);
 expect(forms[0].content.en?.email_label).toBe('Email');
 expect(readableName(forms[0])).toBe('Contact us');
});
it('account preset is a valid native tree with one account block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'account'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='account');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.send_label).toBe('Send me a code');
 expect(blocks[0].content.en?.verify_label).toBe('Verify');
 // Interactive blocks label by type in the layers list, like cart and checkout.
 expect(readableName(blocks[0])).toBe('حساب العميل');
});
it('services_catalog preset is a valid native tree with one catalogue block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'services_catalog'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='services_catalog');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.title).toBe('Our services');
 expect(blocks[0].content.en?.starting_price_label).toBe('Starting from');
 const entry=blockCatalog.find(b=>b.id==='services_catalog');
 expect(entry?.category).toBe('Catalog');
});
it('the block library lists the account block under Functions',()=>{
 const entry=blockCatalog.find(b=>b.id==='account');
 expect(entry?.category).toBe('Functions');
 expect(entry?.description).toContain('WhatsApp');
});
it('account_addresses preset is a valid native tree with one address block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'account_addresses'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='account_addresses');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.save_label).toBe('Save address');
 expect(blocks[0].content.en?.default_label).toBe('Make default');
});
it('the block library lists the address book under Functions',()=>{
 const entry=blockCatalog.find(b=>b.id==='account_addresses');
 expect(entry?.category).toBe('Functions');
 expect(entry?.description).toContain('Up to ten');
});
it('account_orders preset is a valid native tree with one orders block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'account_orders'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='account_orders');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.status_out_for_delivery).toBe('Out for delivery');
});
it('the block library lists the order history under Functions',()=>{
 const entry=blockCatalog.find(b=>b.id==='account_orders');
 expect(entry?.category).toBe('Functions');
 expect(entry?.description).toContain('Read-only');
});
it('account_wishlist preset is a valid native tree with one wishlist block',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'account_wishlist'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='account_wishlist');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.remove_label).toBe('Remove');
});
it('the block library lists the saved items under Functions',()=>{
 const entry=blockCatalog.find(b=>b.id==='account_wishlist');
 expect(entry?.category).toBe('Functions');
 expect(entry?.description).toContain('save-for-later');
});
it('service_request preset is a valid native tree with one request block and no price',()=>{
 const tree=toPageTree(initialProject);
 const state=changeStructure({tree,past:[] as typeof tree[],future:[] as typeof tree[]},{kind:'preset',preset:'service_request'});
 assertNativeTree(state.tree);
 const blocks=nativeNodes(state.tree).filter(n=>n.type==='service_request');
 expect(blocks).toHaveLength(1);
 expect(blocks[0].content.en?.title).toBe('Request a service');
 expect(JSON.stringify(blocks[0].content)).not.toMatch(/price|EGP/i);
 const entry=blockCatalog.find(b=>b.id==='service_request');
 expect(entry?.category).toBe('Catalog');
});

// Rule zero: a block's default has to make it look finished and do its job,
// without forcing one visual style across every site.
it('callout carries its own contrast, the hero stays light and finished, the story stays neutral',()=>{
 const tree=toPageTree(initialProject);
 const desk=(n:PageNode)=>((n.settings?.desktop??{}) as unknown) as Record<string,unknown>;
 const callout=createPreset(tree,'callout');
 expect(desk(callout)).toMatchObject({background:'dark',bleed:true});
 const copy=callout.children![0];
 expect(desk(copy)).toMatchObject({padding:'s'});
 const tones=nativeNodes(copy).filter(n=>n.type==='heading'||n.type==='text').map(n=>desk(n).tone);
 expect(tones.length).toBeGreaterThan(0);
 expect(tones.every(t=>t==='on_dark')).toBe(true);
 expect(nativeNodes(callout).find(n=>n.type==='button')?.settings.desktop).toMatchObject({style:'soft'});

 const hero=createPreset(tree,'hero');
 expect(desk(hero).background).toBeUndefined();
 expect(desk(hero).bleed).toBeUndefined();
 expect(nativeNodes(hero).find(n=>n.type==='heading')?.settings.desktop).toMatchObject({level:1,size:'l'});
 expect(desk(hero.children![0]).padding).toBe('l');

 const story=createPreset(tree,'story');
 expect(desk(story).background).toBeUndefined();
});

it('inserts every preset at 16 padding, except the hero which stays spacious',()=>{
 // Five short blocks on a rebuilt page came to 640px of mostly nothing because the presets
 // inserted at 64 (or 32): a reader scrolling a page of headings saw gaps, not content. Every
 // preset now inserts at 16 ("s"); the hero is the one band that is meant to be spacious.
 const kinds=['story','callout','features','quote','contact','content_card','card_row','contact_form','services_catalog'] as const;
 const tree=toPageTree(initialProject);
 for(const kind of kinds){
  const made=createPreset(tree,kind);
  const paddings=nativeNodes(made).flatMap(n=>[n.settings?.desktop?.padding,n.settings?.mobile?.padding]).filter(Boolean) as string[];
  const large=paddings.filter(p=>p==='m'||p==='l'||p==='xl');
  expect({kind,large}).toEqual({kind,large:[]});
 }
 const heroPaddings=nativeNodes(createPreset(tree,'hero')).map(n=>n.settings?.desktop?.padding).filter(Boolean);
 expect(heroPaddings).toContain('l');
});
