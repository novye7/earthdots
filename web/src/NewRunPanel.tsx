import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Loader2, RotateCw, Settings2, X } from 'lucide-react';
import { useI18n } from './i18n';
import { keyStatus } from './Providers';
import { api, gridPoints, number } from './types';
import type { Config, Provider, Run, Snapshot } from './types';

export const DEMO = 'demo';
export interface RunForm {
  providerId: string; model: string; step: number; limit: number | null; concurrency: number;
  temperature: string; retries: number; extra: string | null; advanced: boolean;
}

const MODEL_ID = /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,199}$/;
const SAMPLES = [100, 500, 2000];

function parseObject(text: string): Record<string, unknown> | null {
  if (!text.trim()) return {};
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null;
  } catch { return null; }
}

/** The request settings a form describes, or null while they are incomplete. */
export function runRequest(form: RunForm, provider: Provider | undefined) {
  if (form.providerId === DEMO) return { mode: 'demo', step: form.step, limit: form.limit ?? undefined, concurrency: form.concurrency };
  const extra = form.extra == null ? undefined : parseObject(form.extra);
  const temperature = form.temperature.trim() === '' ? null : Number(form.temperature);
  if (!provider || !MODEL_ID.test(form.model.trim()) || extra === null
    || (temperature !== null && !(temperature >= 0 && temperature <= 2))) return null;
  return {
    mode: 'api', provider_id: provider.id, model: form.model.trim(), step: form.step, limit: form.limit ?? undefined,
    concurrency: form.concurrency, auto_retries: form.retries,
    ...(provider.kind === 'openai' ? { temperature, extra_body: extra } : {}),
  };
}

function ProviderSelect({ providers, value, onChange }: { providers: Provider[]; value: string; onChange: (id: string) => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const current = providers.find(provider => provider.id === value);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);
  const option = (id: string, name: string, detail: string, missing = false) => <button key={id} type="button" role="option"
    aria-selected={id === value} className="dark-option" onClick={() => { onChange(id); setOpen(false); }}>
    <span className="dark-option-text"><span>{name}</span><small data-missing={missing}>{detail}</small></span>
    {id === value && <Check size={14} aria-hidden="true" />}
  </button>;
  return <div className="dark-select" ref={root} onKeyDown={event => { if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); } }}>
    <button type="button" className="config-input dark-select-trigger" aria-haspopup="listbox" aria-expanded={open}
      onClick={() => setOpen(value => !value)}>
      <span>{value === DEMO ? t('simulation') : current?.name ?? '—'}</span><ChevronDown size={14} aria-hidden="true" />
    </button>
    {open && <div className="dark-menu" role="listbox" aria-label={t('provider')}>
      {providers.map(provider => option(provider.id, provider.name, keyStatus(provider, t), !provider.key_source))}
      {option(DEMO, t('simulation'), t('simulationHint'))}
    </div>}
  </div>;
}

function ModelInput({ provider, value, onChange }: { provider: Provider; value: string; onChange: (model: string) => void }) {
  const { t } = useI18n();
  const [models, setModels] = useState<string[] | null>(null);
  const [state, setState] = useState<'idle' | 'loading' | 'failed'>('idle');
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const requested = useRef('');

  function load(refresh = false) {
    const key = provider.id + provider.base_url;
    if (!refresh && requested.current === key) return;
    requested.current = key;
    setState('loading');
    // Listing models never sends an inference request.
    api<{ models: { id: string }[] }>(`/api/providers/${provider.id}/models${refresh ? '?refresh=true' : ''}`)
      .then(result => { if (requested.current === key) { setModels(result.models.map(model => model.id)); setState('idle'); } })
      .catch(() => { if (requested.current === key) { setModels(null); setState('failed'); } });
  }
  useEffect(() => { requested.current = ''; setModels(null); setState('idle'); }, [provider.id, provider.base_url]);
  useEffect(() => {
    if (!open) return;
    const close = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);

  const query = value.trim().toLowerCase();
  const matches = (models ?? []).filter(model => model.toLowerCase().includes(query));
  // An exact match means the choice is made; show the full list again for browsing.
  const shown = (matches.length === 1 && matches[0].toLowerCase() === query ? models ?? [] : matches).slice(0, 200);
  return <div className="dark-select model-input" ref={root}
    onKeyDown={event => { if (event.key === 'Escape' && open) { event.stopPropagation(); setOpen(false); } }}>
    <input className="config-input" value={value} placeholder={t('modelPlaceholder')} spellCheck={false} autoComplete="off"
      role="combobox" aria-expanded={open} aria-controls="model-suggestions" aria-label={t('model')}
      onFocus={() => { setOpen(true); load(); }} onChange={e => { onChange(e.target.value); setOpen(true); }} />
    {open && <div className="dark-menu" id="model-suggestions" role="listbox">
      {state === 'loading' ? <div className="dark-menu-note"><Loader2 size={12} className="spin" aria-hidden="true" />{t('modelsLoading')}</div>
        : state === 'failed' ? <div className="dark-menu-note">{t('modelsFailed')}</div>
        : !shown.length ? <div className="dark-menu-note">{t('modelsEmpty')}</div>
        : shown.map(model => <button key={model} type="button" role="option" aria-selected={model === value}
          className="dark-option mono" onClick={() => { onChange(model); setOpen(false); }}>
          <span className="dark-option-text"><span>{model}</span></span>{model === value && <Check size={14} aria-hidden="true" />}
        </button>)}
      {state !== 'loading' && <button type="button" className="dark-menu-refresh" aria-label={t('refreshModels')} title={t('refreshModels')}
        onClick={() => load(true)}><RotateCw size={12} aria-hidden="true" /></button>}
    </div>}
  </div>;
}

export function NewRunPanel({ form, onForm, providers, config, starting, onStart, onManage }: {
  form: RunForm; onForm: (changes: Partial<RunForm>) => void; providers: Provider[]; config: Config;
  starting: boolean; onStart: () => void; onManage: () => void;
}) {
  const { t } = useI18n();
  const [testState, setTestState] = useState<'idle' | 'testing' | 'ok' | 'fail'>('idle');
  const [testError, setTestError] = useState('');
  const [confirming, setConfirming] = useState(false);
  const testPending = useRef(false);
  const demo = form.providerId === DEMO;
  const provider = providers.find(item => item.id === form.providerId);
  const total = gridPoints(form.step);
  const count = Math.min(form.limit ?? total, total);
  const request = runRequest(form, provider);
  const extraText = form.extra ?? (provider && Object.keys(provider.extra_body).length ? JSON.stringify(provider.extra_body, null, 2) : '');
  const extraValid = parseObject(extraText) !== null;
  useEffect(() => { setTestState('idle'); setTestError(''); setConfirming(false); },
    [form.providerId, form.model, form.temperature, form.extra]);
  useEffect(() => { setConfirming(false); }, [form.step, form.limit]);

  async function runTest() {
    if (testPending.current || !request || demo) return;
    testPending.current = true;
    setTestState('testing'); setTestError('');
    try {
      // One real request through the model-test endpoint, with this run's prompt and parameters.
      const { provider_id, model, temperature, extra_body } = request as Record<string, unknown>;
      const created = await api<Run>('/api/model-tests', { method: 'POST', body: JSON.stringify({ provider_id, model, temperature, extra_body }) });
      const deadline = Date.now() + 70_000;
      while (Date.now() < deadline) {
        const snapshot = await api<Snapshot>(`/api/runs/${created.id}`);
        if (snapshot.run.state !== 'running' && snapshot.run.state !== 'pausing') {
          const point = snapshot.points[0];
          setTestState(point?.status === 'ok' ? 'ok' : 'fail');
          setTestError(point?.status === 'ok' ? '' : point?.answer ? `${point.error} · “${point.answer.slice(0, 80)}”` : point?.error ?? '');
          return;
        }
        await new Promise(resolve => window.setTimeout(resolve, 400));
      }
      setTestState('fail');
    } catch (e) { setTestState('fail'); setTestError((e as Error).message); }
    finally { testPending.current = false; }
  }

  const hint = demo ? undefined : !provider ? t('needProvider') : !MODEL_ID.test(form.model.trim()) ? t('needModel')
    : !extraValid ? t('invalidJson') : undefined;
  return <div className="config-panel" role="dialog" aria-label={t('newRun')}>
    <div className="config-field"><span className="config-label">{t('provider')}</span>
      <div className="config-model-row">
        <ProviderSelect providers={providers} value={form.providerId} onChange={id => onForm({ providerId: id, extra: null })} />
        <button type="button" className="test-button icon-button" aria-label={t('manageProviders')} title={t('manageProviders')}
          onClick={onManage}><Settings2 size={14} aria-hidden="true" /></button>
      </div></div>
    {!demo && provider && <div className="config-field"><span className="config-label">{t('model')}</span>
      <div className="config-model-row">
        <ModelInput provider={provider} value={form.model} onChange={model => onForm({ model })} />
        <button type="button" className={`test-button test-${testState}`} onClick={runTest}
          disabled={!request || testState === 'testing'} title={testState === 'testing' ? t('testing') : t('testHint')} aria-live="polite">
          {testState === 'testing' ? <Loader2 size={12} className="spin" aria-hidden="true" />
            : testState === 'ok' ? <><Check size={12} aria-hidden="true" />{t('testOk')}</>
            : testState === 'fail' ? <><X size={12} aria-hidden="true" />{t('testFail')}</> : t('test')}
        </button>
      </div>
      {testError && <span className="config-hint" data-error="true">{testError}</span>}
      {!provider.key_source && <span className="config-hint">{t('needKey')}</span>}
    </div>}
    <div className="config-grid">
      <div className="config-field"><span className="config-label">{t('grid')}</span>
        <div className="chip-row" role="group" aria-label={t('grid')}>
          {[...config.steps].sort((a, b) => b - a).map(step => <button key={step} type="button" className={`chip ${form.step === step ? 'selected' : ''}`}
            aria-pressed={form.step === step} title={`${number(gridPoints(step))}`}
            onClick={() => onForm({ step, limit: form.limit != null && form.limit >= gridPoints(step) ? null : form.limit })}>{step}°</button>)}
        </div></div>
      <div className="config-field"><span className="config-label">{t('points')}</span>
        <div className="chip-row" role="group" aria-label={t('points')}>
          <button type="button" className={`chip ${form.limit == null ? 'selected' : ''}`} aria-pressed={form.limit == null}
            onClick={() => onForm({ limit: null })}>{t('allPoints')}</button>
          {SAMPLES.filter(sample => sample < total).map(sample => <button key={sample} type="button"
            className={`chip ${form.limit === sample ? 'selected' : ''}`} aria-pressed={form.limit === sample}
            onClick={() => onForm({ limit: sample })}>{number(sample)}</button>)}
        </div></div>
    </div>
    <div className="config-field"><span className="config-label">{t('concurrency')}</span>
      <div className="chip-row" role="group" aria-label={t('concurrency')}>
        {[1, 2, 5, 10, 20, 50, 100].filter(n => n <= config.max_concurrency).map(n => <button key={n} type="button"
          className={`chip ${form.concurrency === n ? 'selected' : ''}`} aria-pressed={form.concurrency === n}
          onClick={() => onForm({ concurrency: n })}>{n}</button>)}
      </div></div>
    {!demo && provider && <>
      <button type="button" className="config-disclosure" aria-expanded={form.advanced} onClick={() => onForm({ advanced: !form.advanced })}>
        {t('advanced')}<ChevronDown size={13} aria-hidden="true" /></button>
      {form.advanced && <>
        <div className="config-grid">
          {provider.kind === 'openai' && <div className="config-field"><label className="config-label" htmlFor="run-temperature">{t('temperature')}</label>
            <input id="run-temperature" className="config-input" value={form.temperature} inputMode="decimal" placeholder={t('temperatureHint')}
              onChange={e => onForm({ temperature: e.target.value })} autoComplete="off" /></div>}
          <div className="config-field"><span className="config-label">{t('autoRetries')}</span>
            <div className="chip-row" role="group" aria-label={t('autoRetries')}>
              {Array.from({ length: config.max_auto_retries + 1 }, (_, n) => <button key={n} type="button"
                className={`chip ${form.retries === n ? 'selected' : ''}`} aria-pressed={form.retries === n}
                onClick={() => onForm({ retries: n })}>{n}</button>)}
            </div></div>
        </div>
        {provider.kind === 'openai' && <div className="config-field"><label className="config-label" htmlFor="run-extra">{t('extraParams')}</label>
          <textarea id="run-extra" className="config-input config-json" rows={3} spellCheck={false} value={extraText}
            aria-invalid={!extraValid} onChange={e => onForm({ extra: e.target.value })} placeholder={'{"reasoning_effort": "low"}'} />
          <span className="config-hint" data-error={!extraValid}>{extraValid ? t('extraParamsHint') : t('invalidJson')}</span></div>}
      </>}
    </>}
    {confirming && !demo ? <div className="config-confirm" role="alertdialog" aria-label={t('confirmStart')}>
      <p>{t('confirmText', { count: number(count), provider: provider?.name ?? '' })}</p>
      <div className="config-confirm-actions">
        <button type="button" className="config-cancel" onClick={() => setConfirming(false)}>{t('cancel')}</button>
        <button type="button" className="config-confirm-start" disabled={starting} onClick={onStart}>
          {starting ? <Loader2 size={14} className="spin" aria-hidden="true" /> : t('confirmStart')}</button>
      </div>
    </div>
      : <button type="button" className="config-start" disabled={!request || starting} title={hint}
        onClick={() => demo ? onStart() : setConfirming(true)}>
        {starting ? <Loader2 size={14} className="spin" aria-hidden="true" /> : <>{demo ? t('startDemo') : t('start')}
          <span className="config-start-count">{number(count)}</span></>}</button>}
  </div>;
}
