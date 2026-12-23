import {describe,it,expect} from 'vitest';
import {newPagePayload} from './newPage';
import type {PageNode} from './pagetree';
import {assertNativeTree,nativeNodes} from './nativeTree';
describe('new native page',()=>{
 it('creates editable S2 content with an exact title and address',()=>{
  const p=newPagePayload({titles:{en:'  My page  '},slug:'my-page'});
  assertNativeTree(p.tree);
  expect(p.titles).toEqual({en:'My page'});
  expect(p.slug).toBe('my-page');
  expect(nativeNodes(p.tree).at(-1)?.content.en).toEqual({text:'My page'});
 });
 it('preserves Arabic without inventing a transliterated address',()=>{
  const p=newPagePayload({titles:{ar:'صفحتي'},slug:'about-us'});
  assertNativeTree(p.tree);
  expect(p.titles).toEqual({ar:'صفحتي'});
  expect(nativeNodes(p.tree).at(-1)?.content.ar).toEqual({text:'صفحتي'});
 });
 it('keeps both content languages when both titles are given',()=>{
  const p=newPagePayload({titles:{ar:'من نحن',en:'About us'},slug:'about'});
  assertNativeTree(p.tree);
  expect(p.titles).toEqual({ar:'من نحن',en:'About us'});
  expect(nativeNodes(p.tree).at(-1)?.content).toEqual({ar:{text:'من نحن'},en:{text:'About us'}});
 });
 it('allocates distinct ids without reusing existing page identity',()=>{
  const input={titles:{en:'One'},slug:'one'};
  const a=newPagePayload(input),b=newPagePayload(input);
  const ids=[...nativeNodes(a.tree),...nativeNodes(b.tree)].map(n=>n.id);
  expect(new Set(ids).size).toBe(ids.length);
 });
 it('refuses empty, excessive and invalid input instead of fixing silently',()=>{
  for(const titles of [{}, {ar:' '}, {en:'   '}, {ar:'x'.repeat(121)}, {en:'x'.repeat(121)}])
   expect(()=>newPagePayload({titles,slug:'valid'})).toThrow();
  for(const slug of ['','UPPER','a b','/about','a--b','-abc','abc-','x'.repeat(81)])
   expect(()=>newPagePayload({titles:{en:'Title'},slug})).toThrow();
 });
});

// Rule zero: a page that begins as an unstyled surface is the defect. The body
// column arrives as the card the content_card preset uses, so a fresh page
// looks finished before anyone styles it. Existing pages are untouched: this
// runs only when a page is created.
it('a new page body arrives as a finished card',()=>{
 const {tree}=newPagePayload({slug:'about',titles:{en:'About'}});
 const desk=(n:PageNode)=>((n.settings?.desktop??{}) as unknown) as Record<string,unknown>;
 const body=tree.children![0].children![0];
 expect(body.type).toBe('column');
 expect(desk(body)).toMatchObject({background:'card',rounded:true,shadow:'m',padding:'l'});
 expect(body.children![0].type).toBe('heading');
});

// ADR-020: the Studio's new page opens with the title band, not a white card holding its name.
it('a new Studio page opens with the title band and a finished card for its content',()=>{
 const {tree}=newPagePayload({slug:'about',titles:{ar:'من نحن',en:'About'}},{band:true});
 assertNativeTree(tree);
 const desk=(n:PageNode)=>((n.settings?.desktop??{}) as unknown) as Record<string,unknown>;
 const band=tree.children![0].children![0].children![0];
 expect(band.type).toBe('page_band');
 expect(band.content).toEqual({});   // prints the page title, follows a rename
 const body=tree.children![1].children![0];
 expect(desk(body)).toMatchObject({background:'card',rounded:true,shadow:'m',padding:'l'});
 expect(nativeNodes(tree).filter(n=>n.type==='heading')).toEqual([]);
});
