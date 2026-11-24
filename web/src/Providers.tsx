import { useState } from 'react';
import { ArrowLeft, KeyRound, Loader2, Pencil, Plus, Trash2 } from 'lucide-react';
import { useI18n } from './i18n';
import { api } from './types';
import type { Kind, Preset, Provider } from './types';

/** A short, honest description of where a provider's key comes from. */
export function keyStatus(provider: Provider, t: ReturnType<typeof useI18n>['t']) {
  if (provider.key_source === 'stored') return provider.key_hint ? t('keyStored', { hint: provider.key_hint }) : t('keyStoredShort');
  if (provider.key_source === 'env') return t('keyFromEnv', { env: provider.key_env });
  return t('keyNone');
}

function parseObject(text: string): Record<string, unknown> | null {
  if (!text.trim()) return {};
  try {
    const value = JSON.parse(text);
    return value && typeof value === 'object' && !Array.isArray(value) ? value : null;
  } catch { return null; }
}

const pretty = (value: Record<string, unknown>) => Object.keys(value).length ? JSON.stringify(value, null, 2) : '';

function ProviderForm({ presets, editing, onSaved, onCancel }: {
  presets: Preset[]; editing: Provider | null; onSaved: (provider: Provider) => void; onCancel: () => void;
}) {
  const { t } = useI18n();
  const [preset, setPreset] = useState<string | null>(null);
  const [name, setName] = useState(editing?.name ?? '');
  const [kind, setKind] = useState<Kind>(editing?.kind ?? 'openai');
  const [baseUrl, setBaseUrl] = useState(editing?.base_url ?? '');
  const [apiKey, setApiKey] = useState('');
  const [clearKey, setClearKey] = useState(false);
  const [keyEnv, setKeyEnv] = useState(editing?.key_env ?? '');
  const [extra, setExtra] = useState(pretty(editing?.extra_body ?? {}));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const extraBody = parseObject(extra);

  function applyPreset(choice: Preset | null) {
    setPreset(choice?.id ?? 'custom');
    setName(choice?.name ?? ''); setKind(choice?.kind ?? 'openai'); setBaseUrl(choice?.base_url ?? '');
    setKeyEnv(choice?.key_env ?? ''); setExtra(pretty(choice?.extra_body ?? {}));
  }

  async function save() {
    if (saving || !extraBody) return;
    setSaving(true); setError('');
    try {
      const body: Record<string, unknown> = { name: name.trim(), kind, base_url: baseUrl.trim(), key_env: keyEnv.trim(), extra_body: extraBody };
      if (apiKey.trim()) body.api_key = apiKey.trim();
      else if (clearKey) body.api_key = '';
      onSaved(await api<Provider>(editing ? `/api/providers/${editing.id}` : '/api/providers',
        { method: editing ? 'PATCH' : 'POST', body: JSON.stringify(body) }));
    } catch (e) { setError((e as Error).message); }
    finally { setSaving(false); }
  }

  return <form className="provider-form" onSubmit={event => { event.preventDefault(); save(); }}>
    {!editing && <div className="config-field"><span className="config-label">{t('preset')}</span>
      <div className="chip-row preset-row" role="group" aria-label={t('preset')}>
        {presets.map(choice => <button key={choice.id} type="button" className={`chip ${preset === choice.id ? 'selected' : ''}`}
          aria-pressed={preset === choice.id} onClick={() => applyPreset(choice)}>{choice.name}</button>)}
        <button type="button" className={`chip ${preset === 'custom' ? 'selected' : ''}`} aria-pressed={preset === 'custom'}
          onClick={() => applyPreset(null)}>{t('custom')}</button>
      </div></div>}
    <div className="config-field"><label className="config-label" htmlFor="provider-name">{t('name')}</label>
      <input id="provider-name" className="config-input" value={name} maxLength={60} required
        onChange={e => setName(e.target.value)} autoComplete="off" /></div>
    <div className="config-field"><span className="config-label">{t('apiType')}</span>
      <div className="provider-switch" role="group" aria-label={t('apiType')}>
        {(['openai', 'systemone'] as const).map(value => <button key={value} type="button" className={kind === value ? 'selected' : ''}
          aria-pressed={kind === value} onClick={() => setKind(value)}>{t(value === 'openai' ? 'kindOpenai' : 'kindSystemone')}</button>)}
      </div></div>
    <div className="config-field"><label className="config-label" htmlFor="provider-url">{t('baseUrl')}</label>
      <input id="provider-url" className="config-input" value={baseUrl} required type="url"
        onChange={e => setBaseUrl(e.target.value)} placeholder="https://api.example.com/v1" spellCheck={false} autoComplete="off" /></div>
    <div className="config-field"><label className="config-label" htmlFor="provider-key">{t('apiKey')}</label>
      <input id="provider-key" className="config-input" value={apiKey} type="password" disabled={clearKey}
        onChange={e => setApiKey(e.target.value)} autoComplete="off" spellCheck={false}
        placeholder={editing?.key_source === 'stored' ? t('apiKeyKeep') : t('apiKeyOptional')} />
      {editing?.key_source === 'stored' && <label className="config-check">
        <input type="checkbox" checked={clearKey} onChange={e => { setClearKey(e.target.checked); setApiKey(''); }} />{t('clearKey')}</label>}
    </div>
    <div className="config-field"><label className="config-label" htmlFor="provider-env">{t('keyEnv')}</label>
      <input id="provider-env" className="config-input" value={keyEnv} onChange={e => setKeyEnv(e.target.value)}
        placeholder="PROVIDER_API_KEY" spellCheck={false} autoComplete="off" /></div>
    {kind === 'openai' && <div className="config-field"><label className="config-label" htmlFor="provider-extra">{t('defaultParams')}</label>
      <textarea id="provider-extra" className="config-input config-json" value={extra} rows={3} spellCheck={false}
        aria-invalid={!extraBody} onChange={e => setExtra(e.target.value)} placeholder={'{"enable_thinking": false}'} />
      <span className="config-hint" data-error={!extraBody}>{extraBody ? t('extraParamsHint') : t('invalidJson')}</span></div>}
    <p className="config-notice"><KeyRound size={12} aria-hidden="true" />{t('keyNotice')}</p>
    {error && <p className="config-error" role="alert">{error}</p>}
    <div className="config-confirm-actions">
      <button type="button" className="config-cancel" onClick={onCancel}>{t('cancel')}</button>
      <button type="submit" className="config-confirm-start" disabled={saving || !extraBody || !name.trim() || !baseUrl.trim()}>
        {saving ? <Loader2 size={14} className="spin" aria-label={t('saving')} /> : t('save')}</button>
    </div>
  </form>;
}

export function ProviderManager({ providers, presets, startAdding, onChange, onBack }: {
  providers: Provider[]; presets: Preset[]; startAdding: boolean;
  onChange: (providers: Provider[], selected?: string) => void; onBack: () => void;
}) {
  const { t } = useI18n();
  const [editing, setEditing] = useState<Provider | 'new' | null>(startAdding ? 'new' : null);
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [error, setError] = useState('');

  async function remove(provider: Provider) {
    try {
      await api(`/api/providers/${provider.id}`, { method: 'DELETE' });
      onChange(providers.filter(item => item.id !== provider.id));
    } catch (e) { setError((e as Error).message); }
    finally { setConfirmId(null); }
  }

  return <div className="config-panel" role="dialog" aria-label={t('providers')}>
    <div className="panel-head">
      <button type="button" className="panel-back" aria-label={t('back')} title={t('back')}
        onClick={() => editing && !startAdding ? setEditing(null) : onBack()}><ArrowLeft size={16} aria-hidden="true" /></button>
      <span>{editing === 'new' ? t('addProvider') : editing ? t('editProvider') : t('providers')}</span>
    </div>
    {editing ? <ProviderForm key={editing === 'new' ? 'new' : editing.id} presets={presets}
      editing={editing === 'new' ? null : editing} onCancel={() => startAdding ? onBack() : setEditing(null)}
      onSaved={saved => {
        onChange(providers.some(item => item.id === saved.id)
          ? providers.map(item => item.id === saved.id ? saved : item) : [...providers, saved], saved.id);
        if (startAdding || editing === 'new') onBack(); else setEditing(null);
      }} />
      : <>
        <div className="provider-list">
          {providers.map(provider => <div key={provider.id} className="provider-item">
            <div className="provider-item-text">
              <span className="history-model">{provider.name}</span>
              <span className="history-meta">{provider.base_url}</span>
              <span className="history-meta" data-missing={!provider.key_source}>{keyStatus(provider, t)}</span>
            </div>
            {confirmId === provider.id ? <span className="history-confirm" role="group" aria-label={t('confirmDeleteGroup')}>
              <button type="button" className="history-confirm-delete" onClick={() => remove(provider)}>{t('confirmDelete')}</button>
              <button type="button" className="history-confirm-cancel" onClick={() => setConfirmId(null)}>{t('cancel')}</button>
            </span> : <span className="provider-item-actions">
              <button type="button" aria-label={t('edit', { name: provider.name })} title={t('edit', { name: provider.name })}
                onClick={() => setEditing(provider)}><Pencil size={13} aria-hidden="true" /></button>
              <button type="button" aria-label={t('remove', { name: provider.name })} title={t('remove', { name: provider.name })}
                onClick={() => setConfirmId(provider.id)}><Trash2 size={13} aria-hidden="true" /></button>
            </span>}
          </div>)}
          {!providers.length && <div className="model-menu-empty">{t('noProviders')}</div>}
        </div>
        {error && <p className="config-error" role="alert">{error}</p>}
        <button type="button" className="config-start" onClick={() => setEditing('new')}>
          <Plus size={15} aria-hidden="true" />{t('addProvider')}</button>
      </>}
  </div>;
}
