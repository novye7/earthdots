import { useId } from 'react';
import { Bot, Globe2, ScanLine } from 'lucide-react';
import { useI18n } from './i18n';

const labels = { prediction: 'viewPrediction', truth: 'viewTruth', diff: 'viewDiff' } as const;

// Icons and textures belong to the same ribbon; each texture also works without color.
export function MapMarker({ view, stats }: {
  view: 'prediction' | 'truth' | 'diff';
  stats?: { percent: number; progress: number | null; errors: number | null } | null;
}) {
  const { t } = useI18n();
  const id = useId();
  const Icon = view === 'prediction' ? Bot : view === 'truth' ? Globe2 : ScanLine;
  return <div className={`map-marker map-marker-${view}`} role="img" aria-label={t(labels[view])} title={t(labels[view])}>
    <Icon className="map-marker-icon" size={14} strokeWidth={1.6} aria-hidden="true" />
    <svg className="map-marker-texture" aria-hidden="true">
      <defs>
        <pattern id={`${id}-dots`} patternUnits="userSpaceOnUse"
          width={view === 'diff' ? 56 : 16} height={24}>
          {view === 'prediction' ? <g fill="currentColor">
            <circle cx={4} cy={5} r={1.2} />
            <circle cx={12} cy={12} r={1.2} />
            <circle cx={4} cy={19} r={1.2} />
          </g> : view === 'truth' ? <g fill="currentColor" opacity={.55}>
            <circle cx={4} cy={8} r={1} />
            <circle cx={12} cy={16} r={1} />
          </g> : <>
            <g fill="#9b9696" opacity={.4}>
              <circle cx={4} cy={8} r={1} />
              <circle cx={32} cy={16} r={1} />
            </g>
            <g fill="currentColor">
              <circle cx={18} cy={16} r={1.25} />
              <circle cx={46} cy={8} r={1.25} />
            </g>
          </>}
        </pattern>
      </defs>
      <rect width="100%" height="100%" fill={`url(#${id}-dots)`} />
    </svg>
    {stats != null && <>
      {stats.progress != null && <span className="map-marker-progress"
        style={{ width: `${Math.min(100, Math.max(0, stats.progress * 100))}%` }} />}
      <span className="map-marker-stats">
        {stats.errors != null && <span className="map-marker-errors">×{stats.errors}</span>}
        <span className="map-marker-percent">{Math.round(stats.percent * 100)}%</span>
      </span>
    </>}
  </div>;
}
