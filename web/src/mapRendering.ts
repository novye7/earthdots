import { t } from './i18n';
import type { Grid, Point, MapView } from './types';

export function drawWorldMap(canvas: HTMLCanvasElement, grid: Grid, points: ReadonlyMap<number, Point>,
  view: MapView, { width = 2160, revealUnder = Infinity } = {}) {
  canvas.width = width;
  canvas.height = width / 2;
  const ctx = canvas.getContext('2d');
  if (!ctx) throw new Error(t('drawFailed'));
  const cell = width / grid.width;
  ctx.fillStyle = '#ffffff';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // Batch circles by color so live updates do not require one fill per point.
  const paths = new Map<string, Path2D>();
  for (let idx = 0; idx < grid.width * grid.height; idx++) {
    const point = points.get(idx);
    if (view !== 'truth' && (!point || point.status === 'in_flight' || point.status === 'retry_wait'
      || point.request_id >= revealUnder)) continue;
    const x = (idx % grid.width + .5) * cell;
    const y = (Math.floor(idx / grid.width) + .5) * cell;
    let color = '#dedede';
    let radius = cell * .075;
    if (view === 'truth') {
      color = grid.truth[idx] ? '#292929' : '#c9c9c9';
      radius = cell * (grid.truth[idx] ? .43 : .16);
    } else if (point?.status === 'ok') {
      if (view === 'errors') {
        color = point.label === point.truth ? '#dedede' : '#292929';
        radius = cell * .43;
      } else if (view === 'diff' && point.label !== point.truth) {
        // Wrong answers carry the tooltip's incorrect red so mistakes read at a glance.
        color = '#c74e4e';
        radius = cell * .43;
      } else {
        color = point.label ? '#292929' : '#c9c9c9';
        radius = cell * (point.label ? .43 : .16);
      }
    } else if (point) {
      color = '#999999';
      radius = cell * .43;
    }
    let path = paths.get(color);
    if (!path) { path = new Path2D(); paths.set(color, path); }
    path.moveTo(x + radius, y);
    path.arc(x, y, radius, 0, Math.PI * 2);
  }
  for (const [color, path] of paths) { ctx.fillStyle = color; ctx.fill(path); }
}
