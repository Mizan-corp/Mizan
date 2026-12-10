/** What the canvas says when the live preview could not resolve.
 *
 * A blank canvas reads as "the product broke", and the reason used to be dropped on the
 * floor. The reason is shown, followed by the one action that fixes it: a consent or
 * selection refusal names the same approval the publish dialog names, and anything else is
 * named as something the owner cannot fix from here rather than dressed up as his problem.
 */
export function previewFailure(reason: string, ar: boolean): string {
  const why = reason.trim() || (ar ? 'طلب المعاينة فشل' : 'the preview request failed');
  const r = why.toLowerCase();
  const consent = /consent|consented|source unavailable|not exposable|website card source/.test(r);
  const selection = /selection|selected products|bounded section product/.test(r);
  const action = consent
    ? (ar ? 'افتح البيانات واعتمد كروت المنتجات للعرض العام، وبعدين المعاينة هتشتغل.'
          : 'Open Data and approve product cards for the public site, then the preview will render.')
    : selection
      ? (ar ? 'اختار منتجات القسم من لوحة البيانات، وبعدين المعاينة هتشتغل.'
            : 'Pick the section products in Data, then the preview will render.')
      : (ar ? 'ده مش حاجة تتصلح من هنا: ابعت الرسالة دي للمشغّل.'
            : 'This one is not fixable from here: send this message to the operator.');
  return (ar ? 'المعاينة المباشرة مش شغالة: ' : 'Live preview unavailable: ') + why + '. ' + action +
    (ar ? ' المعاينة الساكنة مش بتتعرض، ومسودتك زي ما هي في المحرر.' : ' No static fallback is shown, and your draft stays in the editor.');
}
