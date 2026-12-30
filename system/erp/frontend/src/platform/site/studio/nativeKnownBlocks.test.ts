// The advanced editor opens a page only when it knows every block on it. A page with a video, a map,
// a gallery, a space or a divider was refused as a whole («المصدر محمي»).
import {readFileSync} from 'node:fs';
import {describe,expect,it} from 'vitest';
import {readableType,readableTypeAr} from './nativePresets';
import {assertNativeTree,editNativeTree,nativeSettingTypes} from './nativeTree';
import type {PageNode} from './pagetree';

const MAP='https://www.google.com/maps/embed?pb=!1m18!1m12';
const node=(type:string,id:string,content:object={},settings:object={},children?:PageNode[])=>
 ({id:`n_${id}`,type,settings:{desktop:settings},content:{ar:content},...(children?{children}:{})}) as unknown as PageNode;
const page=(...blocks:PageNode[])=>node('section','page0',{},{},[node('columns','row00',{},{},[node('column','col00',{},{},blocks)])]);

describe('the blocks the advanced editor opens',()=>{
 it('knows every block a page may hold, but written code and the canvas',()=>{
  const manifest=readFileSync(`${process.cwd()}/../../core/backend/app/framework/manifest.py`,'utf8');
  const blocks=manifest.slice(manifest.indexOf('PAGE_BLOCKS'));
  const types=[...blocks.slice(0,blocks.indexOf('\n}\n')).matchAll(/^ {4}"([a-z_]+)": \{"version"/gm)].map(m=>m[1]);
  expect(types.length).toBeGreaterThan(20);
  expect(types.filter(type=>!nativeSettingTypes().includes(type)).sort()).toEqual(['canvas','html']);
 });

 it('has a name for each of them in both languages',()=>{
  expect(nativeSettingTypes().filter(type=>!/[\u0600-\u06ff]/.test(readableTypeAr(type)))).toEqual([]);
  expect(nativeSettingTypes().filter(type=>!/^[A-Z][a-z ]+$/.test(readableType(type)))).toEqual([]);
 });

 it('keeps a video, a map, a gallery, a space, a divider and a module\'s newest pages as they are',()=>{
  const tree=page(node('video_embed','video',{url:'https://www.youtube.com/embed/abc'},{aspect:'16:9',width_pct:80}),node('video_embed','map00',{url:MAP}),
   node('gallery','photo',{images:[{src:'/uploads/a.jpg',alt:'المحل'},{src:'/uploads/b.jpg'}]},{mode:'slider',gap:'s'}),
   node('spacer','space',{},{height:'m'}),node('divider','line0',{},{style:'dashed'}),node('module_strip','strip',{title:'الأدلة'},{pages:'guides',limit:3}),node('heading','head0',{text:'زورنا'}));
  expect(()=>assertNativeTree(tree)).not.toThrow();
  const next=editNativeTree(tree,{kind:'content',id:'n_head0',lang:'ar',field:'text',value:'تعالى زورنا'});
  expect(JSON.stringify(next)).toBe(JSON.stringify(tree).replace('زورنا','تعالى زورنا'));
 });

 it('still refuses an address a page may not frame, and pictures it may not show',()=>{
  for(const url of ['https://evil.example/embed/1','http://www.youtube.com/embed/a','https://www.youtube.com/watch?v=a','https://www.google.com/search','https://www.youtube.com/embed/a"onload="x','javascript:alert(1)'])
   expect(()=>assertNativeTree(page(node('video_embed','video',{url}))),url).toThrow();
  for(const images of [[{src:'javascript:x'}],[{src:'/a.jpg',onload:'x'}],[null],'x'])
   expect(()=>assertNativeTree(page(node('gallery','photo',{images}))),JSON.stringify(images)).toThrow();
  expect(()=>editNativeTree(page(node('video_embed','video',{url:MAP})),{kind:'content',id:'n_video',lang:'ar',field:'url',value:'https://evil.example/'})).toThrow();
 });
});
