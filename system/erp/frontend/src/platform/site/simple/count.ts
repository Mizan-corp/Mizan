// Counted phrases in the owner's Arabic: one (واحد), two (the dual), three to ten (plural) and
// eleven up (singular), so «1 نصوص» or «2 منتج» never shows. English rides on the same keys.
import {countForm} from '@app/lib/countForm';
import {tf} from './simpleStrings';
import {COUNT_FORMS} from './phase3Strings';

export {countForm};
export type CountName=keyof typeof COUNT_FORMS;

export function countText(n:number,name:CountName,vars:Record<string,string|number>={}):string{
 return tf(COUNT_FORMS[name][countForm(n)],{n,...vars});
}
