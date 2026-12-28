/**
 * What is wrong with what a visitor wrote in a form, by the rules the server decides by
 * (site/form_posts.py). The page gives each control its rule and its words, in the page's language:
 * `required` with `data-mz-needed`, and `data-mz-wrong` for a phone, an email or a date.
 */

export type Control = HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement;

/** The country profile's phone rule (settings/countries/phone.py `rules`). */
export interface PhoneRules {
  cc: string;
  trunk: string;
  length: number;
  starts: string[];
}

const EMAIL = /^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]+$/;
/** Where each script's digits start: ٠ ۰ and the full-width 0. */
const ZEROS = [0x660, 0x6f0, 0xff10];

/** Every digit in `raw` as 0-9, Arabic ones included. */
export function digits(raw: string): string {
  let out = '';
  for (const ch of raw) {
    if (ch >= '0' && ch <= '9') out += ch;
    else {
      const zero = ZEROS.find((z) => ch.charCodeAt(0) >= z && ch.charCodeAt(0) <= z + 9);
      if (zero !== undefined) out += ch.charCodeAt(0) - zero;
    }
  }
  return out;
}

/** Whether the country's rule takes the number, however it is written. */
export function isMobile(raw: string, rules: PhoneRules): boolean {
  let n = digits(raw);
  if (n.startsWith('00')) n = n.slice(2);
  const { cc, trunk, length, starts } = rules;
  if (n.length === cc.length + length && n.startsWith(cc)) n = n.slice(cc.length);
  else if (trunk && n.length === trunk.length + length && n.startsWith(trunk)) n = n.slice(trunk.length);
  else if (n.length !== length) return false;
  return starts.some((s) => n.startsWith(s));
}

function rulesOf(control: Control): PhoneRules | null {
  try {
    return JSON.parse(control.dataset.mzPhone ?? '') as PhoneRules;
  } catch {
    return null;
  }
}

/** The words to show under this control, or '' when it is fine. */
export function problem(control: Control): string {
  const { mzNeeded = '', mzWrong = '' } = control.dataset;
  if (control instanceof HTMLInputElement && control.type === 'checkbox') {
    return control.required && !control.checked ? mzNeeded : '';
  }
  // A date half typed is empty to a script; the browser knows.
  if (control.validity?.badInput) return mzWrong;
  const value = control.value.trim();
  if (!value) return control.required ? mzNeeded : '';
  if (control.dataset.mzPhone) {
    const rules = rulesOf(control);
    return rules && !isMobile(value, rules) ? mzWrong : '';
  }
  if (control instanceof HTMLInputElement && control.type === 'email') return EMAIL.test(value) ? '' : mzWrong;
  return '';
}
