// Counted phrases in the owner's Arabic: one (واحد), two (the dual), three to ten (plural) and
// eleven up (singular), so «1 نصوص» or «2 منتج» never shows. English rides on the same keys.
import {tf} from './simpleStrings';
import {COUNT_FORMS} from './phase3Strings';

export type CountName=keyof typeof COUNT_FORMS;

export function countForm(n:number):0|1|2|3{
 if(n===1)return 0;
 if(n===2)return 1;
 const tail=Math.abs(n)%100;
 return tail>=3&&tail<=10?2:3;
}

export function countText(n:number,name:CountName,vars:Record<string,string|number>={}):string{
 return tf(COUNT_FORMS[name][countForm(n)],{n,...vars});
}
