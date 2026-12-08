import {describe,expect,it} from 'vitest';
import {hasBindings,hasDataReads,serviceSources} from './nativeBindings';

type Tree=Parameters<typeof hasDataReads>[0];
const page=(...children:unknown[])=>({id:'n_root1',type:'section',settings:{desktop:{}},content:{},children}) as unknown as Tree;
const column=(...children:unknown[])=>({id:'n_col001',type:'column',settings:{desktop:{}},content:{},children});
const block=(id:string,type:string,extra:Record<string,unknown>={})=>({id,type,settings:{desktop:{}},content:{},...extra});

describe('what a page reads from business data',()=>{
 it('reads nothing on a static page',()=>{
  const tree=page(column(block('n_txt001','text')));
  expect(hasBindings(tree)).toBe(false);
  expect(hasDataReads(tree)).toBe(false);
  expect(serviceSources(tree)).toEqual([]);
 });
 it('counts the services catalogue and names the help desk source',()=>{
  const tree=page(column(block('n_svc001','services_catalog')));
  expect(hasDataReads(tree)).toBe(true);
  expect(serviceSources(tree)).toEqual(['helpdesk.services']);
 });
 it('counts the request form the same way',()=>{
  const tree=page(column(block('n_req001','service_request')));
  expect(hasDataReads(tree)).toBe(true);
  expect(serviceSources(tree)).toEqual(['helpdesk.services']);
 });
 it('names the source once when both blocks are present',()=>{
  const tree=page(column(block('n_svc001','services_catalog')),column(block('n_req001','service_request')));
  expect(serviceSources(tree)).toEqual(['helpdesk.services']);
 });
 it('still counts a binding as business data',()=>{
  const tree=page(column(block('n_head01','heading',{bindings:{schema:'mizan.binding.experimental.v0',content:{en:{text:{module:'inventory',source:'products'}}}}})));
  expect(hasDataReads(tree)).toBe(true);
  expect(serviceSources(tree)).toEqual([]);
 });
});
