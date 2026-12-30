// The website editor opens as a page of its own. It wears what the app around it wears: Mizan's colours, or the theme this
// workspace chose. Its screens are drawn for light only, so it stays light beside an app in its dark look.
import '@/tokens.css';
import {applyTheme} from '@/lib/theme';

export function wearAppLook():void{
 try{applyTheme(JSON.parse(localStorage.getItem('mizan.tenant')??'null')?.theme)}catch{/* signed out, or nothing kept: Mizan's own */}
}
