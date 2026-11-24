import { useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import landIcon from './icons/land.svg';
import waterIcon from './icons/water.svg';
import type { Grid, Point, MapView } from './types';
import { coords } from './types';
import { useI18n } from './i18n';
import type { Key } from './i18n';

const mapLabels: Record<MapView, Key> = { prediction: 'mapPrediction', truth: 'mapTruth', errors: 'mapErrors', diff: 'mapDiff' };
import { drawWorldMap } from './mapRendering';

const EMPTY_POINTS = new Map<number, Point>();

export function WorldMap({ grid, points, view, onSelect, focusedIndex, onFocusPoint }: {
  grid: Grid | null; points: Map<number, Point>; view: MapView; onSelect: (p: Point) => void;
  focusedIndex: number | null; onFocusPoint: (idx: number | null) => void;
}) {
  const { t } = useI18n();
  const canvas = useRef<HTMLCanvasElement>(null);
  const renderedPoints = view === 'truth' ? EMPTY_POINTS : points;
  const [cursor, setCursor] = useState<{ x: number; y: number } | null>(null);
  useLayoutEffect(() => {
    if (!canvas.current || !grid) return;
    const element = canvas.current;
    const buffer = document.createElement('canvas');
    let lastWidth = 0;
    const render = () => {
      const width = Math.max(2, Math.round(element.getBoundingClientRect().width * window.devicePixelRatio / 2) * 2);
      if (width === lastWidth) return;
      lastWidth = width;
      if (width >= grid.width * 4) {
        drawWorldMap(element, grid, renderedPoints, view, { width });
      } else {
        // Supersample subpixel dots so narrow maps retain coastlines without moiré.
        drawWorldMap(buffer, grid, renderedPoints, view, { width: grid.width * 4 });
        element.width = width; element.height = width / 2;
        const context = element.getContext('2d');
        if (!context) return;
        context.imageSmoothingEnabled = true;
        context.imageSmoothingQuality = 'high';
        context.drawImage(buffer, 0, 0, width, width / 2);
      }
      element.dataset.renderVersion = String(Number(element.dataset.renderVersion ?? 0) + 1);
    };
    render();
    const observer = new ResizeObserver(render);
    observer.observe(element);
    return () => observer.disconnect();
  }, [grid, renderedPoints, view]);

  const point = focusedIndex != null ? points.get(focusedIndex) : undefined;
  const position = grid && focusedIndex != null ? {
    x: (focusedIndex % grid.width + .5) / grid.width * 100,
    y: (Math.floor(focusedIndex / grid.width) + .5) / grid.height * 100,
  } : null;
  const lat = grid && focusedIndex != null ? 90 - grid.step / 2 - Math.floor(focusedIndex / grid.width) * grid.step : 0;
  const lon = grid && focusedIndex != null ? -180 + grid.step / 2 + (focusedIndex % grid.width) * grid.step : 0;

  const label = view === 'truth' && grid && focusedIndex != null ? grid.truth[focusedIndex]
    : point?.status === 'ok' ? point.label : null;
  const correctness = view !== 'truth' && point?.status === 'ok'
    ? point.label === point.truth ? 'correct' : 'incorrect' : 'neutral';

  function indexAt(clientX: number, clientY: number) {
    if (!grid || !canvas.current) return null;
    const rect = canvas.current.getBoundingClientRect();
    const col = Math.max(0, Math.min(grid.width - 1, Math.floor((clientX - rect.left) / rect.width * grid.width)));
    const row = Math.max(0, Math.min(grid.height - 1, Math.floor((clientY - rect.top) / rect.height * grid.height)));
    return row * grid.width + col;
  }
  return <div className="map-stage"><div className="world-wrap">
    <div className="latitude-labels" aria-hidden="true"><span>90°N</span><span>0°</span><span>90°S</span></div>
    <div className="canvas-wrap">
      <canvas ref={canvas} width={2160} height={1080} role="img"
        aria-label={t('mapPoints', { label: t(mapLabels[view]), count: points.size })}
        onMouseLeave={() => { setCursor(null); onFocusPoint(null); }}
        onMouseMove={e => {
          setCursor({ x: e.clientX, y: e.clientY });
          onFocusPoint(indexAt(e.clientX, e.clientY));
        }}
        onClick={e => {
          const idx = indexAt(e.clientX, e.clientY);
          const selected = idx != null ? points.get(idx) : undefined;
          if (selected) onSelect(selected);
        }} />
      {position && grid && focusedIndex != null && <>
      <span className="map-target" style={{ left: `${position.x}%`, top: `${position.y}%` }} aria-hidden="true" />
      {cursor && createPortal(<div className="map-tooltip" data-correctness={correctness}
        style={{ left: cursor.x + 14, top: cursor.y + 14 }}>
        {label != null && <span className="map-label-icon" role="img" aria-label={t(label ? 'land' : 'water')}
          style={{ maskImage: `url("${label ? landIcon : waterIcon}")`, WebkitMaskImage: `url("${label ? landIcon : waterIcon}")` }} />}
        <div className="map-tooltip-content"><span>{coords(lat, lon)}</span>
          {label == null && <strong>{t(point?.status === 'retry_wait' ? 'pointRetryWait'
            : point?.status === 'in_flight' ? 'pointInFlight' : point ? 'pointFailed' : 'pointPending')}</strong>}
        </div>
      </div>, document.body)}</>}
    </div>
    <div className="longitude-labels" aria-hidden="true"><span>180°W</span><span>90°W</span><span>0°</span><span>90°E</span><span>180°E</span></div>
  </div></div>;
}

export function IdlePrediction() {
  const { t } = useI18n();
  const dots: { x: number; y: number; radius: number }[] = [];
  for (let latitude = -84; latitude <= 84; latitude += 7) {
    const lat = latitude * Math.PI / 180;
    for (let longitude = -90; longitude <= 90; longitude += 7) {
      const lon = longitude * Math.PI / 180;
      const depth = Math.cos(lat) * Math.cos(lon);
      dots.push({ x: 200 + 86 * Math.cos(lat) * Math.sin(lon), y: 100 - 86 * Math.sin(lat), radius: .65 + depth * .7 });
    }
  }
  return <div className="map-stage idle-prediction"><div className="world-wrap">
    <svg viewBox="0 0 400 200" role="img" aria-label={t('idleGlobe')} className="idle-globe">
      <g transform="rotate(-15 200 100)">{dots.map((dot, index) => <circle key={index} cx={dot.x} cy={dot.y} r={dot.radius} />)}</g>
    </svg>
  </div></div>;
}
