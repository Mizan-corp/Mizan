import {describe,expect,it} from 'vitest';
import {deadLinkCount,internalTargets} from './deadLinks';

const tree={content:{en:{title:'Home'}},children:[
 {content:{ar:{href:'/about'},en:{href:'/about'}}},
 {content:{en:{href:'https://example.com/x'}}},
 {content:{en:{href:'#top'}}},
 {content:{en:{href:'/store/?page=2#items'}}},
]};
const chrome={header:{links:[{label:'Home',href:'/'},{label:'Cart',href:'/cart'}],actions:[],bar_links:[]},
 footer:{links:[{label:'Contact',href:'/contact'}],groups:[{title:'More',links:[{label:'Blog',href:'/blog'}]}]}};
const link=(href:string)=>({content:{en:{href}}});
const page=(slug:string,extra:{status?:string;is_home?:boolean}={})=>({slug,...extra});

describe('internalTargets',()=>{
 it('keeps this site paths only, one per element, ignoring off-site and anchors',()=>{
  // The /about element carries the link in both languages: one element, one link.
  expect(internalTargets(tree,chrome)).toEqual(['/about','/store/?page=2#items','/','/cart','/contact','/blog']);
 });
});

describe('deadLinkCount',()=>{
 it('a draft page counts as having a page, so a page still being built stays quiet',()=>{
  expect(deadLinkCount(link('/about'),null,[page('about',{status:'draft'})])).toBe(0);
 });

 it('an archived page does not serve, so it does not count',()=>{
  expect(deadLinkCount(link('/about'),null,[page('about',{status:'archived'})])).toBe(1);
 });

 it('a path with no page at all is counted',()=>{
  expect(deadLinkCount(link('/nowhere'),null,[page('about',{status:'published'})])).toBe(1);
 });

 it('warns about the root only when no page is marked home',()=>{
  expect(deadLinkCount(link('/'),null,[page('home',{status:'published'})])).toBe(1);
  expect(deadLinkCount(link('/'),null,[page('home',{status:'published',is_home:true})])).toBe(0);
 });

 it('reads the header, footer, actions and footer-group links too',()=>{
  const pages=[page('home',{status:'published',is_home:true})];
  expect(deadLinkCount(null,{header:{links:[{href:'/cart'}],actions:[{href:'/go'}],bar_links:[{href:'/bar'}]},footer:{links:[{href:'/contact'}],groups:[{links:[{href:'/blog'}]}]}},pages)).toBe(5);
 });

 it('strips a query and a hash before matching, and trailing slashes',()=>{
  expect(deadLinkCount(link('/store/?page=2#items'),null,[page('store',{status:'published'})])).toBe(0);
  expect(deadLinkCount(link('/store/'),null,[page('store',{status:'published'})])).toBe(0);
 });

 it('does not count off-site, anchor, mailto or tel targets',()=>{
  const none=[page('home',{status:'published',is_home:true})];
  for(const href of ['https://example.com/x','#top','mailto:a@b.test','tel:+201234567890','//evil.test/x'])expect(deadLinkCount(link(href),null,none)).toBe(0);
 });
});
