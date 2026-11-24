import { gridPoints } from './types';
import type { Run } from './types';

export const gridPointCount = (run: Run) => gridPoints(run.step);
export const isFullGrid = (run: Run) => run.state === 'completed'
  && run.total === gridPointCount(run) && run.processed === run.total;
export const isEvaluation = (run: Run) => run.config.purpose !== 'model_test';

// Keep the finest completed full grid per provider/model; otherwise show the latest sample.
export function completedModels(runs: Run[]): Run[] {
  const choices = new Map<string, Run>();
  for (const run of runs) {
    if (!isEvaluation(run) || run.state !== 'completed' || run.processed !== run.total) continue;
    const key = run.mode === 'demo' ? 'demo'
      : `${run.config.provider.id}:${run.config.provider.base_url}:${run.config.model}`;
    const previous = choices.get(key);
    const coverage = isFullGrid(run) ? gridPointCount(run) : 0;
    const previousCoverage = previous && isFullGrid(previous) ? gridPointCount(previous) : 0;
    if (!previous || coverage > previousCoverage
      || (coverage === previousCoverage && run.created > previous.created)) choices.set(key, run);
  }
  return [...choices.values()].sort((a, b) => b.created - a.created);
}
