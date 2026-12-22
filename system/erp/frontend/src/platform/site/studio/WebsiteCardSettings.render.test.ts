// @vitest-environment jsdom
import {it,expect,vi,beforeEach,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,waitFor,cleanup} from '@testing-library/react';
import WebsiteCardSettings from './WebsiteCardSettings';
import {setUILang} from './uiStrings';

// Regression: the localization commit 1a4206c corrupted the currency select
// (fallback value became the literal 't(' and the EGP option became ')EGP'),
// making EGP unselectable on the deployed test host. Also pins the v3 consent
// wording: cards, repeating lists AND individually bound elements,
// authenticated previews only, no publication/checkout, and the save payload
// shape including the explicit consent_version acknowledgement. Pins the v4
// wording: v3 surfaces plus URL-selected detail pages, category linkage and
// the explicit description field.

const policy={products:['p1'],show_price:false,show_image:false,show_description:false,show_availability:false,currency:null};
const choices={products:{items:[{id:'p1',name:'Widget'}]}};
let puts:Array<{path:string;body:unknown}>=[];

function fetchMock(input:RequestInfo|URL,init?:RequestInit){
 const path=String(input).replace(/^https?:\/\/[^/]+/,'');
 if(init?.method==='PUT'){const body=JSON.parse(String(init.body));puts.push({path,body});const {expected_token,consent_version,...value}=body;return Promise.resolve(new Response(JSON.stringify({value,edit_token:'tok2'}),{status:200}))}
 if(path.endsWith('/cards'))return Promise.resolve(new Response(JSON.stringify({value:policy,edit_token:'tok1'}),{status:200}));
 if(path.endsWith('/choices'))return Promise.resolve(new Response(JSON.stringify(choices),{status:200}));
 return Promise.resolve(new Response('{}',{status:404}));
}

beforeEach(()=>{
 setUILang('ar');
 puts=[];
 vi.stubGlobal('fetch',fetchMock);
});
afterEach(()=>{cleanup();vi.unstubAllGlobals()});

it('currency select offers real EGP with an empty fallback and saves the consent',async()=>{
 const {container,getByLabelText,getByRole}=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(getByLabelText('Card product Widget')).toBeTruthy());
 // Opt into prices: the currency select appears.
 fireEvent.click(getByLabelText('السماح بأسعار عرض للموقع'));
 const select=getByLabelText('عملة العرض في الموقع') as HTMLSelectElement;
 const values=Array.from(select.options).map(o=>o.value);
 expect(values).toContain('EGP');
 expect(values).not.toContain(')EGP');
 expect(select.value).toBe('');
 // Saving without an explicit currency is refused locally.
 fireEvent.click(getByRole('button',{name:'احفظ سياسة عرض منتجات الموقع'}));
 expect(puts).toHaveLength(0);
 // Choose EGP and save: confirm wording covers cards + repeating lists,
 // authenticated previews only, no publication/checkout.
 fireEvent.change(select,{target:{value:'EGP'}});
 fireEvent.click(getByRole('button',{name:'احفظ سياسة عرض منتجات الموقع'}));
 // The consent question renders inside the page now, not in a native dialog:
 // read it, then accept it.
 const dialog=await waitFor(()=>getByRole('dialog'));
 const confirmText=dialog.textContent??'';
 fireEvent.click(getByRole('button',{name:'تأكيد'}));
 await waitFor(()=>expect(puts).toHaveLength(1));
 expect(confirmText).toContain('repeating product lists');
 expect(confirmText).toContain('individually bound elements');
 expect(confirmText).toContain('القوائم المتكررة');
 expect(confirmText).toContain('العناصر المربوطة منفردة');
 expect(confirmText).toContain('signed-in website previews');
 expect(confirmText).toContain('product detail page reads the product whose ID is in the URL');
 expect(confirmText).toContain('category pages show the selected products belonging to each published category');
 expect(confirmText).toContain('Description shows only if you check its box');
 expect(confirmText).toContain('صفحة تفاصيل المنتج');
 expect(confirmText).toContain('صفحات التصنيفات');
 expect(confirmText).toContain('does not enable checkout');
 expect(confirmText).toContain('مش بيفعّل الدفع');
 expect(puts[0].body).toEqual({expected_token:'tok1',consent_version:'mizan.inventory-website-cards.experimental.v4',products:['p1'],show_price:true,show_image:false,show_description:false,show_availability:false,currency:'EGP'});
 expect(container.textContent).toContain('الدفع يفضل غير متاح');
});

// The product route reads a page whose path is `product`; a site without one
// answers every /product/<name> link with a bare 404. The author is told here,
// where they turn product display on, and told nothing once the page exists.
it('names the missing product template page, and stays quiet once it exists',async()=>{
 const pagesFor=(items:Array<{slug:string;status:string}>)=>Promise.resolve(new Response(JSON.stringify({items}),{status:200}));
 const stub=(items:Array<{slug:string;status:string}>)=>vi.stubGlobal('fetch',(input:RequestInfo|URL)=>{
  const path=String(input).replace(/^https?:\/\/[^/]+/,'');
  if(path.endsWith('/site/pages'))return pagesFor(items);
  if(path.endsWith('/cards'))return Promise.resolve(new Response(JSON.stringify({value:policy,edit_token:'tok1'}),{status:200}));
  if(path.endsWith('/choices'))return Promise.resolve(new Response(JSON.stringify(choices),{status:200}));
  return Promise.resolve(new Response('{}',{status:404}));
 });

 stub([{slug:'home',status:'published'},{slug:'contact',status:'draft'}]);
 const missing=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(missing.getByRole('note').textContent).toContain('/product/'));
 cleanup();

 stub([{slug:'product',status:'published'}]);
 const present=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(present.getByLabelText('Card product Widget')).toBeTruthy());
 expect(present.queryByRole('note')).toBeNull();
});

// Regression: a refused save used to clear the edit token, which disabled the whole
// fieldset. The owner could not retry without closing the Data tab, and the ticks
// they had made stayed on screen as if the save were still pending. A refused save
// writes nothing, so the panel now re-reads the stored policy: the ticks go back to
// what the server holds, the token comes back, and a retry needs no reload.
it('a refused save restores the stored policy and leaves the panel usable',async()=>{
 vi.stubGlobal('fetch',(input:RequestInfo|URL,init?:RequestInit)=>{
  const path=String(input).replace(/^https?:\/\/[^/]+/,'');
  if(init?.method==='PUT')return Promise.resolve(new Response(JSON.stringify({detail:[{type:'extra_forbidden',loc:['body','show_availability']}]}),{status:422}));
  if(path.endsWith('/cards'))return Promise.resolve(new Response(JSON.stringify({value:policy,edit_token:'tok1'}),{status:200}));
  if(path.endsWith('/choices'))return Promise.resolve(new Response(JSON.stringify(choices),{status:200}));
  return Promise.resolve(new Response('{}',{status:404}));
 });
 const {getByLabelText,getByRole}=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(getByLabelText('Card product Widget')).toBeTruthy());
 const box=()=>getByLabelText('Card product Widget') as HTMLInputElement;
 expect(box().checked).toBe(true);
 fireEvent.click(box());
 expect(box().checked).toBe(false);
 fireEvent.click(getByRole('button',{name:'احفظ سياسة عرض منتجات الموقع'}));
 await waitFor(()=>getByRole('dialog'));
 fireEvent.click(getByRole('button',{name:'تأكيد'}));
 await waitFor(()=>expect(getByRole('alert').textContent).toContain('422'));
 expect(box().checked).toBe(true);
 expect(box().matches(':disabled')).toBe(false);
 expect(getByRole('button',{name:'احفظ سياسة عرض منتجات الموقع'}).matches(':disabled')).toBe(false);
});

// A stored selection the catalogue no longer offers (the owner deactivated the product
// after consenting it) used to be invisible: it was not in the choices list, so there was
// no checkbox to clear, yet it rode along in every save and the writer refused the whole
// policy. The panel now shows it as an unavailable row the owner can clear.
it('shows a stored selection the catalogue no longer offers and lets the owner clear it',async()=>{
 const stale={id:'gone',name:'Retired Widget',reason:'inactive'};
 vi.stubGlobal('fetch',(input:RequestInfo|URL,init?:RequestInit)=>{
  const path=String(input).replace(/^https?:\/\/[^/]+/,'');
  if(init?.method==='PUT'){const body=JSON.parse(String(init.body));puts.push({path,body});const {expected_token,consent_version,...value}=body;return Promise.resolve(new Response(JSON.stringify({value,edit_token:'tok2'}),{status:200}))}
  if(path.endsWith('/cards'))return Promise.resolve(new Response(JSON.stringify({value:{...policy,products:['p1','gone']},edit_token:'tok1'}),{status:200}));
  if(path.endsWith('/choices'))return Promise.resolve(new Response(JSON.stringify({products:{items:[{id:'p1',name:'Widget'}],unavailable:[stale]}}),{status:200}));
  return Promise.resolve(new Response('{}',{status:404}));
 });
 const {getByLabelText,getByRole,getByText}=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(getByLabelText('Unavailable card product Retired Widget')).toBeTruthy());
 expect(getByText(/غير متاح/)).toBeTruthy();
 const box=getByLabelText('Unavailable card product Retired Widget') as HTMLInputElement;
 expect(box.checked).toBe(true);
 fireEvent.click(box);
 fireEvent.click(getByRole('button',{name:'احفظ سياسة عرض منتجات الموقع'}));
 await waitFor(()=>getByRole('dialog'));
 fireEvent.click(getByRole('button',{name:'تأكيد'}));
 await waitFor(()=>expect(puts).toHaveLength(1));
 expect((puts[0].body as {products:string[]}).products).toEqual(['p1']);
});

// The image opt-in alone shows nothing for a catalogue entered by hand: a card shows a picture
// only when one was uploaded for that product. The panel names where that upload is, in both
// interface languages, instead of leaving the owner with "a matching product image file record".
it('tells the owner where a product picture is uploaded, in Arabic and English',async()=>{
 const {getByLabelText,getByText,unmount}=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(getByLabelText('Card product Widget')).toBeTruthy());
 expect(getByText(/صفحة المنتجات ← افتح المنتج ← «تعديل» ← «صورة الصنف»/)).toBeTruthy();
 unmount();
 setUILang('en');
 const en=render(h(WebsiteCardSettings,{apiBase:'https://api.test',onDirty:()=>{},onSaved:()=>{}}));
 await waitFor(()=>expect(en.getByLabelText('Card product Widget')).toBeTruthy());
 expect(en.getByText(/Products page → open the product → Edit → “Product picture”/)).toBeTruthy();
});
