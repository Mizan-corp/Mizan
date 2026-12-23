// A menu as GET /site/simple/menu answers it, shared by the Phase 3 tests.
import type {MenuView} from './menuModel';

export const VIEW:MenuView={live:true,built:true,draft:false,conflict:false,token:'t'.repeat(64),languages:['ar','en'],
 shop:{name:{ar:'ريم',en:'Reem'},logo:'/uploads/reem-logo.png',show_name:false},
 header:{links:[{href:'/',labels:{ar:'الرئيسية',en:'Home'}},{href:'/shop',labels:{ar:'المتجر',en:'Shop'}},{href:'/contact',labels:{ar:'تواصل معنا',en:'Contact'}}],
         bar_links:[{href:'/category/c/1',labels:{ar:'لابتوبات',en:'لابتوبات'}}]},
 footer:{lines:[{ar:'ريم · السويس',en:'Reem · Suez'}],links:[{href:'/policies',labels:{ar:'السياسات',en:'Policies'}}],groups:[]},
 parked:{header:[{href:'https://facebook.com/reem',labels:{ar:'فيسبوك'}}],bar:[],footer:[]},
 pages:[{id:'1',slug:'home',titles:{ar:'الرئيسية',en:'Home'},status:'published',is_home:false},
        {id:'2',slug:'shop',titles:{ar:'المتجر',en:'Shop'},status:'published',is_home:false},
        {id:'3',slug:'track',titles:{ar:'تتبع الصيانة',en:'Track a repair'},status:'draft',is_home:false},
        {id:'4',slug:'product',titles:{ar:'المنتج'},status:'published',is_home:false},
        {id:'5',slug:'contact',titles:{ar:'تواصل معنا'},status:'published',is_home:false}],
 categories:[{id:'1',name:'لابتوبات'},{id:'2',name:'شاشات'}],whatsapp:'201067790350',
 limits:{header:8,bar:12,footer:8,groups:4,group_links:6,lines:4}};
