import { useEffect, useRef, useState } from 'react';
import { Loader2, X } from 'lucide-react';
import { useI18n } from './i18n';
import { api, coords } from './types';
import type { Point, RequestRecord } from './types';

export function RequestDetails({ point, onClose }: { point: Point; onClose: () => void }) {
  const { t } = useI18n();
  const dialog = useRef<HTMLDialogElement>(null);
  const [detail, setDetail] = useState<RequestRecord | null>(null);
  const [error, setError] = useState('');

  useEffect(() => {
    const controller = new AbortController();
    dialog.current?.showModal();
    api<RequestRecord>(`/api/requests/${point.request_id}`, { signal: controller.signal })
      .then(setDetail)
      .catch(e => { if (e.name !== 'AbortError') setError(e.message); });
    return () => controller.abort();
  }, [point.request_id]);

  return <dialog ref={dialog} className="request-dialog" aria-labelledby="request-detail-title"
    onClose={onClose} onClick={event => {
      if (event.target !== event.currentTarget) return;
      const rect = event.currentTarget.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom)
        event.currentTarget.close();
    }}>
    <div className="dialog-head">
      <div><h2 id="request-detail-title">{t('request', { id: point.request_id })}</h2>
        <span className="detail-coordinates">{coords(point.lat, point.lon)}</span></div>
      <button type="button" className="detail-close" aria-label={t('closeDetails')}
        onClick={() => dialog.current?.close()}><X size={20} aria-hidden="true" /></button>
    </div>
    {error ? <p className="detail-error" role="alert">{error}</p>
      : !detail ? <div className="dialog-loading" role="status" aria-label={t('loadingDetails')}>
        <Loader2 size={24} className="spin" aria-hidden="true" /></div>
      : <>
        <div className="detail-meta"><span>{detail.status}</span><span>HTTP {detail.http_status ?? '—'}</span>
          <span>{t('attempt', { n: detail.attempt })}</span></div>
        {detail.error && <p className="detail-error">{detail.error}</p>}
        <h3>{t('requestBody')}</h3><pre>{JSON.stringify(detail.request, null, 2)}</pre>
        <h3>{t('responseBody')}</h3><pre>{detail.response != null
          ? JSON.stringify(detail.response, null, 2) : detail.response_text ?? t('waiting')}</pre>
      </>}
  </dialog>;
}
