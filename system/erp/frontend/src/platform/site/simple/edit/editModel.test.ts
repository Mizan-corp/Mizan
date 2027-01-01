import {describe,it,expect} from 'vitest';
import type {PageNode} from '../../studio/pagetree';
import {assertNativeTree} from '../../studio/nativeTree';
import kit from './kitPages.fixture.json';
import {backgroundOf,backgroundSlot,change,findNode,history,htmlFromPlain,iconItems,imageAlt,imageSrc,isPlainHtml,moveSection,parsePrice,plainFromHtml,
 readText,redo,removeSection,resolveTap,sectionIndexOf,sectionKind,sectionLocked,sections,setAlt,setBackground,setIconText,setImage,setText,
 textIsPlain,tooLong,undo,walk} from './editModel';

// The kit's own pages (kit.build_pages for a bilingual retail shop), so the editor is tested on
// the trees owners actually get.
const pages=kit as unknown as Record<'home'|'shop'|'product'|'checkout'|'policies',PageNode>;
const home=pages.home;
const banner=sections(home)[0];
const [title,line,button]=banner.children![0].children!;

describe('what a tap means',()=>{
 it('opens the text sheet for a heading, a paragraph and a button label',()=>{
  expect(resolveTap(home,[title.id,banner.children![0].id,banner.id,home.id],{})).toEqual({kind:'text',id:title.id,field:'text',type:'heading'});
  expect(resolveTap(home,[line.id],{})).toMatchObject({kind:'text',field:'html'});
  expect(resolveTap(home,[button.id],{})).toMatchObject({kind:'text',field:'label'});
 });
 it('opens the product sheet for any part of a drawn product card',()=>{
  expect(resolveTap(home,['n_clonedname0001','n_clonedcard0001','n_row'],{n_clonedcard0001:'p-1'})).toEqual({kind:'product',productId:'p-1'});
 });
 it('names the icon-list row, and the title of an interactive block',()=>{
  const list=walk(home).find(n=>n.type==='icon_list')!;
  expect(resolveTap(home,[list.id],{},2)).toEqual({kind:'icon',id:list.id,index:2});
  const checkout=walk(pages.checkout).find(n=>n.type==='checkout')!;
  expect(resolveTap(pages.checkout,[checkout.id],{})).toMatchObject({kind:'text',field:'title'});
 });
 it('keeps data out of the text sheet, and a plain band means the section only',()=>{
  const bound=walk(pages.product).find(n=>n.bindings)!;
  expect(resolveTap(pages.product,[bound.id],{})).toEqual({kind:'data'});
  expect(resolveTap(home,[banner.children![0].id,banner.id],{})).toEqual({kind:'none'});
  expect(resolveTap(home,['n_header'],{})).toEqual({kind:'none'});
 });
 it('finds the section from anything inside it',()=>{
  expect(sectionIndexOf(home,[title.id])).toBe(0);
  expect(sectionIndexOf(home,[sections(home)[3].id])).toBe(3);
  expect(sectionIndexOf(home,['n_unknown'])).toBe(null);
 });
});

describe('text',()=>{
 it('reads paragraphs as lines and writes them back the way the kit does',()=>{
  expect(plainFromHtml('<p>فحص مجاني</p><p>وضمان &amp; سعر</p>')).toBe('فحص مجاني\nوضمان & سعر');
  expect(htmlFromPlain('سطر <1>\n\nسطر 2')).toBe('<p>سطر &lt;1&gt;</p><p>سطر 2</p>');
  expect(plainFromHtml(htmlFromPlain('a\nb'))).toBe('a\nb');
  expect(isPlainHtml('<p>a</p><p>b<br>c</p>')).toBe(true);
  expect(isPlainHtml('<p>a <a href="/x">b</a></p>')).toBe(false);
  expect(isPlainHtml('<ul><li>a</li></ul>')).toBe(false);
 });
 it('edits one language and leaves the other as it was',()=>{
  const next=setText(home,title.id,'text','ar','صيانة الكمبيوتر في السويس');
  const n=findNode(next,title.id)!;
  expect(readText(n,'text','ar')).toBe('صيانة الكمبيوتر في السويس');
  expect(readText(n,'text','en')).toBe(readText(title,'text','en'));
  expect(readText(title,'text','ar')).not.toBe('صيانة الكمبيوتر في السويس');
  expect(()=>assertNativeTree(next)).not.toThrow();
 });
 it('writes a policy paragraph as paragraphs, within the limit',()=>{
  const body=walk(pages.policies).find(n=>n.type==='text')!;
  const next=setText(pages.policies,body.id,'html','en','Returns within 14 days.\nKeep the receipt.');
  expect(findNode(next,body.id)!.content.en.html).toBe('<p>Returns within 14 days.</p><p>Keep the receipt.</p>');
  expect(textIsPlain(body,'html')).toBe(true);
  expect(tooLong('heading','text','x'.repeat(601))).toBe(true);
  expect(tooLong('heading','text','x'.repeat(600))).toBe(false);
 });
 it('gives a language without its own icon list the same rows',()=>{
  const list=walk(home).find(n=>n.type==='icon_list')!;
  const arOnly:PageNode={...list,content:{ar:list.content.ar}};
  const tree=setText(home,title.id,'text','ar','x');
  const withAr={...tree,children:tree.children!.map(r=>r.id===sections(home)[6].id?{...r,children:[{...r.children![0],children:r.children![0].children!.map(c=>c.id===list.id?arOnly:c)}]}:r)};
  const next=setIconText(withAr,list.id,1,'en','You get the price first');
  const en=iconItems(findNode(next,list.id)!,'en');
  expect(en.map(x=>x.icon)).toEqual(iconItems(list,'ar').map(x=>x.icon));
  expect(en[1].text).toBe('You get the price first');
  expect(en[0].text).toBe('');
 });
});

describe('pictures',()=>{
 const img:PageNode={id:'n_img000000000001',type:'image',settings:{},content:{ar:{src:'/uploads/a.png',alt:'قديمة'},en:{alt:'old'}}};
 const tree:PageNode={id:'n_root00000000001',type:'section',settings:{},content:{},children:[{id:'n_row000000000001',type:'columns',settings:{},content:{},children:[{id:'n_col000000000001',type:'column',settings:{},content:{},children:[img]}]}]};
 it('puts a new picture in every language and keeps each description',()=>{
  const next=setImage(tree,img.id,'/uploads/b.webp',['ar','en']);
  const n=findNode(next,img.id)!;
  expect(imageSrc(n,'ar')).toBe('/uploads/b.webp');
  expect(imageSrc(n,'en')).toBe('/uploads/b.webp');
  expect(imageAlt(n,'en')).toBe('old');
  expect(imageAlt(findNode(setAlt(next,img.id,'ar','فني بيصلّح لابتوب'),img.id)!,'ar')).toBe('فني بيصلّح لابتوب');
  expect(resolveTap(tree,[img.id],{})).toEqual({kind:'image',id:img.id});
 });
 it('can put a picture behind the banner, darkened, and take it away again',()=>{
  const col=banner.children![0];
  expect(backgroundSlot(banner)).toBe(col.id);
  expect(backgroundSlot(sections(home)[1])).toBe(null);
  const withPhoto=setBackground(home,col.id,'/uploads/hero.jpg');
  const c=findNode(withPhoto,col.id)!;
  expect(backgroundOf(c)).toBe('/uploads/hero.jpg');
  expect(c.settings.desktop.background_dim).toBe('strong');
  expect(resolveTap(withPhoto,[col.id,banner.id],{})).toEqual({kind:'background',id:col.id});
  expect(()=>assertNativeTree(withPhoto)).not.toThrow();
  const none=findNode(setBackground(withPhoto,col.id,null),col.id)!;
  expect(backgroundOf(none)).toBe('');
  expect(none.settings.desktop.background_dim).toBeUndefined();
 });
});

describe('sections',()=>{
 it('moves a section and keeps every node',()=>{
  const ids=sections(home).map(r=>r.id);
  const next=moveSection(home,0,2);
  expect(sections(next).map(r=>r.id)).toEqual([ids[1],ids[2],ids[0],...ids.slice(3)]);
  expect(walk(next).length).toBe(walk(home).length);
  expect(moveSection(home,0,-1)).toBe(home);
  expect(moveSection(home,0,99)).toBe(home);
 });
 it('deletes a free section, never a working one or the last one',()=>{
  const why=sections(home).findIndex(r=>sectionKind(r)==='list');
  expect(sections(removeSection(home,why)).length).toBe(sections(home).length-1);
  const list=sections(pages.shop).findIndex(r=>walk(r).some(n=>n.card));
  expect(sectionLocked(sections(pages.shop)[list])).toBe(true);
  expect(removeSection(pages.shop,list)).toBe(pages.shop);
  expect(sectionLocked(sections(pages.product)[0])).toBe(true);
  expect(sectionLocked(sections(pages.checkout)[0])).toBe(true);
  // the home page's few products («من منتجاتنا») can go: the shop still lists them all
  const cards=sections(home).findIndex(r=>walk(r).some(n=>n.card));
  expect(sectionLocked(sections(home)[cards])).toBe(false);
  // a form is the contact page's own part; the one-line request form is a section the owner added
  const form=(desktop:Record<string,string|boolean>):PageNode=>({id:'n_formrow00000001',type:'columns',settings:{},content:{},children:[{id:'n_formcol00000001',type:'column',settings:{},content:{},
   children:[{id:'n_form000000000001',type:'form',settings:{desktop},content:{ar:{}}}]}]});
  expect(sectionLocked(form({field_phone:true}))).toBe(true);
  expect(sectionLocked(form({layout:'inline',field_phone:true,field_email:false}))).toBe(false);
  expect(resolveTap(form({layout:'inline'}),['n_form000000000001','n_formcol00000001'],{})).toEqual({kind:'none'});
  expect(resolveTap(form({}),['n_form000000000001'],{}).kind).toBe('text');
  expect([sectionKind(form({field_phone:true})),sectionKind(form({layout:'inline'}))]).toEqual(['form','ask']);
  const one={...home,children:[sections(home)[0]]};
  expect(removeSection(one,0)).toBe(one);
 });
 it('names what a section holds',()=>{
  expect(sections(home).map(sectionKind)).toEqual(['banner','text','text','text','products','text','list','banner']);
 });
});

describe('undo and redo',()=>{
 it('steps back and forward, with typing in one field as one step',()=>{
  let h=history(home);
  h=change(h,setText(h.tree,title.id,'text','ar','أ'),'text:a');
  h=change(h,setText(h.tree,title.id,'text','ar','أب'),'text:a');
  h=change(h,moveSection(h.tree,0,1));
  expect(h.past.length).toBe(2);
  h=undo(h);
  expect(sections(h.tree)[0].id).toBe(banner.id);
  expect(readText(findNode(h.tree,title.id)!,'text','ar')).toBe('أب');
  h=undo(h);
  expect(h.tree).toBe(home);
  expect(undo(h)).toBe(h);
  h=redo(redo(h));
  expect(sections(h.tree)[1].id).toBe(banner.id);
  expect(redo(h)).toBe(h);
 });
});

describe('prices as typed on a phone',()=>{
 it('reads Western and Arabic digits, and refuses anything else',()=>{
  expect(parsePrice('265')).toBe('265');
  expect(parsePrice('٢٦٥')).toBe('265');
  expect(parsePrice('99٫5')).toBe('99.5');
  expect(parsePrice(' 1 250 ')).toBe('1250');
  expect(parsePrice('1,234')).toBe('1234');
  expect(parsePrice('-3')).toBe(null);
  expect(parsePrice('12.345')).toBe(null);
  expect(parsePrice('')).toBe(null);
 });
});
