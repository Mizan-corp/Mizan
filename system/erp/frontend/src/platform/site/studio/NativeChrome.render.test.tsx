// @vitest-environment jsdom
// The Style > Header and Footer panel writes the label of the chosen language into `labels`
// and leaves the plain `label` empty. These tests drive the panel the way an owner does:
// add rows, type a label in each language, reorder and remove them, and save. The save
// must go through with the rows the owner typed, in the order they left them.
import {it,expect,vi,beforeEach,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,waitFor,cleanup,screen,within} from '@testing-library/react';
import {setUILang} from './uiStrings';

vi.mock('./confirmDialog',()=>({confirmAction:()=>Promise.resolve(true)}));
import NativeChrome from './NativeChrome';

const TOKEN='a'.repeat(64);
let saved:unknown[]=[];
let settings:Record<string,unknown>={};

function json(body:unknown,status=200){
 return Promise.resolve(new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}}));
}

beforeEach(()=>{
 setUILang('ar');
 saved=[];
 settings={header:{brand:'Wirya',links:[],actions:[]},footer:{lines:[],links:[]}};
 vi.stubGlobal('fetch',(input:RequestInfo|URL,init?:RequestInit)=>{
  const url=String(input),method=init?.method??'GET';
  if(url.endsWith('/site/settings')&&method==='GET')return json({value:settings,edit_token:TOKEN});
  if(url.endsWith('/site/settings')&&method==='PUT'){const body=JSON.parse(String(init!.body));saved.push(body.value);settings=body.value;return json({value:body.value,edit_token:'b'.repeat(64)});}
  if(url.endsWith('/site/pages'))return json({items:[]});
  return json({detail:'not found'},404);
 });
});
afterEach(()=>{cleanup();vi.unstubAllGlobals();});

const PAGES:[string,string,string][]=[['الرئيسية','Home','/'],['المتجر','Shop','/shop'],['الخدمات','Services','/services'],['تواصل معنا','Contact','/contact'],['السياسات','Policies','/policies']];

function panel(){return render(h(NativeChrome,{apiBase:'https://erp.example/__studio/api',active:true,requestedPart:{part:'header'},onPreview:()=>{},onDirty:()=>{},onSaved:()=>{}}));}
const fieldset=(legend:string)=>screen.getByText(legend,{selector:'legend'}).closest('fieldset') as HTMLElement;
const labelLang=(lang:'ar'|'en')=>fireEvent.click(screen.getAllByRole('button',{name:lang==='ar'?'تسميات عربي':'تسميات إنجليزي'})[0]);
const type=(el:HTMLElement,value:string)=>fireEvent.change(el,{target:{value}});

async function fillRows(legend:string){
 const box=()=>fieldset(legend);
 for(const _ of PAGES)fireEvent.click(within(box()).getByRole('button',{name:/ضيف/}));
 labelLang('ar');
 PAGES.forEach(([ar,,href],i)=>{type(within(box()).getByLabelText(`تسمية اللينك ${i+1}`),ar);type(within(box()).getByLabelText(`عنوان اللينك ${i+1}`),href);});
 labelLang('en');
 PAGES.forEach(([,en],i)=>type(within(box()).getByLabelText(`تسمية اللينك ${i+1}`),en));
}
const expected=PAGES.map(([ar,en,href])=>({label:'',labels:{ar,en},href}));

async function save(){
 const button=screen.getByRole('button',{name:'حفظ شكل الموقع'});
 await waitFor(()=>expect((button as HTMLButtonElement).disabled).toBe(false));
 fireEvent.click(button);
 await waitFor(()=>expect(saved.length).toBe(1));
 return saved[0] as any;
}

it('saves header nav links typed in both languages, Home at / included',async()=>{
 panel();
 await screen.findByText('لينكات التنقل',{selector:'legend'});
 await fillRows('لينكات التنقل');
 expect(screen.queryByText(/needs a label/)).toBeNull();
 const value=await save();
 expect(value.header.links).toEqual(expected);
});

it('saves footer links typed in both languages',async()=>{
 panel();
 await screen.findByText('لينكات التنقل',{selector:'legend'});
 fireEvent.click(screen.getByRole('button',{name:'الفوتر'}));
 await fillRows('لينكات التنقل');
 const value=await save();
 expect(value.footer.links).toEqual(expected);
});

it('reorders and removes nav rows before the save',async()=>{
 panel();
 await screen.findByText('لينكات التنقل',{selector:'legend'});
 await fillRows('لينكات التنقل');
 const box=fieldset('لينكات التنقل');
 // Contact moves up above Services, then Shop is removed.
 fireEvent.click(within(box).getByRole('button',{name:'قدّم اللينك 4'}));
 fireEvent.click(within(box).getByRole('button',{name:'شيل اللينك 2'}));
 expect((within(box).getByRole('button',{name:'قدّم اللينك 1'}) as HTMLButtonElement).disabled).toBe(true);
 expect((within(box).getByRole('button',{name:'أخّر اللينك 4'}) as HTMLButtonElement).disabled).toBe(true);
 const value=await save();
 expect(value.header.links.map((l:any)=>l.labels.en)).toEqual(['Home','Contact','Services','Policies']);
});

it('saves category-bar links, header icons and the bar button label per language',async()=>{
 panel();
 await screen.findByText('شريط التصنيفات',{selector:'legend'});
 const bar=()=>fieldset('شريط التصنيفات');
 fireEvent.click(within(bar()).getByRole('button',{name:/ضيف/}));
 labelLang('ar');
 type(within(bar()).getByLabelText('تسمية اللينك 1'),'قطع غيار');
 type(within(bar()).getByLabelText('عنوان اللينك 1'),'/shop/parts');
 const icons=()=>fieldset('أيقونات الترويسة');
 fireEvent.click(within(icons()).getByRole('button',{name:/ضيف أيقونة/}));
 type(within(icons()).getByLabelText('تسمية الأيقونة 1'),'السلة');
 type(within(icons()).getByLabelText('رابط الأيقونة 1'),'/cart');
 type(screen.getByLabelText('تسمية زر الشريط'),'احجز صيانة');
 type(screen.getByLabelText('رابط زر الشريط'),'/contact');
 labelLang('en');
 type(within(bar()).getByLabelText('تسمية اللينك 1'),'Spare parts');
 type(within(icons()).getByLabelText('تسمية الأيقونة 1'),'Cart');
 expect((screen.getByLabelText('تسمية زر الشريط') as HTMLInputElement).value).toBe('');
 expect((screen.getByLabelText('تسمية زر الشريط') as HTMLInputElement).placeholder).toBe('احجز صيانة');
 type(screen.getByLabelText('تسمية زر الشريط'),'Book a repair');
 const value=await save();
 expect(value.header.bar_links).toEqual([{label:'',labels:{ar:'قطع غيار',en:'Spare parts'},href:'/shop/parts'}]);
 expect(value.header.icons).toEqual([{icon:'globe',label:'',labels:{ar:'السلة',en:'Cart'},href:'/cart'}]);
 expect(value.header.bar_cta_labels).toEqual({ar:'احجز صيانة',en:'Book a repair'});
 expect(value.header).not.toHaveProperty('bar_cta_label');
});

it('keeps a saved design that only has plain labels, and edits it per language',async()=>{
 settings={header:{brand:'Wirya',links:[{label:'About',href:'/about'}],actions:[],bar_cta_label:'Call us',bar_cta_href:'/contact'},footer:{lines:[],links:[{label:'Contact',href:'/contact'}]}};
 panel();
 await screen.findByText('لينكات التنقل',{selector:'legend'});
 const box=fieldset('لينكات التنقل');
 // The Arabic field is empty and shows the plain label that renders in its place.
 const ar=within(box).getByLabelText('تسمية اللينك 1') as HTMLInputElement;
 expect(ar.value).toBe('');
 expect(ar.placeholder).toBe('About');
 expect(ar.getAttribute('aria-invalid')).toBeNull();
 type(ar,'من نحن');
 const value=await save();
 expect(value.header.links).toEqual([{label:'About',labels:{ar:'من نحن'},href:'/about'}]);
 expect(value.header.bar_cta_label).toBe('Call us');
 expect(value.footer.links).toEqual([{label:'Contact',href:'/contact'}]);
});

it('still drops a row the owner added and never named',async()=>{
 panel();
 await screen.findByText('لينكات التنقل',{selector:'legend'});
 const box=fieldset('لينكات التنقل');
 fireEvent.click(within(box).getByRole('button',{name:/ضيف/}));
 fireEvent.click(within(box).getByRole('button',{name:/ضيف/}));
 type(within(box).getByLabelText('تسمية اللينك 2'),'المتجر');
 type(within(box).getByLabelText('عنوان اللينك 2'),'/shop');
 const value=await save();
 expect(value.header.links).toEqual([{label:'',labels:{ar:'المتجر'},href:'/shop'}]);
});
