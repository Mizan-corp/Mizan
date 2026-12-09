import {describe,expect,it} from 'vitest';
import {hasBindings,hasDataReads,blockSources,serviceSources} from './nativeBindings';

type Tree=Parameters<typeof hasDataReads>[0];
const page=(...children:unknown[])=>({id:'n_root1',type:'section',settings:{desktop:{}},content:{},children}) as unknown as Tree;
const column=(...children:unknown[])=>({id:'n_col001',type:'column',settings:{desktop:{}},content:{},children});
const block=(id:string,type:string,extra:Record<string,unknown>={})=>({id,type,settings:{desktop:{}},content:{},...extra});

describe('what a page reads from business data',()=>{
 it('reads nothing on a static page',()=>{
  const tree=page(column(block('n_txt001','text')));
  expect(hasBindings(tree)).toBe(false);
  expect(hasDataReads(tree)).toBe(false);
  expect(blockSources(tree)).toEqual([]);
 });
 it('counts the services catalogue and names the help desk source',()=>{
  const tree=page(column(block('n_svc001','services_catalog')));
  expect(hasDataReads(tree)).toBe(true);
  expect(blockSources(tree)).toEqual(['helpdesk.services']);
 });
 it('counts the request form the same way',()=>{
  const tree=page(column(block('n_req001','service_request')));
  expect(hasDataReads(tree)).toBe(true);
  expect(blockSources(tree)).toEqual(['helpdesk.services']);
 });
 it('names the source once when both blocks are present',()=>{
  const tree=page(column(block('n_svc001','services_catalog')),column(block('n_req001','service_request')));
  expect(blockSources(tree)).toEqual(['helpdesk.services']);
 });
 it('still counts a binding as business data',()=>{
  const tree=page(column(block('n_head01','heading',{bindings:{schema:'mizan.binding.experimental.v0',content:{en:{text:{module:'inventory',source:'products'}}}}})));
  expect(hasDataReads(tree)).toBe(true);
  expect(blockSources(tree)).toEqual([]);
 });

 it('counts the cart block and names the shop catalogue',()=>{
  const tree=page(column(block('n_cart01','cart')));
  expect(hasDataReads(tree)).toBe(true);
  expect(blockSources(tree)).toEqual(['inventory.products']);
  expect(serviceSources(tree)).toEqual([]);
 });
 it('counts the checkout block the same way',()=>{
  const tree=page(column(block('n_chk001','checkout')));
  expect(hasDataReads(tree)).toBe(true);
  expect(blockSources(tree)).toEqual(['inventory.products']);
 });
 it('names both modules once when a page mixes commerce and services',()=>{
  const tree=page(column(block('n_cart01','cart')),column(block('n_svc001','services_catalog')));
  expect(blockSources(tree)).toEqual(['helpdesk.services','inventory.products']);
 });
 it('keeps the service-only view for the call sites that need it',()=>{
  const tree=page(column(block('n_cart01','cart')));
  expect(serviceSources(tree)).toEqual([]);
 });
});
