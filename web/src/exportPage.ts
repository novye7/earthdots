import { getFontEmbedCSS, toBlob } from 'html-to-image';
import { t } from './i18n';

let embeddedFonts: Promise<string> | undefined;
let cachedArtwork: { key: string; image: Promise<HTMLImageElement> } | undefined;
const mapImages = new WeakMap<HTMLCanvasElement, { version: string; url: string }>();

export function prepareExport(source: HTMLElement) {
  embeddedFonts ??= document.fonts.ready.then(() => getFontEmbedCSS(source, { preferredFontFormat: 'woff2' }))
    .catch(error => { embeddedFonts = undefined; throw error; });
  return embeddedFonts;
}

function getArtwork(source: HTMLElement, width: number, height: number) {
  const key = JSON.stringify([width, height, ...['::before', '::after'].map(pseudo => {
    const s = getComputedStyle(source, pseudo);
    return [s.cssText, s.display, s.width, s.height, s.left, s.right, s.top, s.bottom, s.opacity, s.transform, s.backgroundImage];
  })]);
  if (cachedArtwork?.key !== key) cachedArtwork = { key, image: artwork(source, width, height) };
  return cachedArtwork.image.then(image => image.cloneNode() as HTMLImageElement);
}

async function artwork(source: HTMLElement, width: number, height: number) {
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(width * 2); canvas.height = Math.round(height * 2);
  const ctx = canvas.getContext('2d')!;
  ctx.scale(2, 2);
  for (const pseudo of ['::before', '::after']) {
    const style = getComputedStyle(source, pseudo);
    const url = style.backgroundImage.match(/url\(["']?(.*?)["']?\)/)?.[1];
    if (!url || style.display === 'none') continue;
    const image = new Image(); image.src = url; await image.decode();
    const w = parseFloat(style.width), h = parseFloat(style.height);
    const plane = document.createElement('canvas');
    plane.width = Math.round(w * 2); plane.height = Math.round(h * 2);
    const p = plane.getContext('2d')!; p.scale(2, 2);
    if (pseudo === '::after') {
      p.beginPath(); p.moveTo(0, h * .28); p.lineTo(w, 0);
      p.lineTo(w * .82, h * .76); p.lineTo(w * .18, h); p.closePath(); p.clip();
      p.drawImage(image, w - 380, h - 380, 380, 380);
    } else p.drawImage(image, 0, 0, w, h);
    // Rasterize the CSS masks: SVG foreignObject omits masked photographs in Chrome.
    p.globalCompositeOperation = 'destination-in';
    const gradient = p.createLinearGradient(0, 0, w, pseudo === '::before' ? h : 0);
    if (pseudo === '::before') {
      gradient.addColorStop(.38, 'transparent'); gradient.addColorStop(.74, '#000');
    } else { gradient.addColorStop(0, '#000'); gradient.addColorStop(1, 'transparent'); }
    p.fillStyle = gradient; p.fillRect(0, 0, w, h);
    const x = style.left !== 'auto' ? parseFloat(style.left) : width - parseFloat(style.right) - w;
    const y = style.top !== 'auto' ? parseFloat(style.top) : height - parseFloat(style.bottom) - h;
    const matrix = new DOMMatrix(style.transform === 'none' ? undefined : style.transform);
    ctx.save(); ctx.globalAlpha = parseFloat(style.opacity);
    ctx.translate(x + w / 2, y + h / 2); ctx.transform(matrix.a, matrix.b, matrix.c, matrix.d, matrix.e, matrix.f);
    ctx.drawImage(plane, -w / 2, -h / 2, w, h); ctx.restore();
  }
  const image = new Image(); image.src = canvas.toDataURL();
  image.className = 'export-artwork';
  return image;
}

// Capture an isolated copy so export styling never flashes on the live page.
export async function exportPage(source: HTMLElement, filename: string) {
  await document.fonts.ready;
  const fontCSS = prepareExport(source);
  const rect = source.getBoundingClientRect();
  const host = document.createElement('div');
  host.style.cssText = `position:fixed;left:-10000px;top:0;width:${rect.width}px;height:${rect.height}px;pointer-events:none;`;
  host.setAttribute('aria-hidden', 'true');
  const copy = source.cloneNode(true) as HTMLElement;
  copy.dataset.export = 'true';
  copy.style.width = `${rect.width}px`;
  copy.style.height = `${rect.height}px`;
  copy.prepend(await getArtwork(source, rect.width, rect.height));
  const originals = source.querySelectorAll('canvas');
  copy.querySelectorAll('canvas').forEach((canvas, i) => {
    const image = new Image();
    const original = originals[i], version = original.dataset.renderVersion;
    const cached = mapImages.get(original);
    const url = version && cached?.version === version ? cached.url : original.toDataURL();
    if (version) mapImages.set(original, { version, url });
    image.src = url;
    image.style.cssText = 'display:block;width:100%;height:100%';
    canvas.replaceWith(image);
  });
  const rings = source.querySelectorAll<SVGSVGElement>('.model-coverage-ring');
  copy.querySelectorAll('.model-coverage-ring').forEach((ring, i) => {
    const original = rings[i], bounds = original.getBoundingClientRect();
    const canvas = document.createElement('canvas');
    canvas.width = Math.ceil(bounds.width * 2); canvas.height = Math.ceil(bounds.height * 2);
    const ctx = canvas.getContext('2d')!;
    ctx.scale(canvas.width / 20, canvas.height / 20); ctx.lineWidth = 2;
    const circles = original.querySelectorAll('circle');
    ctx.strokeStyle = getComputedStyle(circles[0]).stroke;
    ctx.beginPath(); ctx.arc(10, 10, 7, 0, Math.PI * 2); ctx.stroke();
    const coverage = parseFloat(circles[1].getAttribute('stroke-dasharray') ?? '0') / 100;
    ctx.strokeStyle = getComputedStyle(circles[1]).stroke;
    ctx.beginPath(); ctx.arc(10, 10, 7, -Math.PI / 2, -Math.PI / 2 + coverage * Math.PI * 2); ctx.stroke();
    const image = new Image(); image.src = canvas.toDataURL();
    image.style.cssText = `width:${bounds.width}px;height:${bounds.height}px;display:block;`;
    ring.replaceWith(image);
  });
  host.append(copy);
  document.body.append(host);
  try {
    const blob = await toBlob(copy, {
      pixelRatio: 2, width: rect.width, height: rect.height,
      fontEmbedCSS: await fontCSS,
      style: { margin: '0' },
      filter: node => !(node instanceof Element && node.matches('.model-corner,.map-footer-actions,.comparison-export,.map-marker-stats,.map-target,.latitude-labels,.longitude-labels,.lang-switch,.github-link,.welcome')),
    });
    if (!blob) throw new Error(t('exportFailed'));
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.download = filename;
    link.href = url;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } finally { host.remove(); }
}
