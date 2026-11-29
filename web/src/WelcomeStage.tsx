import { useEffect, useMemo, useRef, useState } from 'react';
import { Loader2, Play, Plus } from 'lucide-react';
import { useI18n } from './i18n';
import { coords } from './types';
import type { Grid } from './types';

interface Candidate {
  idx: number;
  col: number;
  row: number;
  nx: number;
  ny: number;
  lat: number;
  lon: number;
  land: boolean;
  inCenter: boolean;
}

interface TrailDot {
  idx: number;
  nx: number;
  ny: number;
  land: boolean;
  bornAt: number;
}

interface ProbeReadout {
  nx: number;
  ny: number;
  lat: number;
  lon: number;
  land: boolean;
  visible: boolean;
  flip: boolean;
}

const TRAVEL_MS = 460;
const HOLD_MS = 1380;
const CYCLE_MS = TRAVEL_MS + HOLD_MS;
const TRAIL_LIFE_MS = 18_000;
const RIPPLE_MS = 950;
const MAX_TRAILS = 30;

const easeInOutCubic = (t: number) => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);

function inHeroSafeZone(nx: number, ny: number) {
  return nx > 0.24 && nx < 0.76 && ny > 0.30 && ny < 0.71;
}

function buildCandidates(grid: Grid) {
  const land: Candidate[] = [];
  const water: Candidate[] = [];
  for (let row = 0; row < grid.height; row++) {
    const ny = (row + 0.5) / grid.height;
    if (ny < 0.09 || ny > 0.85) continue;
    const lat = 90 - grid.step / 2 - row * grid.step;
    for (let col = 0; col < grid.width; col++) {
      const nx = (col + 0.5) / grid.width;
      if (nx < 0.03 || nx > 0.97) continue;
      const idx = row * grid.width + col;
      const isLand = grid.truth[idx] === 1;
      const item: Candidate = {
        idx, col, row, nx, ny, lat,
        lon: -180 + grid.step / 2 + col * grid.step,
        land: isLand,
        inCenter: inHeroSafeZone(nx, ny),
      };
      if (isLand) land.push(item);
      else water.push(item);
    }
  }
  return { land, water };
}

function candidateFromIndex(grid: Grid, idx: number): Candidate {
  const row = Math.floor(idx / grid.width);
  const col = idx % grid.width;
  const nx = (col + 0.5) / grid.width;
  const ny = (row + 0.5) / grid.height;
  return {
    idx, col, row, nx, ny,
    lat: 90 - grid.step / 2 - row * grid.step,
    lon: -180 + grid.step / 2 + col * grid.step,
    land: grid.truth[idx] === 1,
    inCenter: inHeroSafeZone(nx, ny),
  };
}

function pickNext(
  pool: { land: Candidate[]; water: Candidate[] },
  current: Candidate | null,
  recent: Set<number>,
  waterStreak: number,
  avoidCenter: boolean,
): Candidate | null {
  const preferLand = waterStreak >= 2 ? true : Math.random() < 0.64;
  const primary = preferLand ? pool.land : pool.water;
  const fallback = preferLand ? pool.water : pool.land;
  const list = primary.length ? primary : fallback;
  if (!list.length) return null;

  for (let attempt = 0; attempt < 40; attempt++) {
    const pick = list[Math.floor(Math.random() * list.length)];
    if (avoidCenter && pick.inCenter) continue;
    if (recent.has(pick.idx)) continue;
    if (current) {
      const dist = Math.hypot((pick.nx - current.nx) * 2, pick.ny - current.ny);
      if (dist < 0.28 || dist > 1.05) continue;
    }
    return pick;
  }
  const eligible = avoidCenter ? list.filter(c => !c.inCenter) : list;
  const source = eligible.length ? eligible : list;
  return source[Math.floor(Math.random() * source.length)];
}

/** Pre-render the static world dot matrix onto an offscreen canvas with a soft center falloff. */
function renderBaseMap(canvas: HTMLCanvasElement, grid: Grid, width: number, height: number, fadeCenter: boolean) {
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);

  const cell = width / grid.width;
  const landRadius = Math.max(0.9, cell * 0.34);
  const waterRadius = Math.max(0.55, cell * 0.125);
  const buckets = fadeCenter ? 6 : 1;
  const landPaths = Array.from({ length: buckets }, () => new Path2D());
  const waterPaths = Array.from({ length: buckets }, () => new Path2D());

  for (let row = 0; row < grid.height; row++) {
    const y = (row + 0.5) * cell;
    const ny = (row + 0.5) / grid.height;
    for (let col = 0; col < grid.width; col++) {
      const idx = row * grid.width + col;
      const x = (col + 0.5) * cell;
      let bucket = buckets - 1;
      if (fadeCenter) {
        const nx = (col + 0.5) / grid.width;
        const d = Math.hypot((nx - 0.5) / 0.27, (ny - 0.50) / 0.27);
        const t = Math.min(1, Math.max(0, (d - 0.35) / 0.9));
        const smooth = t * t * (3 - 2 * t);
        bucket = Math.min(buckets - 1, Math.floor(smooth * buckets));
      }
      if (grid.truth[idx]) {
        const p = landPaths[bucket];
        p.moveTo(x + landRadius, y);
        p.arc(x, y, landRadius, 0, Math.PI * 2);
      } else {
        const p = waterPaths[bucket];
        p.moveTo(x + waterRadius, y);
        p.arc(x, y, waterRadius, 0, Math.PI * 2);
      }
    }
  }

  for (let i = 0; i < buckets; i++) {
    const level = buckets === 1 ? 1 : 0.14 + 0.86 * (i / (buckets - 1));
    ctx.fillStyle = `rgba(214, 214, 214, ${(level * 0.72).toFixed(3)})`;
    ctx.fill(waterPaths[i]);
    ctx.fillStyle = `rgba(182, 182, 182, ${(level * 0.88).toFixed(3)})`;
    ctx.fill(landPaths[i]);
  }
}

export function WelcomeStage({ grid, starting, onStartDemo, onAddProvider }: {
  grid: Grid | null;
  starting: boolean;
  onStartDemo: () => void;
  onAddProvider?: () => void;
}) {
  const { t } = useI18n();
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const pointerRef = useRef<{ x: number; y: number; active: boolean }>({ x: 0, y: 0, active: false });
  const manualTargetRef = useRef<Candidate | null>(null);
  const [readout, setReadout] = useState<ProbeReadout | null>(null);
  const candidates = useMemo(() => (grid ? buildCandidates(grid) : null), [grid]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !grid || !candidates) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const baseCanvas = document.createElement('canvas');
    let width = 0;
    let height = 0;
    let dpr = window.devicePixelRatio || 1;
    let fadeCenter = window.innerWidth > 760;

    const resize = () => {
      dpr = Math.min(2, window.devicePixelRatio || 1);
      const rect = canvas.getBoundingClientRect();
      const nextWidth = Math.max(2, Math.round(rect.width * dpr));
      const nextHeight = Math.max(2, Math.round(rect.height * dpr));
      const nextFade = window.innerWidth > 760;
      if (nextWidth === width && nextHeight === height && nextFade === fadeCenter) return;
      width = nextWidth;
      height = nextHeight;
      fadeCenter = nextFade;
      canvas.width = width;
      canvas.height = height;
      renderBaseMap(baseCanvas, grid, width, height, fadeCenter);
    };
    resize();

    const observer = new ResizeObserver(resize);
    observer.observe(canvas);

    // Seed a calm initial set of points so the canvas feels alive on first paint.
    const trails: TrailDot[] = [];
    const recent = new Set<number>();
    let waterStreak = 0;
    const now0 = performance.now();
    let seedCursor: Candidate | null = null;
    for (let i = 0; i < (reducedMotion ? 16 : 6); i++) {
      const picked = pickNext(candidates, seedCursor, recent, waterStreak, fadeCenter);
      if (!picked) break;
      seedCursor = picked;
      recent.add(picked.idx);
      waterStreak = picked.land ? 0 : waterStreak + 1;
      trails.push({
        idx: picked.idx,
        nx: picked.nx,
        ny: picked.ny,
        land: picked.land,
        bornAt: now0 - (reducedMotion ? 1400 : (6 - i) * 1900),
      });
    }

    let from = seedCursor ?? pickNext(candidates, null, recent, 0, fadeCenter);
    let to = pickNext(candidates, from, recent, waterStreak, fadeCenter);
    let phaseStart = now0;
    let arrived = false;

    const showReadout = (target: Candidate, visible: boolean) => {
      setReadout({
        nx: target.nx,
        ny: target.ny,
        lat: target.lat,
        lon: target.lon,
        land: target.land,
        visible,
        flip: target.nx > 0.60,
      });
    };

    const drawScene = (now: number) => {
      if (!width || !height) return;
      const cell = width / grid.width;
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(baseCanvas, 0, 0);

      // Interactive proximity lens around the pointer.
      const ptr = pointerRef.current;
      if (ptr.active && !reducedMotion) {
        const px = ptr.x * width;
        const py = ptr.y * height;
        const radius = Math.max(cell * 6.5, 58 * dpr);
        const minCol = Math.max(0, Math.floor((px - radius) / cell));
        const maxCol = Math.min(grid.width - 1, Math.ceil((px + radius) / cell));
        const minRow = Math.max(0, Math.floor((py - radius) / cell));
        const maxRow = Math.min(grid.height - 1, Math.ceil((py + radius) / cell));
        for (let row = minRow; row <= maxRow; row++) {
          const cy = (row + 0.5) * cell;
          for (let col = minCol; col <= maxCol; col++) {
            const cx = (col + 0.5) * cell;
            const dist = Math.hypot(cx - px, cy - py);
            if (dist >= radius) continue;
            const falloff = Math.cos((dist / radius) * (Math.PI / 2));
            const k = falloff * falloff;
            const isLand = grid.truth[row * grid.width + col] === 1;
            const r = isLand ? cell * (0.34 + 0.08 * k) : cell * (0.125 + 0.07 * k);
            ctx.beginPath();
            ctx.arc(cx, cy, r, 0, Math.PI * 2);
            ctx.fillStyle = isLand
              ? `rgba(41, 41, 41, ${(0.42 * k).toFixed(3)})`
              : `rgba(122, 136, 146, ${(0.32 * k).toFixed(3)})`;
            ctx.fill();
          }
        }
        // Subtle target ring on the hovered grid cell.
        const hCol = Math.max(0, Math.min(grid.width - 1, Math.floor(ptr.x * grid.width)));
        const hRow = Math.max(0, Math.min(grid.height - 1, Math.floor(ptr.y * grid.height)));
        ctx.beginPath();
        ctx.arc((hCol + 0.5) * cell, (hRow + 0.5) * cell, Math.max(cell * 0.72, 4.5 * dpr), 0, Math.PI * 2);
        ctx.strokeStyle = 'rgba(41, 41, 41, 0.22)';
        ctx.lineWidth = 1 * dpr;
        ctx.stroke();
      }

      // Draw decaying memory trail dots and arrival ripples.
      for (let i = trails.length - 1; i >= 0; i--) {
        const item = trails[i];
        const age = reducedMotion ? 2200 : now - item.bornAt;
        if (!reducedMotion && age >= TRAIL_LIFE_MS) {
          recent.delete(item.idx);
          trails.splice(i, 1);
          continue;
        }
        const life = reducedMotion ? 0.72 : Math.max(0, 1 - age / TRAIL_LIFE_MS);
        const alpha = Math.pow(life, 1.35);
        const x = item.nx * width;
        const y = item.ny * height;
        const r = item.land
          ? cell * (0.35 + 0.09 * alpha)
          : cell * (0.15 + 0.13 * alpha);
        ctx.beginPath();
        ctx.arc(x, y, Math.max(1.1 * dpr, r), 0, Math.PI * 2);
        ctx.fillStyle = item.land
          ? `rgba(41, 41, 41, ${(0.86 * alpha).toFixed(3)})`
          : `rgba(116, 132, 144, ${(0.68 * alpha).toFixed(3)})`;
        ctx.fill();

        if (!reducedMotion && age < RIPPLE_MS) {
          const p = easeOutCubic(age / RIPPLE_MS);
          const ringR = cell * (0.55 + p * 3.1);
          ctx.beginPath();
          ctx.arc(x, y, ringR, 0, Math.PI * 2);
          ctx.strokeStyle = item.land
            ? `rgba(41, 41, 41, ${((1 - p) * 0.26).toFixed(3)})`
            : `rgba(116, 132, 144, ${((1 - p) * 0.24).toFixed(3)})`;
          ctx.lineWidth = 1 * dpr;
          ctx.stroke();
        }
      }

      if (!from || !to) return;

      if (reducedMotion) {
        const tx = to.nx * width;
        const ty = to.ny * height;
        ctx.beginPath();
        ctx.arc(tx, ty, Math.max(cell * 0.44, 2.5 * dpr), 0, Math.PI * 2);
        ctx.fillStyle = to.land ? '#292929' : '#748490';
        ctx.fill();
        drawReticle(ctx, tx, ty, 8.5 * dpr, 0.5, dpr);
        return;
      }

      // Check for a user-clicked coordinate override.
      if (manualTargetRef.current) {
        const manual = manualTargetRef.current;
        manualTargetRef.current = null;
        from = to;
        to = manual;
        phaseStart = now;
        arrived = false;
        setReadout(prev => (prev ? { ...prev, visible: false } : null));
      }

      const elapsed = now - phaseStart;
      if (elapsed >= CYCLE_MS) {
        const next = pickNext(candidates, to, recent, waterStreak, fadeCenter);
        if (next) {
          from = to;
          to = next;
          phaseStart = now;
          arrived = false;
          setReadout(prev => (prev ? { ...prev, visible: false } : null));
        }
      }

      const phaseElapsed = now - phaseStart;
      const sx = from.nx * width;
      const sy = from.ny * height;
      const ex = to.nx * width;
      const ey = to.ny * height;
      const arcLift = Math.min(height * 0.14, Math.hypot(ex - sx, ey - sy) * 0.16);
      const cx = (sx + ex) / 2;
      const cy = Math.max(cell * 2, (sy + ey) / 2 - arcLift);

      if (phaseElapsed < TRAVEL_MS) {
        const u = easeInOutCubic(phaseElapsed / TRAVEL_MS);
        // Quadratic Bezier point at u.
        const inv = 1 - u;
        const px = inv * inv * sx + 2 * inv * u * cx + u * u * ex;
        const py = inv * inv * sy + 2 * inv * u * cy + u * u * ey;

        // Subtle dashed trajectory arc.
        ctx.save();
        ctx.beginPath();
        ctx.moveTo(sx, sy);
        ctx.quadraticCurveTo(cx, cy, ex, ey);
        ctx.setLineDash([2.5 * dpr, 4 * dpr]);
        ctx.strokeStyle = `rgba(41, 41, 41, ${(0.09 * Math.sin(u * Math.PI)).toFixed(3)})`;
        ctx.lineWidth = 1 * dpr;
        ctx.stroke();
        ctx.restore();

        drawReticle(ctx, px, py, (11 - 2.5 * u) * dpr, 0.38 + 0.16 * u, dpr);
      } else {
        if (!arrived) {
          arrived = true;
          waterStreak = to.land ? 0 : waterStreak + 1;
          recent.add(to.idx);
          trails.push({ idx: to.idx, nx: to.nx, ny: to.ny, land: to.land, bornAt: now });
          while (trails.length > MAX_TRAILS) {
            const removed = trails.shift();
            if (removed) recent.delete(removed.idx);
          }
          showReadout(to, true);
        }

        const holdElapsed = phaseElapsed - TRAVEL_MS;
        const fadeOut = holdElapsed > HOLD_MS - 260 ? Math.max(0, (HOLD_MS - holdElapsed) / 260) : 1;
        if (fadeOut < 0.15) setReadout(prev => (prev?.visible ? { ...prev, visible: false } : prev));
        drawReticle(ctx, ex, ey, 8.2 * dpr, 0.54 * fadeOut, dpr);
      }
    };

    if (reducedMotion) {
      if (to) showReadout(to, true);
      drawScene(now0);
      const onResize = () => { resize(); drawScene(performance.now()); };
      window.addEventListener('resize', onResize);
      return () => { observer.disconnect(); window.removeEventListener('resize', onResize); };
    }

    let frameId = 0;
    const loop = (now: number) => {
      if (!document.hidden) drawScene(now);
      frameId = requestAnimationFrame(loop);
    };
    frameId = requestAnimationFrame(loop);

    const onVisibility = () => {
      if (!document.hidden) phaseStart = performance.now();
    };
    document.addEventListener('visibilitychange', onVisibility);

    return () => {
      cancelAnimationFrame(frameId);
      observer.disconnect();
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [grid, candidates]);

  function locatePointer(clientX: number, clientY: number) {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const x = (clientX - rect.left) / rect.width;
    const y = (clientY - rect.top) / rect.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return null;
    return { x, y };
  }

  return <div className="welcome-stage">
    <div className="welcome-map-frame">
      <canvas
        ref={canvasRef}
        className="welcome-map-canvas"
        role="img"
        aria-label={t('welcomeMap')}
        onMouseMove={event => {
          const pos = locatePointer(event.clientX, event.clientY);
          pointerRef.current = pos ? { ...pos, active: true } : { x: 0, y: 0, active: false };
        }}
        onMouseLeave={() => { pointerRef.current.active = false; }}
        onClick={event => {
          if (!grid) return;
          const pos = locatePointer(event.clientX, event.clientY);
          if (!pos) return;
          const col = Math.max(0, Math.min(grid.width - 1, Math.floor(pos.x * grid.width)));
          const row = Math.max(0, Math.min(grid.height - 1, Math.floor(pos.y * grid.height)));
          manualTargetRef.current = candidateFromIndex(grid, row * grid.width + col);
        }}
      />
      {readout && (
        <div
          className="welcome-probe-tag"
          data-visible={readout.visible}
          data-flip={readout.flip}
          data-land={readout.land}
          style={{ left: `${readout.nx * 100}%`, top: `${readout.ny * 100}%` }}
          aria-hidden="true"
        >
          <span className="welcome-probe-dot" />
          <span className="welcome-probe-coords">{coords(readout.lat, readout.lon)}</span>
          <span className="welcome-probe-sep">·</span>
          <span className="welcome-probe-label">{t(readout.land ? 'land' : 'water')}</span>
        </div>
      )}
    </div>
    <div className="welcome-hero">
      <h1>{t('welcomeTitle')}</h1>
      <div className="welcome-actions">
        <button type="button" className="welcome-primary" disabled={starting} onClick={onStartDemo}>
          {starting ? <Loader2 size={15} className="spin" aria-hidden="true" /> : <Play size={15} aria-hidden="true" />}
          {t('welcomeDemo')}
        </button>
        {onAddProvider && (
          <button type="button" className="welcome-secondary" onClick={onAddProvider}>
            <Plus size={15} aria-hidden="true" />
            {t('welcomeProvider')}
          </button>
        )}
      </div>
    </div>
  </div>;
}

function drawReticle(ctx: CanvasRenderingContext2D, x: number, y: number, radius: number, alpha: number, dpr: number) {
  if (alpha <= 0.01) return;
  const inner = radius * 0.56;
  ctx.save();
  ctx.strokeStyle = `rgba(41, 41, 41, ${alpha.toFixed(3)})`;
  ctx.lineWidth = 1 * dpr;
  ctx.beginPath();
  // Four crisp survey crosshair ticks.
  ctx.moveTo(x - radius, y); ctx.lineTo(x - inner, y);
  ctx.moveTo(x + inner, y); ctx.lineTo(x + radius, y);
  ctx.moveTo(x, y - radius); ctx.lineTo(x, y - inner);
  ctx.moveTo(x, y + inner); ctx.lineTo(x, y + radius);
  ctx.stroke();
  ctx.restore();
}
