import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { ArrowDownToLine, Bot, Braces, Check, ChevronDown, History, LayoutGrid, Loader2, Pause, Play, Plus, RefreshCw, RotateCcw, Trash2, X } from 'lucide-react';
import '@fontsource-variable/lexend';
import { WorldMap } from './Map';
import { WelcomeStage } from './WelcomeStage';
import { MapMarker } from './MapMarker';
import { RequestDetails } from './RequestDetails';
import { RunMetrics } from './RunMetrics';
import { ComparisonPicker, CoverageRing, MAX_COMPARISON_MODELS, ModelComparison } from './ModelComparison';
import { completedModels, isEvaluation } from './modelRuns';
import { exportPage, prepareExport } from './exportPage';
import { DEMO, NewRunPanel, runRequest } from './NewRunPanel';
import type { RunForm } from './NewRunPanel';
import { ProviderManager } from './Providers';
import { useI18n } from './i18n';
import type { Key } from './i18n';
import { api, number, percent, providerName, runName } from './types';
import type { Config, Grid, Point, Provider, Run, Snapshot } from './types';
import './style.css';

const stateKeys: Record<Run['state'], Key> = {
  running: 'stateRunning', pausing: 'statePausing', paused: 'statePaused',
  completed: 'stateCompleted', needs_attention: 'stateNeedsAttention',
};
const FORM_KEY = 'earthdots.newRun';
const defaultForm: RunForm = {
  providerId: DEMO, model: '', step: 2, limit: null, concurrency: 10, temperature: '1', retries: 2, extra: null, advanced: false,
};

function savedForm(): RunForm {
  try { return { ...defaultForm, ...JSON.parse(localStorage.getItem(FORM_KEY) ?? '{}') }; } catch { return defaultForm; }
}

function ModelMenu({ options, activeId, onChoose }: {
  options: Run[]; activeId: string | null; onChoose: (run: Run) => void;
}) {
  const { t } = useI18n();
  const { list, progress, scrollable } = useScrollProgress();
  return <div className="model-menu" role="listbox" aria-label={t('completedModels')}>
    <div className="model-menu-scroll" ref={list}>
      {options.map(option => <button key={option.id} type="button" role="option"
        className={`model-option ${option.id === activeId ? 'active' : ''}`}
        aria-selected={option.id === activeId} onClick={() => onChoose(option)}>
        <span className="model-option-content"><CoverageRing run={option} />
          <span className="model-option-name">{runName(option)}</span></span>
        {option.id === activeId && <Check size={16} aria-hidden="true" />}
      </button>)}
      {!options.length && <div className="model-menu-empty">{t('noCompleted')}</div>}
    </div>
    {scrollable && <span className="menu-progress" aria-hidden="true">
      <span className="menu-progress-fill" style={{ height: `${progress * 100}%` }} /></span>}
  </div>;
}

// History mirrors the other dropdowns: same anchor, divider, and scroll-progress line.
function HistoryMenu({ runs, activeId, deletingId, onChoose, onDelete }: {
  runs: Run[]; activeId: string | null; deletingId: string | null;
  onChoose: (run: Run) => void; onDelete: (run: Run) => void;
}) {
  const { t, lang } = useI18n();
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const { list, progress, scrollable } = useScrollProgress();
  return <div className="model-menu" role="dialog" aria-label={t('history')}>
    <div className="model-menu-scroll history-scroll" ref={list}>
      {runs.map(r => {
        const locked = r.state === 'running' || r.state === 'pausing';
        return <div key={r.id} className={`history-item ${r.id === activeId ? 'active' : ''}`}>
          <button type="button" className="history-open" onClick={() => onChoose(r)}>
            <span className="history-model" title={runName(r)}>{runName(r)}</span>
            <span className="history-meta">
              {r.mode === 'demo' ? `${r.step}°` : `${providerName(r)} · ${r.step}°`} · {new Date(r.created * 1000).toLocaleString(lang === 'zh' ? 'zh-CN' : 'en-US', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' })}
            </span>
            <span className="history-meta">
              {number(r.processed)} / {number(r.total)} &middot; {t(stateKeys[r.state])}
            </span>
          </button>
          {confirmId === r.id ? <span className="history-confirm" role="group" aria-label={t('confirmDeleteGroup')}>
            <button type="button" className="history-confirm-delete" disabled={deletingId === r.id}
              onClick={() => onDelete(r)}>{deletingId === r.id ? <Loader2 size={12} className="spin" aria-hidden="true" /> : t('confirmDelete')}</button>
            <button type="button" className="history-confirm-cancel" aria-label={t('cancelDelete')}
              disabled={deletingId === r.id} onClick={() => setConfirmId(null)}>{t('cancel')}</button>
          </span>
            : <button type="button" className="history-delete" aria-label={t('deleteRun', { name: runName(r) })}
              title={locked ? t('pauseFirstHint') : t('deleteHint')}
              disabled={locked || deletingId !== null} onClick={() => setConfirmId(r.id)}>
              {deletingId === r.id ? <Loader2 size={13} className="spin" aria-hidden="true" /> : <Trash2 size={13} aria-hidden="true" />}
            </button>}
        </div>; })}
      {!runs.length && <div className="model-menu-empty">{t('noRuns')}</div>}
    </div>
    {scrollable && <span className="menu-progress" aria-hidden="true">
      <span className="menu-progress-fill" style={{ height: `${progress * 100}%` }} /></span>}
  </div>;
}

// Menus hide their native scrollbar; a thin line on the right fills top-down with scroll progress.
function useScrollProgress() {
  const [progress, setProgress] = useState(0);
  const [scrollable, setScrollable] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const el = list.current;
    if (!el) return;
    const update = () => {
      const max = el.scrollHeight - el.clientHeight;
      setScrollable(max > 2);
      setProgress(max > 2 ? el.scrollTop / max : 0);
    };
    update();
    el.addEventListener('scroll', update, { passive: true });
    const observer = new ResizeObserver(update);
    observer.observe(el);
    for (const child of el.children) observer.observe(child);
    return () => { el.removeEventListener('scroll', update); observer.disconnect(); };
  }, []);
  return { list, progress, scrollable };
}

// Accuracy tints the watermark through low-saturation hues from muted red toward muted green.
function accuracyColor(accuracy: number) {
  return `hsl(${Math.round(6 + accuracy * 142)} 32% 40% / 0.4)`;
}

function App() {
  const { t, lang, setLang } = useI18n();
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<string | null>(() => {
    try { return localStorage.getItem('earthdots.selectedRun'); } catch { return null; }
  });
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [compareMode, setCompareMode] = useState(false);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  // The add panel shows either the run form or the provider manager.
  const [panel, setPanel] = useState<'run' | 'providers' | 'add-provider' | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [config, setConfig] = useState<Config | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [form, setForm] = useState<RunForm>(savedForm);
  const [starting, setStarting] = useState(false);
  const [run, setRun] = useState<Run | null>(null);
  const [points, setPoints] = useState<Map<number, Point>>(new Map());
  const [grid, setGrid] = useState<Grid | null>(null);
  const [focusedPoint, setFocusedPoint] = useState<number | null>(null);
  const [detailPoint, setDetailPoint] = useState<Point | null>(null);
  const [connectionLost, setConnectionLost] = useState(false);
  const [error, setError] = useState('');
  const [replaying, setReplaying] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [replayCount, setReplayCount] = useState(0);
  const [stream, setStream] = useState(0);
  const menuRef = useRef<HTMLDivElement>(null);
  const cardRef = useRef<HTMLElement>(null);
  const panelOpen = panel !== null;
  const closeMenus = () => { setMenuOpen(false); setPanel(null); setHistoryOpen(false); };
  useEffect(() => {
    if (!run) return;
    const timer = window.setTimeout(() => {
      if (cardRef.current) prepareExport(cardRef.current).catch(() => {});
    }, 800);
    return () => window.clearTimeout(timer);
  }, [run?.id]);
  const nameRef = useRef<HTMLSpanElement>(null);
  const [nameSize, setNameSize] = useState<number | null>(null);

  // The tag keeps a fixed width; model names shrink to fit it instead of truncating.
  useLayoutEffect(() => {
    const el = nameRef.current;
    if (!el) return;
    const measure = () => {
      el.style.fontSize = '';
      const available = el.clientWidth;
      const needed = el.scrollWidth;
      const base = parseFloat(getComputedStyle(el).fontSize);
      setNameSize(needed > available ? Math.max(12, Math.floor(base * available / needed)) : null);
    };
    measure();
    window.addEventListener('resize', measure);
    return () => window.removeEventListener('resize', measure);
  }, [run?.config.model, run?.mode, compareMode, compareIds.length, lang]);

  useEffect(() => {
    api<Config>('/api/config').then(setConfig).catch(e => setError(e.message));
    api<Provider[]>('/api/providers').then(saved => {
      setProviders(saved);
      // A remembered provider may have been removed since the last visit.
      setForm(current => current.providerId === DEMO || saved.some(p => p.id === current.providerId)
        ? current : { ...current, providerId: saved[0]?.id ?? DEMO, extra: null });
    }).catch(e => setError(e.message));
    api<Run[]>('/api/runs').then(saved => {
      setRuns(saved);
      const listed = saved.filter(isEvaluation);
      const complete = listed.find(r => r.mode !== 'demo' && r.state === 'completed' && r.processed === r.total)
        ?? listed.find(r => r.state === 'completed' && r.processed === r.total);
      setSelected(current => listed.some(r => r.id === current) ? current : (complete ?? listed[0])?.id ?? null);
      setHistoryLoaded(true);
    }).catch(e => { setError(e.message); setHistoryLoaded(true); });
  }, []);

  useEffect(() => {
    if (!historyLoaded) return;
    try {
      if (selected) localStorage.setItem('earthdots.selectedRun', selected);
      else localStorage.removeItem('earthdots.selectedRun');
    } catch { /* Storage can be unavailable in private browsing. */ }
  }, [selected, historyLoaded]);
  useEffect(() => {
    try { localStorage.setItem(FORM_KEY, JSON.stringify(form)); } catch { /* The form is kept for this page only. */ }
  }, [form]);

  const modelOptions = useMemo(() => completedModels(runs), [runs]);
  const historyRuns = useMemo(() => runs.filter(isEvaluation), [runs]);
  const welcome = historyLoaded && !selected && !run && !historyRuns.length;

  // Keep history progress and deletion guards current as the selected run changes.
  useEffect(() => {
    if (!run) return;
    setRuns(previous => previous.map(saved => saved.id === run.id ? run : saved));
  }, [run]);

  useEffect(() => {
    if (!menuOpen && !panelOpen && !historyOpen) return;
    const close = (event: PointerEvent) => { if (!menuRef.current?.contains(event.target as Node)) closeMenus(); };
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') closeMenus(); };
    document.addEventListener('pointerdown', close);
    document.addEventListener('keydown', escape);
    return () => { document.removeEventListener('pointerdown', close); document.removeEventListener('keydown', escape); };
  }, [menuOpen, panelOpen, historyOpen]);

  // On the welcome stage, keep the crisp 2° world grid; once a run is active, match its grid.
  const wantedStep = run?.step ?? (welcome ? 2 : form.step);
  useEffect(() => {
    const controller = new AbortController();
    if (grid?.step !== wantedStep) setGrid(null);
    api<Grid>(`/api/grid/${wantedStep}`, { signal: controller.signal }).then(setGrid)
      .catch(e => { if (e.name !== 'AbortError') setError(e.message); });
    return () => controller.abort();
  }, [wantedStep]);

  useEffect(() => {
    if (!selected) { setRun(null); setPoints(new Map()); return; }
    let closed = false;
    let source: EventSource | undefined;
    const controller = new AbortController();
    setConnectionLost(false);
    api<Snapshot>(`/api/runs/${selected}`, { signal: controller.signal }).then(initial => {
      if (closed) return;
      setRun(initial.run); setPoints(new Map(initial.points.map(p => [p.idx, p])));
      if (initial.run.state === 'completed' || initial.run.state === 'needs_attention') { setConnectionLost(false); return; }
      source = new EventSource(`/api/runs/${selected}/events?since=${initial.run.revision}`);
      source.onopen = () => setConnectionLost(false);
      source.onerror = () => { if (!closed) setConnectionLost(true); };
      source.onmessage = event => {
        if (closed) return;
        const snapshot: Snapshot = JSON.parse(event.data);
        setRun(current => current?.id === snapshot.run.id && current.revision > snapshot.run.revision ? current : snapshot.run);
        setPoints(previous => {
          const next = new Map(previous);
          for (const point of snapshot.points) next.set(point.idx, point);
          return next;
        });
        if (snapshot.run.state === 'completed' || snapshot.run.state === 'needs_attention') {
          source?.close();
          api<Run[]>('/api/runs').then(setRuns).catch(() => {});
        }
      };
    }).catch(e => {
      if (!closed && e.name !== 'AbortError') { setError(e.message); setSelected(null); }
    });
    return () => { closed = true; controller.abort(); source?.close(); };
  }, [selected, stream]);

  useEffect(() => { setFocusedPoint(null); setDetailPoint(null); setReplaying(false); setPlaying(false); }, [selected]);

  // Replay saved responses over twelve seconds; no requests are sent.
  const orderedPoints = useMemo(() => [...points.values()].sort((a, b) => a.request_id - b.request_id), [points]);
  const shownPoints = useMemo(() => replaying
    ? new Map(orderedPoints.slice(0, replayCount).map(p => [p.idx, p]))
    : points, [orderedPoints, points, replaying, replayCount]);
  useEffect(() => {
    if (!playing || !replaying) return;
    let frame: number;
    let last = performance.now();
    const tick = (now: number) => {
      const delta = now - last;
      if (delta >= 60) {
        setReplayCount(count => Math.min(orderedPoints.length,
          count + Math.max(1, Math.round(delta * orderedPoints.length / 12_000))));
        last = now;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, replaying, orderedPoints.length]);
  useEffect(() => { if (replayCount >= orderedPoints.length) setPlaying(false); }, [replayCount, orderedPoints.length]);
  function togglePlayback() {
    if (!playing && replayCount >= orderedPoints.length) setReplayCount(0);
    setPlaying(value => !value);
  }
  function enterReplay() { setReplayCount(0); setReplaying(true); setPlaying(true); }
  function exitReplay() { setReplaying(false); setPlaying(false); }

  async function startRun(body: object | null) {
    if (starting || !body) return;
    setStarting(true);
    try {
      const created = await api<Run>('/api/runs', { method: 'POST', body: JSON.stringify(body) });
      closeMenus(); setCompareMode(false); setError('');
      setRuns(previous => [created, ...previous]);
      setSelected(created.id);
    } catch (e) { setError((e as Error).message); }
    finally { setStarting(false); }
  }

  async function removeRun(target: Run) {
    if (deletingId) return;
    setDeletingId(target.id);
    try {
      await api<{ id: string }>(`/api/runs/${target.id}`, { method: 'DELETE' });
      const saved = await api<Run[]>('/api/runs');
      setRuns(saved);
      if (selected === target.id) {
        const listed = saved.filter(isEvaluation);
        const next = listed.find(r => r.state === 'completed' && r.processed === r.total) ?? listed[0];
        setSelected(next ? next.id : null);
      }
    } catch (e) { setError((e as Error).message); }
    finally { setDeletingId(null); }
  }

  // While a run is in flight, the main ribbon doubles as its progress bar.
  const liveProgress = run && run.state !== 'completed' && run.state !== 'needs_attention' && run.total
    ? run.processed / run.total : null;
  // The ribbon keeps percent and error tally once the run settles; replay drives it through history.
  const ribbonStats = replaying && orderedPoints.length ? {
    percent: replayCount / orderedPoints.length,
    progress: replayCount / orderedPoints.length,
    errors: run && run.errors > 0 ? run.errors : null,
  } : run && run.total ? {
    percent: run.processed / run.total,
    progress: liveProgress,
    errors: run.errors > 0 ? run.errors : null,
  } : null;
  const pausable = run?.state === 'running' || run?.state === 'pausing' || run?.state === 'paused';

  const [busy, setBusy] = useState(false);
  async function runAction(path: 'pause' | 'resume' | 'retry') {
    if (!run || busy) return;
    setBusy(true);
    try {
      const updated = await api<Run>(`/api/runs/${run.id}/${path}`, { method: 'POST' });
      setRun(current => current && current.id === updated.id && current.revision > updated.revision ? current : updated);
      // A settled run has no open event stream; subscribe again to follow the retry.
      if (path === 'retry') setStream(value => value + 1);
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const [exporting, setExporting] = useState(false);
  async function exportImage() {
    if (!cardRef.current || exporting || (!compareMode && (!grid || !run))) return;
    setExporting(true);
    try {
      const safe = run ? runName(run).replace(/[^a-zA-Z0-9._-]/g, '_') : 'models';
      await exportPage(cardRef.current, compareMode ? `earthdots-${compareIds.length}-models.png`
        : `earthdots-${safe}-${run!.id}.png`);
    } catch (e) { setError((e as Error).message); }
    finally { setExporting(false); }
  }

  const pageLoading = !historyLoaded || !grid || !!selected && run?.id !== selected;
  const compactCorner = welcome && !compareMode;
  const accuracyTitle = run ? t('accuracyDetail', {
    balanced: percent(run.metrics.balanced_accuracy), area: percent(run.metrics.area_weighted_accuracy),
    land: percent(run.metrics.land_recall), water: percent(run.metrics.water_recall),
  }) : undefined;
  return <div className="app-shell showcase" data-run-state={run?.state ?? 'idle'}>
    <main className="showcase-workspace">
      <section className="map-card" ref={cardRef} aria-label={t('mapRegion')} data-comparing={compareMode} data-welcome={welcome}>
        <div className="brand-corner">
          <a className="brand" href="/" aria-label={t('home')}><span className="brand-symbol">{Array.from({ length: 9 }, (_, i) => <i key={i} />)}</span>earthdots<span className="brand-period">.</span></a>
          <a className="github-link" href="https://github.com/novye7/earthdots" target="_blank" rel="noreferrer" aria-label={t('githubRepo')} title={t('githubRepo')}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12" />
            </svg>
          </a>
        </div>
        <div className="model-corner" ref={menuRef} data-compact={compactCorner}>
          {compactCorner ? (
            <div className="model-tag model-tag-compact" data-open={panelOpen}>
              <button type="button" className="model-tag-new" aria-label={t('newRun')} title={t('newRun')}
                aria-haspopup="dialog" aria-expanded={panelOpen}
                onClick={() => { setMenuOpen(false); setHistoryOpen(false); setPanel(open => open ? null : 'run'); }}>
                <Plus size={19} strokeWidth={2.2} aria-hidden="true" />
                <span>{t('newRun')}</span>
              </button>
            </div>
          ) : (
            <div className="model-tag" data-comparing={compareMode} data-open={menuOpen || panelOpen || historyOpen}>
              <button type="button" className="model-tag-trigger" title={run ? runName(run) : undefined}
                aria-label={compareMode ? t('chooseCompared') : t('chooseModel')}
                aria-haspopup={compareMode ? 'dialog' : 'listbox'} aria-expanded={menuOpen}
                onClick={() => { setPanel(null); setHistoryOpen(false); setMenuOpen(open => !open); }}>
                <Bot size={30} aria-hidden="true" />
                <span className="model-tag-name" ref={nameRef}
                  style={nameSize ? { fontSize: `${nameSize}px` } : undefined}>{compareMode ? t('modelsCount', { count: compareIds.length }) : run ? runName(run) : '—'}</span>
                <ChevronDown size={22} className="chevron" aria-hidden="true" />
              </button>
              <button type="button" className="model-tag-compare" aria-label={compareMode ? t('exitCompare') : t('compare')}
                title={compareMode ? t('exitCompare') : t('compare')} aria-pressed={compareMode}
                onClick={() => {
                  setPanel(null); setHistoryOpen(false);
                  if (!compareMode) {
                    const first = modelOptions.find(r => r.id === selected) ?? modelOptions[0];
                    const second = modelOptions.find(r => r.id !== first?.id);
                    setCompareIds([first, second].filter((r): r is Run => !!r).map(r => r.id));
                    setMenuOpen(true);
                  } else setMenuOpen(false);
                  setCompareMode(mode => !mode);
                }}><LayoutGrid size={22} aria-hidden="true" /></button>
              <button type="button" className="model-tag-history" aria-label={t('history')} title={t('history')}
                aria-haspopup="dialog" aria-expanded={historyOpen}
                onClick={() => { setMenuOpen(false); setPanel(null); setHistoryOpen(open => !open); }}>
                <History size={22} strokeWidth={2.2} aria-hidden="true" />
              </button>
              <button type="button" className="model-tag-add" aria-label={t('newRun')} title={t('newRun')}
                aria-haspopup="dialog" aria-expanded={panelOpen}
                onClick={() => { setMenuOpen(false); setHistoryOpen(false); setCompareMode(false); setPanel(open => open ? null : 'run'); }}>
                <Plus size={24} aria-hidden="true" />
              </button>
            </div>
          )}
          {menuOpen && compareMode && <ComparisonPicker options={modelOptions} selected={compareIds}
            onToggle={id => setCompareIds(ids => ids.includes(id) ? ids.filter(value => value !== id) : ids.length < MAX_COMPARISON_MODELS ? [...ids, id] : ids)} />}
          {menuOpen && !compareMode && <ModelMenu options={modelOptions} activeId={selected}
            onChoose={option => { setMenuOpen(false); if (option.id !== selected) setSelected(option.id); }} />}
          {historyOpen && <HistoryMenu runs={historyRuns} activeId={selected} deletingId={deletingId}
            onChoose={r => { setCompareMode(false); setHistoryOpen(false); setError(''); if (r.id !== selected) setSelected(r.id); }}
            onDelete={removeRun} />}
          {panel === 'run' && config && <NewRunPanel form={form} onForm={changes => setForm(current => ({ ...current, ...changes }))}
            providers={providers} config={config} starting={starting} onManage={() => setPanel('providers')}
            onStart={() => startRun(runRequest(form, providers.find(p => p.id === form.providerId)))} />}
          {(panel === 'providers' || panel === 'add-provider') && config && <ProviderManager providers={providers}
            presets={config.presets} startAdding={panel === 'add-provider'} onBack={() => setPanel('run')}
            onChange={(next, chosen) => {
              setProviders(next);
              setForm(current => chosen ? { ...current, providerId: chosen, extra: null }
                : current.providerId === DEMO || next.some(p => p.id === current.providerId) ? current
                : { ...current, providerId: next[0]?.id ?? DEMO, extra: null });
            }} />}
        </div>
        {compareMode ? <ModelComparison exporting={exporting} onExport={exportImage} runs={compareIds.map(id => modelOptions.find(r => r.id === id)).filter((r): r is Run => !!r)} onSelect={setDetailPoint} /> : welcome ? <WelcomeStage grid={grid} starting={starting} onStartDemo={() => startRun({ mode: 'demo', step: 2, concurrency: 20 })} onAddProvider={() => { setMenuOpen(false); setHistoryOpen(false); setPanel('add-provider'); }} /> : <div className="comparison-stage" aria-busy={pageLoading}><div className="comparison-pair" data-loading={pageLoading} key={run?.id ?? 'idle'}>
          <section className="comparison-pane" aria-label={t('predictionRegion')}>
            <WorldMap grid={grid} points={shownPoints} view="prediction" onSelect={setDetailPoint} focusedIndex={focusedPoint} onFocusPoint={setFocusedPoint} />
            <MapMarker view="prediction" stats={ribbonStats} />
            <div className="map-footer">
              {replaying ? <div className="replay-bar" key="replay">
                <button type="button" className="run-control" onClick={togglePlayback}
                  aria-label={playing ? t('pauseReplay') : t('playReplay')} title={playing ? t('pauseReplay') : t('playReplay')}>
                  {playing ? <Pause size={24} strokeWidth={2.4} aria-hidden="true" /> : <Play size={24} strokeWidth={2.4} aria-hidden="true" />}
                </button>
                <input type="range" aria-label={t('replayProgress')} min={0} max={orderedPoints.length} value={replayCount}
                  onChange={e => { setPlaying(false); setReplayCount(Number(e.target.value)); }} />
                <span className="replay-count">{number(replayCount)} / {number(orderedPoints.length)}</span>
                <button type="button" className="run-control" onClick={exitReplay} aria-label={t('exitReplay')} title={t('exitReplay')}>
                  <X size={22} strokeWidth={2.4} aria-hidden="true" />
                </button>
              </div>
                : <>
                  <div className="map-footer-summary">
                  {run && <span className="model-watermark">{runName(run)}</span>}
                  {run?.accuracy != null && <span className="accuracy-value" role="status" title={accuracyTitle}
                    style={{ color: accuracyColor(run.accuracy) }}
                    aria-label={t('accuracy', { value: percent(run.accuracy) })}>{percent(run.accuracy)}</span>}
                  </div>
                  <div className="map-footer-actions">
                  {run && <RunMetrics key={run.id} run={run} />}
                  {pausable && <i className="footer-separator" aria-hidden="true">·</i>}
                  {(() => {
                    const mode = pausable ? 'live'
                      : run && (run.state === 'completed' || run.state === 'needs_attention') ? 'done' : 'idle';
                    const retry = run && run.errors > 0 && (run.state === 'paused' || run.state === 'needs_attention')
                      && <button type="button" className="run-control run-control-alert" onClick={() => runAction('retry')} disabled={busy}
                        aria-label={t('retryFailed', { count: number(run.errors) })} title={t('retryFailed', { count: number(run.errors) })}>
                        <RefreshCw size={26} strokeWidth={2.4} aria-hidden="true" /></button>;
                    return <div className="run-controls" key={mode}>
                      {mode === 'live' ? <>{retry}<button type="button" className="run-control"
                        onClick={() => runAction(run?.state === 'paused' ? 'resume' : 'pause')}
                        aria-label={run?.state === 'paused' ? t('resume') : t('pause')}
                        title={run?.state === 'paused' ? t('resume') : t('pause')}
                        disabled={run?.state === 'pausing' || busy}>
                        {run?.state === 'paused' ? <Play size={28} strokeWidth={2.4} aria-hidden="true" />
                          : <Pause size={28} strokeWidth={2.4} aria-hidden="true" />}
                      </button></>
                        : mode === 'done' ? <>
                          {retry}
                          <button type="button" className="run-control" onClick={enterReplay}
                            aria-label={t('replay')} title={t('replayHint')}>
                            <RotateCcw size={28} strokeWidth={2.4} aria-hidden="true" />
                          </button>
                          <a className="run-control" href={`/api/runs/${run!.id}/export`} download
                            aria-label={t('exportJsonl')} title={t('exportJsonlHint')}>
                            <Braces size={26} strokeWidth={2.4} aria-hidden="true" /></a>
                          <button type="button" className="run-control" onClick={exportImage}
                            aria-label={t('exportPng')} title={t('exportPngHint')} disabled={exporting}>
                            {exporting ? <Loader2 size={28} strokeWidth={2.4} className="spin" aria-hidden="true" />
                              : <ArrowDownToLine size={28} strokeWidth={2.4} aria-hidden="true" />}
                          </button>
                        </>
                          : null}
                    </div>;
                  })()}
                  </div>
                </>}
            </div>
          </section>
          <div className="comparison-side">
            <section className="comparison-pane" aria-label={t('truthRegion')}>
              <WorldMap grid={grid} points={points} view="truth" onSelect={setDetailPoint} focusedIndex={focusedPoint} onFocusPoint={setFocusedPoint} />
              <MapMarker view="truth" />
            </section>
            <section className="comparison-pane" aria-label={t('diffRegion')}>
              <WorldMap grid={grid} points={shownPoints} view="diff" onSelect={setDetailPoint} focusedIndex={focusedPoint} onFocusPoint={setFocusedPoint} />
              <MapMarker view="diff" />
            </section>
          </div>
        </div></div>}
        <div className="lang-switch" role="group" aria-label={t('language')}>
          <button type="button" aria-pressed={lang === 'en'} onClick={() => setLang('en')}>EN</button>
          <button type="button" aria-pressed={lang === 'zh'} onClick={() => setLang('zh')}>中文</button>
        </div>
      </section>
    </main>

    {detailPoint && <RequestDetails key={detailPoint.request_id} point={detailPoint} onClose={() => setDetailPoint(null)} />}

    {(error || connectionLost) && <div role="alert" className="error-banner">
      <span>{error || t('reconnecting')}</span>
      {error && <button aria-label={t('dismiss')} onClick={() => setError('')}><X size={15} /></button>}
    </div>}
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);
