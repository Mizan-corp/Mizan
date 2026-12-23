// @vitest-environment jsdom
import {describe,expect,it} from 'vitest';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import {googleMapsLink,newTabProps,trustedWebLink} from './outsideLinks';
import TreePreview,{sanitizeHtml} from './treerender';
import type {PageNode} from './pagetree';

// The same table as system/core/backend/tests/test_outside_links.py (the https part; tel:/mailto:
// never open a new tab).
const TRUSTED=[
 'https://wa.me/201012345678','https://wa.me/201012345678?text=%D8%A3%D9%87%D9%84%D8%A7%D9%8B',"https://wa.me/201558695202?text=I'd%20like",
 'https://api.whatsapp.com/send?phone=201012345678',
 'https://www.google.com/maps/place/Suez/@29.9,32.5,15z','https://google.com/maps?q=30,31','https://www.google.com/maps',
 'https://maps.google.com/?q=30.0,32.5','https://maps.app.goo.gl/AbC123xyz','https://goo.gl/maps/xyz',
 'https://www.facebook.com/wirya.store','https://facebook.com/wirya.store','https://m.facebook.com/wirya.store','https://fb.com/wirya.store',
 'https://www.instagram.com/wirya.store/','https://instagram.com/wirya.store','https://WA.ME/2010',
];
const NOT_TRUSTED=[
 'http://wa.me/201012345678','https://wa.me.evil.test/2010','https://evilwa.me/2010','https://web.whatsapp.com/send?phone=2010',
 'https://www.google.com/search?q=wirya','https://www.google.com/mapsevil','https://goo.gl/abc','https://evil.test/maps',
 'https://l.facebook.com/l.php?u=https://evil.test','https://facebook.com.evil.test/x','https://www.instagram.com:8443/x',
 'https://user:pw@wa.me/2010','https://x.com/wirya','https://example.com/x','tel:+201012345678','mailto:a@b.example','/shop','#top',
];

describe('trusted outside links',()=>{
 it('follows the server table',()=>{
  for(const href of TRUSTED)expect(trustedWebLink(href),href).toBe(true);
  for(const href of NOT_TRUSTED)expect(trustedWebLink(href),href).toBe(false);
 });
 it('takes only Google Maps for the map button',()=>{
  expect(googleMapsLink('https://maps.app.goo.gl/AbC')).toBe(true);
  expect(googleMapsLink('https://www.google.com/maps/place/x')).toBe(true);
  for(const href of ['https://wa.me/2010','https://www.facebook.com/x','https://www.google.com/search'])expect(googleMapsLink(href)).toBe(false);
 });
 it('opens them in a new tab, telling the other site nothing',()=>{
  expect(newTabProps('https://wa.me/2010')).toEqual({target:'_blank',rel:'noopener noreferrer'});
  expect(newTabProps('/shop')).toEqual({});
 });
 it('draws the same attributes in the Studio preview as on the site',()=>{
  const button=(id:string,href:string):PageNode=>({id,type:'button',settings:{},content:{ar:{label:'زرار',href}}} as PageNode);
  const tree:PageNode={id:'n_root',type:'section',settings:{},content:{},children:[{id:'n_cols',type:'columns',settings:{},content:{},children:[
   {id:'n_colm',type:'column',settings:{},content:{},children:[button('n_btna','https://wa.me/2010?text=hi'),button('n_btnb','/shop')]}]}]} as PageNode;
  const html=renderToStaticMarkup(createElement(TreePreview,{tree:tree as never,lang:'ar',device:'desktop'}));
  expect(html).toContain('href="https://wa.me/2010?text=hi" target="_blank" rel="noopener noreferrer"');
  expect(html).toMatch(/href="\/shop"(?! target)/);
  expect(sanitizeHtml('<p><a href="https://www.instagram.com/wirya">i</a> <a href="/shop">s</a></p>'))
   .toBe('<p><a href="https://www.instagram.com/wirya" rel="noopener noreferrer" target="_blank">i</a> <a href="/shop">s</a></p>');
 });
});
