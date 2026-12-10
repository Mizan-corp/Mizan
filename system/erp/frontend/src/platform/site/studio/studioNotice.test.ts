import {describe,it,expect} from 'vitest';
import {noticeClass,refusalNotice} from './studioNotice';

describe('the notice bar shows what the owner has to act on',()=>{
 it('an Arabic refusal is important, not a hidden routine line',()=>{
  // The real refusal on a full page: no English keyword in it, so the old keyword test
  // classified it routine and the app chrome hid it.
  const {text,level}=refusalNotice(new Error('الصفحة وصلت حد ٥٠٠ عنصر. القائمة بتتوسّع ١٢ كارت في الصفحة، فشيل كروت أو أقسام قبل ما تحوّل الكارت لقائمة.'),'Product card refused.');
  expect(level).toBe('important');
  expect(noticeClass(text,level)).toBe('studio-notice important-notice');
 });
 it('a refusal with no message still shows its fallback',()=>{
  const {text,level}=refusalNotice(undefined,'Repeat refused.');
  expect(text).toBe('Repeat refused.');
  expect(noticeClass(text,level)).toBe('studio-notice important-notice');
 });
 it('routine progress stays routine',()=>{
  expect(noticeClass('Unsaved native tree edit. No project reconstruction.')).toBe('studio-notice routine-notice');
 });
 it('the English keyword fallback still marks an older failure message',()=>{
  expect(noticeClass('Native save failed or unverified: conflict. Editor copy retained.')).toBe('studio-notice important-notice');
 });
});
