import { useSyncExternalStore } from 'react';

const en = {
  simulation: 'Simulation',
  land: 'Land', water: 'Water',
  // Views
  viewComparison: 'Compare', viewPrediction: 'Prediction', viewTruth: 'Ground truth', viewErrors: 'Errors', viewDiff: 'Difference',
  // Run states
  stateRunning: 'Running', statePausing: 'Saving', statePaused: 'Paused', stateCompleted: 'Completed', stateNeedsAttention: 'Needs attention',
  // Header
  home: 'Earthdots home', chooseModel: 'Choose a model', chooseCompared: 'Choose models to compare',
  compare: 'Compare models', exitCompare: 'Exit comparison', history: 'Run history', newRun: 'New run',
  modelsCount: '{count} models', completedModels: 'Models with completed runs',
  noCompleted: 'No completed runs yet', noRuns: 'No runs yet',
  tested: '{done} of {total} points tested',
  // History
  deleteRun: 'Delete the {name} run', deleteHint: 'Delete this run', pauseFirstHint: 'Pause the current run first',
  confirmDelete: 'Delete', confirmDeleteGroup: 'Confirm deletion', cancel: 'Cancel', cancelDelete: 'Cancel deletion',
  // Map
  mapPrediction: 'Live prediction map', mapTruth: 'Ground-truth land and water map', mapErrors: 'Prediction error map', mapDiff: 'Prediction difference map',
  mapPoints: '{label}, {count} points recorded', idleGlobe: 'Dotted globe waiting for a first run',
  pointRetryWait: 'Waiting to retry', pointInFlight: 'In flight', pointFailed: 'Failed', pointPending: 'Not tested',
  mapRegion: 'Evaluation maps', predictionRegion: 'Prediction map', truthRegion: 'Ground-truth map', diffRegion: 'Difference map',
  // Footer
  accuracy: 'Accuracy {value}', noAccuracy: 'No accuracy yet',
  accuracyDetail: 'Share of valid answers that match the ground truth\nBalanced accuracy {balanced} · Area-weighted {area}\nLand recall {land} · Water recall {water}',
  pause: 'Pause', resume: 'Resume', retryFailed: 'Retry {count} failed points',
  replay: 'Replay', replayHint: 'Replay the run in request order', playReplay: 'Play replay', pauseReplay: 'Pause replay',
  replayProgress: 'Replay progress', exitReplay: 'Exit replay',
  exportPng: 'Export PNG', exportPngHint: 'Export this view as a PNG', exportJsonl: 'Export JSONL', exportJsonlHint: 'Download every request and response as JSONL',
  exportComparison: 'Export the comparison as a PNG',
  // Metrics
  stats: 'Run statistics', statsRegion: 'Usage and speed',
  processed: '{done} of {total} points processed', processedHint: 'Points processed',
  speed: 'Speed {value} points per second', perSecond: 'pts/s',
  speedRecent: 'Speed over the last 10 seconds', speedPaused: 'Run paused', speedAverage: 'Average speed of this run',
  elapsed: 'Total time', eta: 'Estimated time remaining',
  tokens: '{count} tokens recorded for this run', tokensUnknown: '; some requests did not report usage',
  // Comparison
  comparisonRegion: 'Model prediction comparison', predictionOf: '{name} prediction map', loadingMap: 'Loading prediction map',
  reload: 'Reload {name}', pickModels: 'Pick models to compare from the top right',
  // Request details
  request: 'Request #{id}', closeDetails: 'Close request details', loadingDetails: 'Loading request details',
  attempt: 'Attempt {n}', waiting: 'Waiting for the response', requestBody: 'Request', responseBody: 'Response',
  // New run
  provider: 'Provider', manageProviders: 'Manage providers', simulationHint: 'No API key · no tokens',
  model: 'Model', modelPlaceholder: 'model-id', test: 'Test', testOk: 'Passed', testFail: 'Failed',
  testHint: 'Send one real request to check this model', testing: 'Checking the model',
  modelsLoading: 'Loading models…', modelsFailed: 'Could not list models. Enter a model ID instead.',
  modelsEmpty: 'No matching models. Any model ID can be entered.', refreshModels: 'Refresh the model list',
  grid: 'Grid', points: 'Points', allPoints: 'All', concurrency: 'Concurrency',
  advanced: 'Advanced', temperature: 'Temperature', temperatureHint: 'Leave empty to omit',
  autoRetries: 'Auto retries', extraParams: 'Extra request parameters (JSON)',
  extraParamsHint: 'Merged into every request, for example to switch thinking off',
  invalidJson: 'Extra parameters must be a JSON object',
  start: 'Start run', startDemo: 'Start simulation', confirmStart: 'Start',
  confirmText: 'This sends {count} real requests to {provider} and spends tokens. Actual usage is whatever the provider reports.',
  needProvider: 'Add a provider first', needModel: 'Enter a valid model ID', needKey: 'No API key set for this provider',
  // Providers
  providers: 'Providers', addProvider: 'Add provider', editProvider: 'Edit provider', back: 'Back',
  noProviders: 'No providers yet. Add one to evaluate a real model.',
  preset: 'Preset', custom: 'Custom', name: 'Name', apiType: 'API type',
  kindOpenai: 'OpenAI-compatible', kindSystemone: 'TypeSafe System One',
  baseUrl: 'Base URL', apiKey: 'API key', apiKeyKeep: 'Leave empty to keep the saved key',
  apiKeyOptional: 'Optional for local servers', keyEnv: 'Or read the key from this environment variable',
  keyStored: 'Key saved ····{hint}', keyStoredShort: 'Key saved', keyFromEnv: 'Key from ${env}', keyNone: 'No key',
  clearKey: 'Remove saved key', defaultParams: 'Default extra request parameters (JSON)',
  save: 'Save', saving: 'Saving', edit: 'Edit {name}', remove: 'Remove {name}',
  keyNotice: 'Keys are stored in the local database on this computer and are only sent to the provider.',
  // Welcome
  welcomeTitle: 'How does a blind model see the Earth?',
  welcomeText: 'Earthdots asks a language model one question per coordinate — land or water? — and draws the map from its answers.',
  welcomeDemo: 'Run the simulation', welcomeProvider: 'Add a provider',
  // Misc
  language: 'Language', dismiss: 'Dismiss', reconnecting: 'Connection lost. Reconnecting…',
  requestFailed: 'Request failed', exportFailed: 'Image export failed', drawFailed: 'Could not draw the map',
  // Backend error codes
  'error.busy': 'Another run is in progress. Pause it first.',
  'error.pause_first': 'Pause the current run first.',
  'error.not_found': 'Record not found.',
  'error.not_resumable': 'This run cannot be resumed.',
  'error.nothing_to_retry': 'There are no failed points to retry.',
  'error.provider_missing': 'This provider has been removed. Runs that used it can no longer be resumed or retried; their results are still here.',
  'error.provider_required': 'Choose a provider first.',
  'error.model_required': 'Enter a model ID first.',
  'error.limit_exceeds_grid': 'This grid has only {total} points.',
  'error.live_limit': 'EARTHDOTS_LIVE_POINT_LIMIT allows at most {limit} real requests per run.',
  'error.catalog_failed': 'The provider refused the model list request (HTTP {http_status}).',
  'error.catalog_malformed': 'The provider returned a model list in an unexpected format.',
  'error.catalog_unreachable': 'Could not reach the provider’s model list.',
  'error.cross_site': 'Cross-site request rejected.',
};

export type Key = keyof typeof en;

const zh: Record<Key, string> = {
  simulation: '模拟',
  land: '陆地', water: '水域',
  viewComparison: '对比', viewPrediction: '预测', viewTruth: '真值', viewErrors: '误差', viewDiff: '差异',
  stateRunning: '运行中', statePausing: '保存中', statePaused: '已暂停', stateCompleted: '已完成', stateNeedsAttention: '有异常待处理',
  home: 'Earthdots 首页', chooseModel: '选择模型', chooseCompared: '选择对比模型',
  compare: '模型对比', exitCompare: '退出模型对比', history: '历史评测', newRun: '新建评测',
  modelsCount: '{count} 个模型', completedModels: '已完成评测的模型',
  noCompleted: '暂无已完成的评测', noRuns: '暂无评测记录',
  tested: '已测 {done} / {total} 个坐标点',
  deleteRun: '删除 {name} 的评测', deleteHint: '删除该评测', pauseFirstHint: '请先暂停当前任务',
  confirmDelete: '确认删除', confirmDeleteGroup: '确认删除', cancel: '取消', cancelDelete: '取消删除',
  mapPrediction: '实时预测地图', mapTruth: '真实陆水地图', mapErrors: '预测误差地图', mapDiff: '预测差异地图',
  mapPoints: '{label}，已记录 {count} 个点', idleGlobe: '等待首次评测的点阵地球',
  pointRetryWait: '等待重试', pointInFlight: '请求中', pointFailed: '异常', pointPending: '待测',
  mapRegion: '评测地图', predictionRegion: '预测地图', truthRegion: '真值地图', diffRegion: '差异地图',
  accuracy: '准确率 {value}', noAccuracy: '暂无准确率',
  accuracyDetail: '有效回答中与真值一致的比例\n平衡准确率 {balanced} · 面积加权 {area}\n陆地召回率 {land} · 水域召回率 {water}',
  pause: '暂停任务', resume: '继续任务', retryFailed: '补跑 {count} 个异常点',
  replay: '回放评测', replayHint: '按请求顺序回放评测过程', playReplay: '播放回放', pauseReplay: '暂停回放',
  replayProgress: '回放进度', exitReplay: '退出回放',
  exportPng: '导出 PNG', exportPngHint: '导出当前页面为 PNG', exportJsonl: '导出 JSONL', exportJsonlHint: '下载全部请求与回复（JSONL）',
  exportComparison: '导出模型对比 PNG',
  stats: '评测统计', statsRegion: '评测用量与速度',
  processed: '已处理 {done} / {total} 个坐标点', processedHint: '已处理坐标点数',
  speed: '速度 {value} 点每秒', perSecond: '点/s',
  speedRecent: '最近 10 秒的处理速度', speedPaused: '任务已暂停', speedAverage: '本轮平均速度',
  elapsed: '本轮总耗时', eta: '预计剩余时间',
  tokens: '本轮已记录 {count} Tokens', tokensUnknown: '，另有请求用量未知',
  comparisonRegion: '多模型预测对比', predictionOf: '{name} 预测图', loadingMap: '加载预测图',
  reload: '重新加载 {name}', pickModels: '从右上角选择要对比的模型',
  request: '请求 #{id}', closeDetails: '关闭请求详情', loadingDetails: '加载请求详情',
  attempt: '第 {n} 次请求', waiting: '等待响应', requestBody: '请求', responseBody: '回复',
  provider: 'Provider', manageProviders: '管理 Provider', simulationHint: '无需 API Key · 不消耗 Token',
  model: '模型', modelPlaceholder: 'model-id', test: '测试', testOk: '通过', testFail: '失败',
  testHint: '发送一次真实请求验证模型', testing: '正在验证模型',
  modelsLoading: '正在获取模型列表…', modelsFailed: '模型列表获取失败，可直接输入模型 ID。',
  modelsEmpty: '没有匹配的模型，可直接输入任意模型 ID。', refreshModels: '刷新模型列表',
  grid: '网格间距', points: '采样点数', allPoints: '全部', concurrency: '并发',
  advanced: '高级设置', temperature: '温度', temperatureHint: '留空则不发送',
  autoRetries: '自动重试', extraParams: '附加请求参数（JSON）',
  extraParamsHint: '合并进每个请求，例如用于关闭思考',
  invalidJson: '附加参数须为 JSON 对象',
  start: '开始评测', startDemo: '开始模拟', confirmStart: '确认开始',
  confirmText: '将向 {provider} 发送 {count} 个真实请求并消耗 Token，实际用量以服务商返回为准。',
  needProvider: '请先添加 Provider', needModel: '请输入有效的模型 ID', needKey: '该 Provider 尚未设置 API Key',
  providers: 'Provider 管理', addProvider: '添加 Provider', editProvider: '编辑 Provider', back: '返回',
  noProviders: '还没有 Provider，添加后即可评测真实模型。',
  preset: '预设', custom: '自定义', name: '名称', apiType: '接口类型',
  kindOpenai: 'OpenAI 兼容', kindSystemone: 'TypeSafe System One',
  baseUrl: 'Base URL', apiKey: 'API Key', apiKeyKeep: '留空则保留已保存的 Key',
  apiKeyOptional: '本地服务可留空', keyEnv: '或从此环境变量读取 Key',
  keyStored: '已保存 Key ····{hint}', keyStoredShort: '已保存 Key', keyFromEnv: 'Key 来自 ${env}', keyNone: '未设置 Key',
  clearKey: '移除已保存的 Key', defaultParams: '默认附加请求参数（JSON）',
  save: '保存', saving: '保存中', edit: '编辑 {name}', remove: '移除 {name}',
  keyNotice: 'Key 保存在本机的本地数据库中，只会发送给对应的服务商。',
  welcomeTitle: '看不见地球的模型，会如何描绘它？',
  welcomeText: 'Earthdots 对每个坐标只问模型一个问题：陆地还是水域？再用它的回答画出一张地图。',
  welcomeDemo: '运行模拟演示', welcomeProvider: '添加 Provider',
  language: '语言', dismiss: '关闭提示', reconnecting: '连接中断，正在重连…',
  requestFailed: '请求失败', exportFailed: '图片导出失败', drawFailed: '无法绘制地图',
  'error.busy': '已有任务正在运行，请先暂停。',
  'error.pause_first': '请先暂停当前任务。',
  'error.not_found': '记录不存在。',
  'error.not_resumable': '此任务无法继续。',
  'error.nothing_to_retry': '没有需要补跑的异常点。',
  'error.provider_missing': '该 Provider 已被移除。使用它的评测无法再继续或补跑，已有结果仍可查看和导出。',
  'error.provider_required': '请先选择 Provider。',
  'error.model_required': '请先输入模型 ID。',
  'error.limit_exceeds_grid': '该网格只有 {total} 个点。',
  'error.live_limit': 'EARTHDOTS_LIVE_POINT_LIMIT 限制每轮最多 {limit} 个真实请求。',
  'error.catalog_failed': '服务商拒绝了模型列表请求（HTTP {http_status}）。',
  'error.catalog_malformed': '服务商返回的模型列表格式异常。',
  'error.catalog_unreachable': '无法连接服务商的模型列表。',
  'error.cross_site': '跨站请求已拒绝。',
};

export type Lang = 'en' | 'zh';
const dictionaries: Record<Lang, Record<Key, string>> = { en, zh };
const STORAGE_KEY = 'earthdots.lang';

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(STORAGE_KEY);
    if (saved === 'en' || saved === 'zh') return saved;
  } catch { /* Storage can be unavailable in private browsing. */ }
  return navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en';
}

let lang: Lang = initialLang();
const listeners = new Set<() => void>();
document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';

export function setLang(next: Lang) {
  lang = next;
  document.documentElement.lang = next === 'zh' ? 'zh-CN' : 'en';
  try { localStorage.setItem(STORAGE_KEY, next); } catch { /* Preference is kept for this page only. */ }
  listeners.forEach(listener => listener());
}

export function hasKey(key: string): key is Key { return key in en; }

export function t(key: Key, params?: Record<string, string | number>) {
  return dictionaries[lang][key].replace(/\{(\w+)\}/g, (match, name) => String(params?.[name] ?? match));
}

/** Re-renders the calling component when the language changes. */
export function useI18n() {
  const current = useSyncExternalStore(
    listener => { listeners.add(listener); return () => { listeners.delete(listener); }; }, () => lang);
  return { t, lang: current, setLang };
}
