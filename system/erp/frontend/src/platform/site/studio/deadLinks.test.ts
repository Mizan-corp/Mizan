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

describe('deadLinkCount',()=>{
 it('counts only this site paths, ignoring off-site, anchors and query or hash',()=>{
  expect(internalTargets(tree,chrome)).toEqual(['/about','/store/?page=2#items','/','/cart','/contact','/blog']);
 });

 it('treats a draft page as having a page, so a link to a page being built is quiet',()=>{
  const pages=[{slug:'about',status:'draft'},{slug:'cart',status:'published',is_home:true},{slug:'contact',status:'published'},{slug:'store',status:'draft'}];
  expect(deadLinkCount(tree,chrome,pages)).toBe(1);
 });

 it('does not count an archived page as serving',()=>{
  const pages=[{slug:'about',status:'archived'},{slug:'cart',status:'published',is_home:true},{slug:'contact',status:'published'},{slug:'store',status:'published'}];
  expect(deadLinkCount(tree,chrome,pages)).toBe(1);
 });

 it('warns about the root only when no page is marked home',()=>{
  const pages=[{slug:'about',status:'published'},{slug:'cart',status:'published'},{slug:'contact',status:'published'},{slug:'blog',status:'published'},{slug:'store',status:'published'}];
  expect(deadLinkCount(tree,chrome,pages)).toBe(1);
  expect(deadLinkCount(tree,chrome,[...pages,{slug:'home',status:'published',is_home:true}])).toBe(0);
 });

 it('counts a link whose path has no page at all',()=>{
  expect(deadLinkCount({content:{en:{href:'/nowhere'}}},null,[])).toBe(1);
  expect(deadLinkCount({content:{en:{href:'/nowhere'}}},null,[{slug:'nowhere',status:'published'}])).toBe(0);
 });
});
