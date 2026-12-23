import {describe,it,expect} from 'vitest';
import type {PageNode} from './pagetree';
import {formsWithoutPhone,withContactPhone} from './contactPhone';
import {t,setUILang} from './uiStrings';

const form=(id:string,desktop:Record<string,string|boolean>,mobile?:Record<string,string|boolean>):PageNode=>({id,type:'form',settings:{desktop,...(mobile?{mobile}:{})},
 content:{ar:{title:'تواصل معنا',name_label:'الاسم',email_label:'البريد الإلكتروني',message_label:'الرسالة',submit_label:'إرسال'}}});
const page=(...children:PageNode[]):PageNode=>({id:'n_root01',type:'section',settings:{desktop:{padding:'l'}},content:{},
 children:[{id:'n_col0001',type:'columns',settings:{desktop:{columns:1}},content:{},children:[{id:'n_col0002',type:'column',settings:{},content:{},children}]}]});

describe('«فورم التواصل مفيهوش خانة موبايل: ضيفها؟» in the advanced publish dialog',()=>{
 it('finds a contact form made before the kits asked for a phone, and not a request band',()=>{
  const tree=page(form('n_form0001',{field_name:true}),form('n_band0001',{layout:'inline'}),form('n_form0002',{field_name:true,field_phone:true}));
  expect(formsWithoutPhone(tree)).toEqual(['n_form0001']);
  expect(formsWithoutPhone(null)).toEqual([]);
 });
 it('turns the phone field on where the public form reads it, dropping a phone-screen override that hid it',()=>{
  const tree=page(form('n_form0001',{field_name:true},{field_phone:false,align:'center'}));
  const next=withContactPhone(tree);
  const node=next.children![0].children![0].children![0];
  expect(node.settings.desktop).toEqual({field_name:true,field_phone:true});
  expect(node.settings.mobile).toEqual({align:'center'});
  expect(formsWithoutPhone(next)).toEqual([]);
  // The original stays as it was: the change is one undo step.
  expect(formsWithoutPhone(tree)).toEqual(['n_form0001']);
 });
 it('speaks English too',()=>{
  setUILang('en');
  expect(t('فورم التواصل مفيهوش خانة موبايل: ضيفها؟')).toBe('The contact form has no phone field. Add it?');
  expect(t('ضيف خانة الموبايل')).toBe('Add the phone field');
  setUILang('ar');
 });
});
