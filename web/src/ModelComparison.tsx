import { useEffect, useState } from 'react';
import type { CSSProperties } from 'react';
import { ArrowDownToLine, Check, Loader2, RotateCcw } from 'lucide-react';
import { WorldMap } from './Map';
import { gridPointCount, isFullGrid } from './modelRuns';
import { useI18n } from './i18n';
import { api, number, percent, runName } from './types';
import type { Grid, Point, Run, Snapshot } from './types';

export const MAX_COMPARISON_MODELS = 9;

export function CoverageRing({ run }: { run: Run }) {
  const { t } = useI18n();
  return <span className="model-option-coverage" data-full={isFullGrid(run)}>
    <svg className="model-coverage-ring" viewBox="0 0 20 20" role="img"
      aria-label={t('tested', { done: number(run.processed), total: number(gridPointCount(run)) })}>
      <circle className="model-coverage-track" cx="10" cy="10" r="7" />
      <circle className="model-coverage-value" cx="10" cy="10" r="7" pathLength="100"
        strokeDasharray={`${Math.min(100, run.processed / gridPointCount(run) * 100)} 100`} />
    </svg>
  </span>;
}

export function ComparisonPicker({ options, selected, onToggle }: {
  options: Run[]; selected: string[]; onToggle: (id: string) => void;
}) {
  const { t } = useI18n();
  return <div className="model-menu" role="dialog" aria-label={t('chooseCompared')}>
    <div className="model-menu-scroll">
      {options.map(run => <button key={run.id} type="button" className="model-option"
        disabled={!selected.includes(run.id) && selected.length >= MAX_COMPARISON_MODELS}
        aria-pressed={selected.includes(run.id)} onClick={() => onToggle(run.id)}>
        <span className="model-option-content"><CoverageRing run={run} />
          <span className="model-option-name">{runName(run)}</span></span>
        {selected.includes(run.id) && <Check size={16} aria-hidden="true" />}
      </button>)}
      {!options.length && <div className="model-menu-empty">{t('noCompleted')}</div>}
    </div>
  </div>;
}

type Focus = { lat: number; lon: number } | null;

function PredictionCard({ run, focus, onFocus, onSelect }: {
  run: Run; focus: Focus; onFocus: (focus: Focus) => void; onSelect: (point: Point) => void;
}) {
  const { t } = useI18n();
  const name = runName(run);
  const [data, setData] = useState<{ grid: Grid; snapshot: Snapshot; points: Map<number, Point> } | null>(null);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError('');
    Promise.all([
      api<Grid>(`/api/grid/${run.step}`, { signal: controller.signal }),
      api<Snapshot>(`/api/runs/${run.id}`, { signal: controller.signal }),
    ]).then(([grid, snapshot]) => {
      if (!controller.signal.aborted) setData({ grid, snapshot, points: new Map(snapshot.points.map(p => [p.idx, p])) });
    }).catch(e => { if (!controller.signal.aborted) setError(e.message); });
    return () => controller.abort();
  }, [run.id, run.step, retry]);
  const current = data?.snapshot.run ?? run;
  const grid = data?.grid;
  const focusedIndex = grid && focus
    ? Math.min(grid.height - 1, Math.max(0, Math.floor((90 - focus.lat) / grid.step))) * grid.width
      + Math.min(grid.width - 1, Math.max(0, Math.floor((focus.lon + 180) / grid.step))) : null;
  return <section className="prediction-card" aria-label={t('predictionOf', { name })} aria-busy={!data && !error}>

    {data ? <div className="prediction-card-map">
      <WorldMap grid={data.grid} points={data.points} view="prediction" onSelect={onSelect}
        focusedIndex={focusedIndex} onFocusPoint={idx => onFocus(idx == null ? null : {
          lat: 90 - data.grid.step / 2 - Math.floor(idx / data.grid.width) * data.grid.step,
          lon: -180 + data.grid.step / 2 + idx % data.grid.width * data.grid.step,
        })} />
    </div> : <div className="prediction-card-placeholder" role="status">
      {error ? <><span>{error}</span><button aria-label={t('reload', { name })} onClick={() => setRetry(n => n + 1)}><RotateCcw size={22} /></button></>
        : <Loader2 size={24} className="spin" aria-label={t('loadingMap')} />}
    </div>}
    <footer className="prediction-card-caption"><CoverageRing run={current} />
      <span className="prediction-card-name" title={name}>{name}</span>
      <span className="accuracy-value" role="status" aria-label={current.accuracy == null ? t('noAccuracy') : t('accuracy', { value: percent(current.accuracy) })}
        style={current.accuracy == null ? undefined : { color: `hsl(${Math.round(6 + current.accuracy * 142)} 32% 40% / 0.4)` }}>
        {percent(current.accuracy)}
      </span>
    </footer>
  </section>;
}

export function ModelComparison({ runs, onSelect, onExport, exporting }: {
  runs: Run[]; onSelect: (point: Point) => void; onExport: () => void; exporting: boolean;
}) {
  const { t } = useI18n();
  const [focus, setFocus] = useState<Focus>(null);
  const visible = runs.slice(0, MAX_COMPARISON_MODELS).sort((a, b) =>
    (a.accuracy ?? Infinity) - (b.accuracy ?? Infinity) || runName(a).localeCompare(runName(b)));
  const columns = visible.length > 4 ? 3 : visible.length > 1 ? 2 : 1;
  const rows = Math.max(1, Math.ceil(visible.length / columns));
  return <div className="model-comparison-stage" aria-label={t('comparisonRegion')}>
    <div className="model-comparison-grid" style={{
      gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))`,
      // CSS uses the same dimensions to fit all rows inside the available height.
      '--comparison-columns': columns, '--comparison-rows': rows,
    } as CSSProperties}>
      {visible.map(run => <PredictionCard key={run.id} run={run} focus={focus} onFocus={setFocus} onSelect={onSelect} />)}
      {!runs.length && <div className="comparison-empty">{t('pickModels')}</div>}
    </div>
    <button type="button" className="comparison-export run-control" aria-label={t('exportComparison')}
      title={t('exportComparison')} disabled={exporting || !visible.length}
      onClick={event => {
        const stage = event.currentTarget.parentElement;
        if (stage?.querySelector('.prediction-card[aria-busy="true"],.prediction-card-placeholder')) return;
        onExport();
      }}>
      {exporting ? <Loader2 size={28} className="spin" /> : <ArrowDownToLine size={28} strokeWidth={2.4} />}
    </button>
  </div>;
}
