import {it,expect} from 'vitest';
import {previewFailure} from './previewFailure';

// A blank canvas must say what to do, not only that something failed.
it('names the approval when the refusal is about consent',()=>{
 const ar=previewFailure('Public product display requires the current website display consent.',true);
 expect(ar).toContain('اعتمد كروت المنتجات');
 const en=previewFailure('Website card source unavailable.',false);
 expect(en).toContain('approve product cards');
});

it('names the product selection when the refusal is about it',()=>{
 expect(previewFailure('Exact bounded section product selection required.',false)).toContain('Pick the section products');
 expect(previewFailure('Exact bounded section product selection required.',true)).toContain('اختار منتجات القسم');
});

it('does not hand the owner a problem he cannot fix',()=>{
 const en=previewFailure('Card and heading repeats cannot be mixed yet.',false);
 expect(en).toContain('not fixable from here');
 expect(en).toContain('operator');
 expect(previewFailure('',true)).toContain('طلب المعاينة فشل');
});

// A tree the editor itself refused is not the owner's to fix, and its vocabulary is ours.
it('keeps the editor\'s own vocabulary off the owner\'s screen',()=>{
 const ar=previewFailure('Unsupported node, duplicate ID or tree limit.',true,true);
 expect(ar).toContain('محتاجة المشغّل');
 expect(ar).not.toContain('Unsupported');
 expect(ar).not.toMatch(/[A-Za-z]{4,}/);
 expect(ar).not.toContain('..');
 const en=previewFailure('Unverified preview projection.',false,true);
 expect(en).toContain('operator');
 expect(en).not.toContain('Unverified');
});

it('never doubles the full stop it echoes',()=>{
 const en=previewFailure('Website card source unavailable.',false);
 expect(en).not.toContain('..');
 expect(en).toContain('approve product cards');
});
