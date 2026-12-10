/** What the canvas says when the live preview could not resolve.
 *
 * A blank canvas reads as "the product broke", and the reason used to be dropped on the
 * floor. Now every failure says one thing the owner can act on: a consent or selection
 * refusal names the same approval the publish dialog names, and a tree the editor itself
 * rejected is named as the operator's problem rather than dressed up as the owner's.
 *
 * `internal` marks a failure the editor hit on its own projection: the message it carries
 * is internal vocabulary ("Unsupported node, duplicate ID or tree limit."), so it never
 * reaches the screen. The owner gets one Arabic sentence, and the detail is logged for the
 * operator by the caller.
 */
export function previewFailure(reason: string, ar: boolean, internal = false): string {
  const why = reason.trim() || (ar ? 'طلب المعاينة فشل' : 'the preview request failed');
  const r = why.toLowerCase();
  const consent = /consent|consented|source unavailable|not exposable|website card source/.test(r);
  const selection = /selection|selected products|bounded section product/.test(r);
  if (internal) {
    return ar
      ? 'المعاينة المباشرة مش شغالة: الصفحة دي محتاجة المشغّل، فيها مشكلة في المحرر نفسه مش في شغلك. مسودتك زي ما هي في المحرر.'
      : 'Live preview unavailable: this page needs the operator. The editor hit a problem of its own, not something in your work. Your draft stays in the editor.';
  }
  const action = consent
    ? (ar ? 'افتح البيانات واعتمد كروت المنتجات للعرض العام، وبعدين المعاينة هتشتغل.'
          : 'Open Data and approve product cards for the public site, then the preview will render.')
    : selection
      ? (ar ? 'اختار منتجات القسم من لوحة البيانات، وبعدين المعاينة هتشتغل.'
            : 'Pick the section products in Data, then the preview will render.')
      : (ar ? 'ده مش حاجة تتصلح من هنا: ابعت الرسالة دي للمشغّل.'
            : 'This one is not fixable from here: send this message to the operator.');
  // The reason arrives with its own full stop often enough that appending one produced
  // "tree limit.." on screen. Trim the punctuation, then add exactly one.
  const sentence = why.replace(/[\s.]+$/, '');
  return (ar ? 'المعاينة المباشرة مش شغالة: ' : 'Live preview unavailable: ') + sentence + '. ' + action +
    (ar ? ' المعاينة الساكنة مش بتتعرض، ومسودتك زي ما هي في المحرر.' : ' No static fallback is shown, and your draft stays in the editor.');
}
