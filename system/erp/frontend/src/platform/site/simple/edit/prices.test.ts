// The editor's prices are written like the shop's own: two decimals or none, never one, and the currency after the number.
import {describe,expect,it} from 'vitest';
import {money} from './gallery';
import {priceLabel} from './productsModel';

describe.each([['the gallery',money],['the products screen',priceLabel]] as const)('a price in %s',(_,write)=>{
 it('has two decimals or none, then its currency',()=>{
  expect(write('188.3','ar')).toBe('188.30 ج.م');
  expect(write('1855.50','en')).toBe('1,855.50 EGP');
  expect(write('265.00','en')).toBe('265 EGP');
  expect(write(null,'ar')).toBe('');
 });
});
