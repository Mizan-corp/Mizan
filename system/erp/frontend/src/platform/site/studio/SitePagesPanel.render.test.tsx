// @vitest-environment jsdom
import {it,expect,vi,beforeEach,afterEach} from 'vitest';
import {createElement as h} from 'react';
import {render,fireEvent,waitFor,cleanup,screen} from '@testing-library/react';
import SitePagesPanel from './SitePagesPanel';
import {createSitePagesClient} from './sitePages';
import {setUILang} from './uiStrings';

// The Studio's page list is the only place a workspace's pages are managed: create a
// page with a name and an address, open it, rename it, archive it (data kept, public
// site stops serving it) and reopen it. These tests drive the same calls the live UI
// makes against a stubbed API and assert the state after each response, not the click.

type Row = {
 id:string;slug:string;titles:Record<string,string>;status:'draft'|'published'|'archived';
 has_draft:boolean;published:boolean;created_at:string|null;updated_at:string|null;
 draft_tree?:unknown;published_tree?:unknown;edit_token?:string;
};

let pages:Row[]=[];
let calls:Array<{method:string;url:string;body:unknown}>=[];

function json(body:unknown,status=200){
 return Promise.resolve(new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}}));
}

function fetchMock(input:RequestInfo|URL,init?:RequestInit){
 const url=String(input);
 const method=init?.method??'GET';
 const body=init?.body?JSON.parse(String(init.body)):undefined;
 calls.push({method,url,body});
 if(url.endsWith('/site/pages')&&method==='GET')return json({items:pages});
 if(url.endsWith('/site/pages')&&method==='POST'){
  const page:Row={id:'p-new',slug:body.slug,titles:body.titles,status:'draft',has_draft:true,published:false,
   created_at:null,updated_at:null,draft_tree:body.tree,published_tree:null,edit_token:'a'.repeat(64)};
  pages=[...pages,page];
  return json(page,201);
 }
 const id=/\/site\/pages\/([^/]+)\//.exec(url)?.[1]??'';
 const index=pages.findIndex(p=>p.id===id);
 if(url.endsWith('/titles')&&method==='PUT'){
  pages[index]={...pages[index],titles:body.titles};
  return json({...pages[index],draft_tree:null,published_tree:null,edit_token:'b'.repeat(64)});
 }
 if(url.endsWith('/archive')&&method==='POST'){
  pages[index]={...pages[index],status:'archived'};
  return json(pages[index]);
 }
 if(url.endsWith('/reopen')&&method==='POST'){
  pages[index]={...pages[index],status:pages[index].published?'published':'draft'};
  return json(pages[index]);
 }
 return json({detail:'not found'},404);
}

const client=createSitePagesClient({baseUrl:'https://erp.example',fetchImpl:fetchMock as typeof fetch});

function panel(overrides:{onOpen?:(id:string)=>void;openCreate?:number}={}){
 return render(h(SitePagesPanel,{api:client,currentId:'p1',lang:'en',onOpen:overrides.onOpen??(()=>{}),openCreate:overrides.openCreate??0}));
}

beforeEach(()=>{
 setUILang('en');
 pages=[
  {id:'p1',slug:'allwirya-home',titles:{en:'Home',ar:'الرئيسية'},status:'published',has_draft:true,published:true,created_at:null,updated_at:null},
  {id:'p2',slug:'allwirya-contact',titles:{en:'Contact'},status:'draft',has_draft:true,published:false,created_at:null,updated_at:null},
  {id:'p3',slug:'allwirya-old',titles:{en:'Old page'},status:'archived',has_draft:true,published:true,created_at:null,updated_at:null},
 ];
 calls=[];
 vi.spyOn(window,'confirm').mockReturnValue(true);
});

afterEach(()=>{cleanup();vi.restoreAllMocks()});

it('lists every page with its name, address and state, archived ones read-only',async()=>{
 panel();
 expect(await screen.findByText('Home')).toBeTruthy();
 expect(screen.getByText('/allwirya-home')).toBeTruthy();
 expect(screen.getByText('/allwirya-contact')).toBeTruthy();
 expect(screen.getByText('Old page')).toBeTruthy();
 expect(screen.getByText('/allwirya-old')).toBeTruthy();
 const archivedOpen=screen.getByText('Old page').closest('button') as HTMLButtonElement;
 expect(archivedOpen.disabled).toBe(true);
 // Archived rows offer reopening instead of archiving.
 expect(screen.getAllByText('Reopen the page')).toHaveLength(1);
 expect(screen.getAllByText('Archive')).toHaveLength(2);
});

it('creates a page with both content languages and opens it',async()=>{
 const opened:string[]=[];
 panel({onOpen:id=>opened.push(id)});
 fireEvent.click(await screen.findByText('New page'));
 fireEvent.change(screen.getByLabelText(/Arabic title/),{target:{value:'من نحن'}});
 fireEvent.change(screen.getByLabelText(/English title/),{target:{value:'About us'}});
 fireEvent.change(screen.getByLabelText(/Page slug/),{target:{value:'about-us'}});
 fireEvent.click(screen.getByText('Create the page'));
 await waitFor(()=>expect(opened).toEqual(['p-new']));
 const post=calls.find(c=>c.method==='POST'&&c.url.endsWith('/site/pages'));
 expect(post?.body).toMatchObject({slug:'about-us',titles:{ar:'من نحن',en:'About us'}});
 // The page is created with both titles, so both languages render.
 const tree=(post?.body as {tree:{children:{children:{children:{type:string;content:unknown}[]}[]}[]}}).tree;
 // ADR-020: the page opens with the title band, which prints the titles the page was created with.
 expect(tree.children[0].children[0].children[0].type).toBe('page_band');
 expect(tree.children[0].children[0].children[0].content).toEqual({});
});

it('renames a page in both languages and shows the new name after reload',async()=>{
 panel();
 const renameButtons=await screen.findAllByText('Rename');
 fireEvent.click(renameButtons[1]); // the draft page
 fireEvent.change(screen.getByLabelText('Name in English'),{target:{value:'Get in touch'}});
 fireEvent.change(screen.getByLabelText('Name in Arabic'),{target:{value:'اتصل بينا'}});
 fireEvent.click(screen.getByText('Save the name'));
 expect(await screen.findByText('Get in touch')).toBeTruthy();
 const put=calls.find(c=>c.method==='PUT');
 expect(put?.url).toBe('https://erp.example/site/pages/p2/titles');
 expect(put?.body).toEqual({titles:{ar:'اتصل بينا',en:'Get in touch'}});
});

it('archives a page only after confirmation and keeps it in the list',async()=>{
 panel();
 const archiveButtons=await screen.findAllByText('Archive');
 fireEvent.click(archiveButtons[0]); // the published page
 fireEvent.click(await screen.findByRole('button',{name:'Confirm'}));
 await waitFor(()=>expect(calls.some(c=>c.method==='POST'&&c.url.endsWith('/site/pages/p1/archive'))).toBe(true));
 expect(await screen.findByText('Archived')).toBeTruthy();
 expect(pages.find(p=>p.id==='p1')?.status).toBe('archived');
});

it('does not archive when the confirmation is declined',async()=>{
 panel();
 const archiveButtons=await screen.findAllByText('Archive');
 fireEvent.click(archiveButtons[0]);
 fireEvent.click(await screen.findByRole('button',{name:'Cancel'}));
 expect(calls.some(c=>c.url.endsWith('/archive'))).toBe(false);
});

it('reopens an archived page and returns it to its previous state',async()=>{
 panel();
 fireEvent.click(await screen.findByText('Reopen the page'));
 await waitFor(()=>expect(calls.some(c=>c.url.endsWith('/site/pages/p3/reopen'))).toBe(true));
 await waitFor(()=>expect(pages.find(p=>p.id==='p3')?.status).toBe('published'));
});

it('opens the create form when the home asks for it',async()=>{
 const {rerender}=render(h(SitePagesPanel,{api:client,currentId:'',lang:'en',onOpen:()=>{},openCreate:0}));
 await screen.findByText('Home');
 rerender(h(SitePagesPanel,{api:client,currentId:'',lang:'en',onOpen:()=>{},openCreate:1}));
 expect(await screen.findByText('New page')).toBeTruthy();
});
