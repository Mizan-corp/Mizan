import { t } from './uiStrings';

/** The dialog's own status line: a refused publish must never read like a successful one.
 *  `refusal` is the server's readable reason (or the client's, when the response could not be
 *  verified); it is shown first, before any of the dialog's controls. */
export function publishHeaderTitle(done: boolean, refusal: string): string {
  if (done) return t('اتنشرت ✓');
  if (refusal) return t('النشر اترفض');
  return t('جاهز تنشر صفحتك؟');
}

export default function PublishStatus({ done, refusal, publishedBefore, busy, onClose }: {
  done: boolean; refusal: string; publishedBefore: boolean; busy: boolean; onClose: () => void;
}) {
  return <>
    <div className="simple-panel-head"><strong>{publishHeaderTitle(done, refusal)}</strong><button aria-label={t('قفل النشر')} disabled={busy} onClick={onClose}>×</button></div>
    {!!refusal && <div className="mz-publish-refusal" role="alert">
      <strong>{t('النشر اترفض. الصفحة المنشورة زي ما هي، ومفيش نسخة جديدة اتحفظت.')}</strong>
      <p>{refusal}</p>
      {publishedBefore && <small>{t('اللي بيظهر للناس دلوقتي هو آخر نسخة اتنشرت بنجاح.')}</small>}
    </div>}
  </>;
}
