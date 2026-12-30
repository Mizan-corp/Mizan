/** Why a site that is closed took nothing, in the page's language (website_api/site_closed.py). */
export async function closedWords(answer: Response, doc: Document): Promise<string | undefined> {
  if (answer.status !== 503) return undefined;
  const { said } = (await answer.json().catch(() => ({}))) as { said?: Record<string, string> };
  return said?.[doc.documentElement.lang === 'en' ? 'en' : 'ar'];
}
