import { hasKey, t } from './i18n';

export type Mode = 'demo' | 'api';
export type MapView = 'prediction' | 'truth' | 'errors' | 'diff';
export type Kind = 'openai' | 'systemone';
export interface Preset { id: string; name: string; kind: Kind; base_url: string; key_env: string; extra_body: Record<string, unknown> }
export interface Config {
  version: string; prompt: string; presets: Preset[]; steps: number[];
  defaults: { temperature: number; auto_retries: number };
  max_concurrency: number; max_auto_retries: number; live_point_limit: number | null; total_live_tokens: number;
}
export interface Provider {
  id: string; name: string; kind: Kind; base_url: string; key_env: string; extra_body: Record<string, unknown>;
  key_source: 'stored' | 'env' | null; key_hint: string | null; created: number;
}
export interface Run {
  id: string; mode: Mode; step: number; total: number;
  state: 'running' | 'pausing' | 'paused' | 'completed' | 'needs_attention';
  created: number; revision: number; processed: number; valid: number; errors: number;
  in_flight: number; input_tokens: number; output_tokens: number; tokens: number;
  unknown_usage: number; elapsed: number; rate: number; eta: number | null;
  accuracy: number | null;
  metrics: { area_weighted_accuracy: number | null; land_recall: number | null; water_recall: number | null; balanced_accuracy: number | null };
  attempts: number; retries: number; retry_waiting: number; first_attempt_errors: number;
  config: {
    model: string; purpose?: 'evaluation' | 'model_test'; concurrency?: number; auto_retries?: number;
    provider: { id: string; name: string; kind: Kind | 'demo'; base_url: string };
    params?: { temperature: number | null; extra_body: Record<string, unknown> };
  };
}
export interface Point {
  idx: number; lat: number; lon: number; truth: number; label: number | null;
  status: 'in_flight' | 'retry_wait' | 'ok' | 'invalid' | 'error' | 'interrupted';
  confidence?: number | null; p_land?: number | null;
  attempts: number;
  answer: string | null; request_id: number; latency: number | null;
  input_tokens: number | null; output_tokens: number | null;
  error: string | null; updated_revision: number;
}
export interface Grid { step: number; width: number; height: number; truth: number[]; sha256: string }
export interface Snapshot { run: Run; points: Point[] }
export interface RequestRecord {
  id: number; status: string; request: unknown; response: unknown;
  run_id: string; point_idx: number; attempt: number;
  response_text: string | null; http_status: number | null; error: string | null;
}

export const number = (value: number) => value.toLocaleString('en-US');
export const percent = (value: number | null | undefined) => value == null ? '—' : `${(value * 100).toFixed(2)}%`;
export const coords = (lat: number, lon: number) =>
  `${Math.abs(lat)}°${lat >= 0 ? 'N' : 'S'}  ${Math.abs(lon)}°${lon >= 0 ? 'E' : 'W'}`;
/** Simulated runs have no model; every other run is known by its model ID. */
export const runName = (run: Run) => run.mode === 'demo' ? t('simulation') : run.config.model;
export const providerName = (run: Run) => run.mode === 'demo' ? t('simulation') : run.config.provider.name;
export const gridPoints = (step: number) => (180 / step) * (360 / step);
export function duration(seconds: number | null | undefined): string {
  if (seconds == null || !Number.isFinite(seconds)) return '—';
  const rounded = Math.max(0, Math.ceil(seconds));
  const hours = Math.floor(rounded / 3600);
  return [hours || null, Math.floor(rounded / 60) % 60, rounded % 60]
    .filter(v => v !== null).map(v => String(v).padStart(2, '0')).join(':');
}

export class ApiError extends Error {
  constructor(message: string, readonly code?: string) { super(message); }
}

export async function api<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init?.body ? { ...init, headers: { 'Content-Type': 'application/json', ...init.headers } } : init);
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    // Known codes are shown in the interface language; anything else keeps the server's wording.
    const key = `error.${data?.code}`;
    throw new ApiError(hasKey(key) ? t(key, data.params) : typeof data?.detail === 'string' ? data.detail : t('requestFailed'), data?.code);
  }
  return data as T;
}
