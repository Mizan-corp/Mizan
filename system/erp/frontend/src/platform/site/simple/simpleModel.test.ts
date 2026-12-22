import {describe,it,expect,afterEach} from 'vitest';
import {readFileSync,readdirSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {advancedForced,chooseMode,modeUrl} from './studioMode';
import {buildBody,initialAnswers,namesFor,normalizeWhatsapp,paletteColors,readableOn,sellsFor,stepProblem} from './wizardModel';
import {colorsFromPixels} from './logoColors';
import {planStatus,rows,wantedRoles} from './plan';
import {SIMPLE_STRINGS,tf} from './simpleStrings';
import {setUILang,t} from '../studio/uiStrings';
import type {ProductSwitches,SimpleState} from './simpleApi';

afterEach(()=>setUILang('en'));

const wirya:SimpleState={enabled:true,built:false,state_token:'a'.repeat(64),live:false,pages:[],
 prefill:{name:'وريا',phone:'01067790350',logo:null,activity:'retail',has_inventory:true,has_helpdesk:true,product_count:12,category_count:6,service_count:2}};
const freshSwitches:ProductSwitches={consent_version:'mizan.inventory-website-cards.experimental.v4',wording:'mizan.simple-studio.products.v1',recorded_schema:null,show_prices:false,show_images:false,currency:null,on_site:[],counts:{active:12,on_site:0,no_photo:3},limit:200,needs_align:[],public_ready:false};

describe('which Studio opens',()=>{
 it('opens the Simple Studio only when the server says so',()=>{
  expect(chooseMode('',null,true)).toBe('simple');
  expect(chooseMode('',null,false)).toBe('advanced');
  expect(chooseMode('',null,null)).toBe('checking');
 });
 it('lets the address, a page deep link and the stored choice force the advanced Studio',()=>{
  expect(chooseMode('?mode=advanced',null,true)).toBe('advanced');
  expect(chooseMode('?page=p1',null,true)).toBe('advanced');
  expect(chooseMode('',`advanced`,true)).toBe('advanced');
  expect(advancedForced('?mode=simple','advanced')).toBe(false);
  expect(chooseMode('?mode=simple','advanced',true)).toBe('simple');
  // The flag still decides: asking for simple in a workspace without it opens the advanced one.
  expect(chooseMode('?mode=simple',null,false)).toBe('advanced');
  // ?simple=1 shows today's Studio home with the opt-in card, even where the flag is on.
  expect(chooseMode('?simple=1',null,true)).toBe('advanced');
  expect(chooseMode('?simple=1&mode=simple',null,true)).toBe('simple');
 });
 it('builds the switch address and drops the page deep link for simple',()=>{
  expect(modeUrl('https://erp.example/studio-preview.html?page=p1','advanced')).toBe('/studio-preview.html?page=p1&mode=advanced');
  expect(modeUrl('https://erp.example/studio-preview.html?page=p1&mode=advanced','simple')).toBe('/studio-preview.html?mode=simple');
  expect(modeUrl('https://erp.example/studio-preview.html?simple=1','simple')).toBe('/studio-preview.html?mode=simple');
 });
});

describe('the wizard answers',()=>{
 it('turns a local Egyptian WhatsApp number into the international form',()=>{
  expect(normalizeWhatsapp('01067790350')).toEqual({ok:true,value:'+201067790350'});
  expect(normalizeWhatsapp('٠١٠٦٧٧٩٠٣٥٠')).toEqual({ok:true,value:'+201067790350'});
  expect(normalizeWhatsapp('00201067790350')).toEqual({ok:true,value:'+201067790350'});
  expect(normalizeWhatsapp('+20 106 779 0350')).toEqual({ok:true,value:'+201067790350'});
  expect(normalizeWhatsapp('')).toEqual({ok:true,value:null});
  expect(normalizeWhatsapp('12ab').ok).toBe(false);
 });
 it('starts from the shop records: name, phone, activity and what it sells',()=>{
  const a=initialAnswers(wirya,freshSwitches);
  expect(a.nameAr).toBe('وريا');
  expect(a.whatsapp).toBe('01067790350');
  expect(a.activity).toBe('retail');
  expect(a.sells).toEqual({products:true,services:true,track:false,accounts:false});
  expect(a.languages).toBe('both');
  expect(a.logo).toBe('name');
  // No product on the site yet: the products that exist now go on, prices and photos shown.
  expect(a.products).toEqual({selection:'all_active',showPrices:true,showImages:true,currency:'EGP'});
 });
 it('keeps an existing product selection and display choices',()=>{
  const a=initialAnswers(wirya,{...freshSwitches,recorded_schema:'mizan.inventory-website-cards.experimental.v3',show_prices:true,show_images:false,counts:{active:12,on_site:4,no_photo:0}});
  expect(a.products.selection).toBe('none');
  expect(a.products.showImages).toBe(false);
 });
 it('reads the saved answers when the kit already ran',()=>{
  const a=initialAnswers({...wirya,built:true,answers:{name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'upload',url:'/uploads/x.png'},colors:{primary:'#1D3A6E',dark:'#0E1A30',background:'#FFFFFF',card:'#F6EFD9',foreground:'#0E1A30'},languages:['ar'],activity:'maintenance',sells:{products:false,services:true,track:true,accounts:false}}},null);
  expect(a.nameEn).toBe('Wirya');
  expect(a.logo).toBe('upload');
  expect(a.logoUrl).toBe('/uploads/x.png');
  expect(a.palette).toBe('navy');
  expect(a.languages).toBe('ar');
  expect(a.sells).toEqual({products:false,services:true,track:true,accounts:false});
 });
 it('follows the activity the way the mockup does',()=>{
  expect(sellsFor('healthcare',{products:true,services:true})).toEqual({products:false,services:true,track:false,accounts:false});
  expect(sellsFor('maintenance',{products:true,services:true})).toEqual({products:true,services:true,track:true,accounts:false});
  expect(sellsFor('retail',{products:true,services:false}).services).toBe(false);
 });
 it('writes the exact ADR-017 build body',()=>{
  const a={...initialAnswers(wirya,freshSwitches),nameEn:'Wirya'};
  const body=buildBody(a,'t'.repeat(64),freshSwitches.consent_version);
  expect(Object.keys(body).sort()).toEqual(['activity','colors','existing','languages','logo','name','products','replace','sells','services','state_token','whatsapp']);
  expect(body).toMatchObject({state_token:'t'.repeat(64),name:{ar:'وريا',en:'Wirya'},whatsapp:'+201067790350',logo:{kind:'name',style:'cairo'},languages:['ar','en'],activity:'retail',existing:'keep',replace:[]});
  expect(Object.keys(body.colors).sort()).toEqual(['background','card','dark','foreground','primary']);
  expect(body.products).toEqual({selection:'all_active',show_prices:true,show_images:true,currency:'EGP',consent_version:'mizan.inventory-website-cards.experimental.v4',wording:'mizan.simple-studio.products.v1'});
  expect(body.services).toEqual({selection:'all_active',show_description:true,show_starting_price:true,consent_version:'mizan.helpdesk-website-services.experimental.v1'});
 });
 it('leaves the products and services records out when the site does not sell them',()=>{
  const a=initialAnswers(wirya,freshSwitches);
  const body=buildBody({...a,sells:{products:false,services:false,track:true,accounts:false},logo:'none',languages:'ar'},'x');
  expect(body.products).toBeUndefined();
  expect(body.services).toBeUndefined();
  expect(body.logo).toEqual({kind:'none'});
  expect(body.name).toEqual({ar:'وريا'});
  expect(body.languages).toEqual(['ar']);
 });
 it('prices off records no currency; an uploaded logo carries its address',()=>{
  const a=initialAnswers(wirya,freshSwitches);
  const body=buildBody({...a,logo:'upload',logoUrl:'/uploads/logo.png',products:{...a.products,showPrices:false}},'x');
  expect(body.products?.currency).toBeNull();
  expect(body.logo).toEqual({kind:'upload',url:'/uploads/logo.png'});
 });
 it('borrows the other language for a missing name',()=>{
  const a=initialAnswers(wirya,freshSwitches);
  expect(namesFor({...a,nameEn:''})).toEqual({ar:'وريا',en:'وريا'});
  expect(namesFor({...a,nameAr:'',nameEn:'Wirya',languages:'ar'})).toEqual({ar:'Wirya'});
 });
 it('checks each step before moving on',()=>{
  const a=initialAnswers(wirya,freshSwitches);
  expect(stepProblem(1,{...a,nameAr:'',nameEn:''},12)).toBe('name');
  expect(stepProblem(1,{...a,whatsapp:'123'},12)).toBe('whatsapp');
  expect(stepProblem(1,a,12)).toBe('');
  expect(stepProblem(2,{...a,logo:'upload',logoUrl:''},12)).toBe('logo');
  expect(stepProblem(4,a,201)).toBe('too_many');
  expect(stepProblem(4,{...a,products:{...a.products,selection:'none'}},201)).toBe('');
 });
 it('maps a palette to the five colours and picks readable text',()=>{
  expect(paletteColors('brick',null)).toEqual({primary:'#B3412A',dark:'#2B1712',background:'#FFFFFF',card:'#FBEDE8',foreground:'#2B1712'});
  expect(readableOn('#1A1A1A')).toBe('#FFFFFF');
  expect(readableOn('#FFF6CC')).toBe('#111111');
 });
});

describe('colours from the logo',()=>{
 const px=(rgba:number[][])=>rgba.flat();
 it('takes the strongest colour and derives dark and card shades',()=>{
  const c=colorsFromPixels(px([...Array(20).fill([11,108,240,255]),...Array(20).fill([255,255,255,255]),...Array(10).fill([10,37,64,255])]));
  expect(c?.primary).toBe('#0B6CF0');
  expect(c?.background).toBe('#FFFFFF');
  expect(parseInt(c!.dark.slice(1,3),16)).toBeLessThan(40);
 });
 it('gives up on a logo with no real colour',()=>{
  expect(colorsFromPixels(px([...Array(30).fill([0,0,0,255]),...Array(30).fill([250,250,250,255])]))).toBeNull();
 });
});

describe('the built site list',()=>{
 it('lists the pages the answers make, in order',()=>{
  expect(wantedRoles({sells:{products:true,services:true,track:false,accounts:false}},6)).toEqual(['home','shop','category','product','cart','checkout','services','contact','policies']);
  expect(wantedRoles({sells:{products:true,services:false,track:true,accounts:true}},0)).toEqual(['home','shop','product','cart','checkout','track','account','contact','policies']);
 });
 it('says what the build did in plain words',()=>{
  setUILang('en');
  expect(planStatus({action:'create'}).status).toBe('Made');
  expect(planStatus({action:'keep',reason:'owner_edited'})).toEqual({status:'Left as it is: you edited it',tone:'info'});
  expect(planStatus({action:'keep',reason:'owner_page'}).tone).toBe('info');
  expect(planStatus({action:'skipped',skipped:'no_permission'}).tone).toBe('warn');
  expect(planStatus({action:'something_new'}).status).toBe('Left as it is');
 });
 it('shows cart and checkout as one line with the worse status',()=>{
  setUILang('ar');
  const r=rows(['home','cart','checkout'],role=>role==='checkout'?planStatus({action:'keep',reason:'owner_page'}):planStatus({action:'create'}),{products:12,categories:[],activity:'retail'});
  expect(r.map(x=>x.title)).toEqual(['الرئيسية','السلة وإتمام الطلب']);
  expect(r[1].tone).toBe('info');
 });
});

describe('every word in Arabic and English',()=>{
 it('gives each Simple Studio key its own English (no clash with an older Studio key)',()=>{
  setUILang('en');
  for(const [ar,en] of Object.entries(SIMPLE_STRINGS)){expect(en.trim(),ar).not.toBe('');expect(t(ar),ar).toBe(en)}
  setUILang('ar');
  for(const ar of Object.keys(SIMPLE_STRINGS))expect(t(ar)).toBe(ar);
 });
 it('has an entry for every t() and tf() literal in the Simple Studio source',()=>{
  const dir=fileURLToPath(new URL('.',import.meta.url));
  const missing:string[]=[];
  for(const f of readdirSync(dir).filter(f=>/\.(tsx?)$/.test(f)&&!/\.test\./.test(f))){
   const src=readFileSync(dir+f,'utf8');
   for(const m of src.matchAll(/\btf?\('((?:[^'\\]|\\.)*)'/g))if(!(m[1] in SIMPLE_STRINGS))missing.push(f+': '+m[1]);
  }
  // Palette and activity names go through t() from data.
  const model=readFileSync(dir+'wizardModel.ts','utf8');
  for(const m of model.matchAll(/\bar: '([^']+)'/g))if(!(m[1] in SIMPLE_STRINGS))missing.push('wizardModel: '+m[1]);
  expect(missing).toEqual([]);
 });
 it('fills placeholders after the lookup',()=>{
  setUILang('en');
  expect(tf('خطوة {n} من {m} · حوالي دقيقتين',{n:2,m:5})).toBe('Step 2 of 5 · about two minutes');
  setUILang('ar');
  expect(tf('خطوة {n} من {m} · حوالي دقيقتين',{n:2,m:5})).toBe('خطوة 2 من 5 · حوالي دقيقتين');
 });
});
