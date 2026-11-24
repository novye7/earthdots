import { useEffect, useRef, useState } from 'react';
import { BarChart3 } from 'lucide-react';
import { useI18n } from './i18n';
import { duration, number } from './types';
import type { Run } from './types';

const tokenNumber = new Intl.NumberFormat('en-US', { notation: 'compact', maximumFractionDigits: 1 });

export function RunMetrics({ run }: { run: Run }) {
  const { t } = useI18n();
  const current = useRef(run);
  const [liveRate, setLiveRate] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const [pinned, setPinned] = useState(false);
  const settled = run.state === 'completed' || run.state === 'needs_attention';
  useEffect(() => { current.current = run; }, [run]);
  useEffect(() => { setExpanded(false); setPinned(false); }, [run.state]);
  useEffect(() => {
    if (run.state !== 'running' && run.state !== 'pausing') return;
    const samples = [{ time: performance.now(), processed: current.current.processed }];
    setLiveRate(0);
    const timer = window.setInterval(() => {
      const now = performance.now();
      samples.push({ time: now, processed: current.current.processed });
      // Keep a ten-second window, including the sample immediately before its edge.
      while (samples.length > 2 && samples[1].time <= now - 10_000) samples.shift();
      const elapsed = (now - samples[0].time) / 1000;
      setLiveRate(Math.max(0, (current.current.processed - samples[0].processed) / elapsed));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [run.id, run.state]);

  const active = run.state === 'running' || run.state === 'pausing';
  const speed = active ? liveRate : run.state === 'paused' ? 0 : run.rate;
  const remaining = Math.max(0, run.total - run.processed);
  const eta = remaining === 0 ? 0 : active && speed > 0 ? remaining / speed : null;

  const usage = t('tokens', { count: number(run.tokens) }) + (run.unknown_usage ? t('tokensUnknown') : '');

  return <div className="metrics-summary" data-settled={settled} data-expanded={!settled || expanded}
    onMouseEnter={() => { if (settled) setExpanded(true); }}
    onMouseLeave={() => { if (settled && !pinned) setExpanded(false); }}
    onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) { setExpanded(false); setPinned(false); }
    }}
    onKeyDown={event => { if (event.key === 'Escape') { setExpanded(false); setPinned(false); } }}>
    <div className="metrics-reveal" aria-hidden={settled && !expanded}>
    <div className="run-metrics" aria-label={t('statsRegion')}>
    {!settled && <>
      <span title={t('processedHint')} aria-label={t('processed', { done: number(run.processed), total: number(run.total) })}>
        {number(run.processed)}<small className="metrics-total">/ {number(run.total)}</small>
      </span>
      <i aria-hidden="true">·</i>
    </>}
    <span title={t(active ? 'speedRecent' : run.state === 'paused' ? 'speedPaused' : 'speedAverage')}
      aria-label={t('speed', { value: speed.toFixed(1) })}>
      {speed.toFixed(1)}<small>{t('perSecond')}</small>
    </span>
    <i aria-hidden="true">·</i>
    <span title={t(settled ? 'elapsed' : 'eta')}
      aria-label={`${t(settled ? 'elapsed' : 'eta')} ${duration(settled ? run.elapsed : eta)}`}>
      {duration(settled ? run.elapsed : eta)}
    </span>
    <i aria-hidden="true">·</i>
    <span title={usage} aria-label={usage}>
      {tokenNumber.format(run.tokens)}<small>Tokens</small>{run.unknown_usage > 0 && <small>+ ?</small>}
    </span>
    </div>
    </div>
    <button type="button" className="metrics-toggle run-control" aria-label={t('stats')} title={t('stats')}
      aria-expanded={settled && expanded} aria-hidden={!settled} tabIndex={settled ? 0 : -1}
      onFocus={() => { if (settled) setExpanded(true); }}
      onClick={() => { setPinned(!pinned); setExpanded(!pinned); }}>
      <BarChart3 size={28} strokeWidth={2.4} aria-hidden="true" />
    </button>
  </div>;
}
