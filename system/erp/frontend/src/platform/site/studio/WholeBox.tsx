import {useState} from 'react';
import {readAmount} from '@/lib/format';
import {t} from './uiStrings';

/** A whole number typed by hand. Not type="number": the browser drops a comma as it is typed, so 1,5 became 15.
 * What can't be used stays in the box, said, and changes nothing. `onClear`: empty is an answer here. */
export default function WholeBox({value,min,max,label,placeholder,onChange,onClear}:{value:number|undefined;min:number;max:number;label:string;placeholder?:string;
 onChange:(n:number)=>void;onClear?:()=>void}){
 const [text,setText]=useState<string|null>(null);
 const read=(s:string)=>{const n=readAmount(s,0);return n&&n.gte(min)&&n.lte(max)?n.toNumber():null};
 const wrong=text!==null&&read(text)===null&&!(onClear&&!text.trim());
 return <><input aria-label={label} inputMode="numeric" dir="ltr" value={text??(value??'')} placeholder={placeholder} aria-invalid={wrong||undefined}
  onChange={e=>{const s=e.target.value,n=read(s);setText(s);if(n!==null)onChange(n);else if(!s.trim())onClear?.()}} onBlur={()=>{if(!wrong)setText(null)}}/>
  {wrong&&<small role="alert">{t('اكتب رقم صحيح من غير كسور')} (<bdi dir="ltr">{min}–{max}</bdi>)</small>}</>;
}
