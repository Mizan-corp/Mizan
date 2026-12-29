// Where the site shows this owner his drafts (POST /site/preview): asked for once, and again before it runs out.
import { useCallback, useEffect, useState } from 'react';
import type { EditorClient, Preview } from './api';

export type PreviewAddress = { base: string; failed: boolean; again: () => void };

export function usePreviewAddress(client: EditorClient): PreviewAddress {
  const [address, setAddress] = useState<Preview | null>(null);
  const [failed, setFailed] = useState(false);
  const again = useCallback(() => {
    setFailed(false);
    client.preview().then(setAddress, () => setFailed(true));
  }, [client]);
  useEffect(again, [again]);
  useEffect(() => {
    if (!address) return;
    const timer = window.setTimeout(again, Math.max(1, address.minutes - 5) * 60_000);
    return () => window.clearTimeout(timer);
  }, [address, again]);
  return { base: address?.base ?? '', failed, again };
}
