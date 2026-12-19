import { useEffect, useState } from 'react';
import { Activity, RefreshCw } from 'lucide-react';
import { API_BASE, api } from '../api/client';
import { StatusPill } from '../components/RiskBadge';
import type { ModelsMetricsResponse, MonitoringSummaryResponse } from '../types/api';

interface MonitoringProps {
  monitoring: MonitoringSummaryResponse | null;
  onRefresh: () => Promise<void>;
}

function fmtNum(val: unknown, pct = false): string {
  if (typeof val !== 'number' || Number.isNaN(val)) return '—';
  return pct ? `${(val * 100).toFixed(2)}%` : val.toFixed(4);
}

export function Monitoring({ monitoring, onRefresh }: MonitoringProps) {
  const [metrics, setMetrics] = useState<ModelsMetricsResponse | null>(null);
  const [simLoading, setSimLoading] = useState(false);

  useEffect(() => {
    api.modelsMetrics().then(setMetrics).catch(() => {});
  }, []);

  const triggerShift = async (shift: 'long_urls_with_symbols' | 'short_urgent_messages' | 'reset') => {
    setSimLoading(true);
    try {
      await api.simulateDrift(shift);
      await onRefresh();
    } finally {
      setSimLoading(false);
    }
  };

  const urlCat = (metrics?.url_catboost ?? null) as Record<string, any> | null;
  const urlXgb = (metrics?.url_xgboost ?? null) as Record<string, any> | null;
  const msgBert = (metrics?.message_distilbert ?? null) as Record<string, any> | null;
  const msgTfidf = (metrics?.message_tfidf ?? null) as Record<string, any> | null;
  const epochHistory = (msgBert?.epoch_history ?? []) as Array<Record<string, number>>;

  return (
    <div className="space-y-6">
      {/* Service status & drift summary */}
      <section className="pg-panel p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
              <Activity className="h-5 w-5" strokeWidth={1.7} />
              Monitoring &amp; Model Registry
            </h1>
            <p className="mt-1 text-[14px] text-pg-muted">
              Tracks feature-distribution drift separately from measured performance. Drift alerts request human review — automatic retraining is disabled.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onRefresh()}
            className="inline-flex h-9 items-center gap-1.5 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium hover:bg-pg-subtle"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>

        {monitoring && (
          <div className="mt-5 space-y-5">
            {/* Services row */}
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {Object.entries(monitoring.services).map(([name, status]) => (
                <div key={name} className="rounded-row border border-pg-border bg-pg-card p-3.5">
                  <p className="text-[12px] capitalize text-pg-muted">{name.replace('_', ' ')}</p>
                  <div className="mt-1.5">
                    <StatusPill status={status} />
                  </div>
                </div>
              ))}
            </div>

            {/* Drift status banner */}
            <div className="rounded-row border border-pg-border bg-pg-subtle p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-[14px] font-semibold text-pg-text">
                    Data Drift Status:{' '}
                    <span className="capitalize">{monitoring.drift.status.replace(/_/g, ' ')}</span>
                  </p>
                  <p className="mt-0.5 text-[12.5px] text-pg-muted">
                    Reference date: {monitoring.drift.reference_date ?? '—'} · Current: {monitoring.drift.current_date} ·
                    URL samples: {monitoring.drift.url_sample_count} · Message samples: {monitoring.drift.message_sample_count}
                  </p>
                  <p className="mt-1 text-[12.5px] text-pg-body">{monitoring.drift.performance_note}</p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <span className="rounded-full border border-pg-border bg-white px-2.5 py-1 text-[11.5px] text-pg-muted">
                    Labels available: {monitoring.drift.labels_available ? 'Yes' : 'No'}
                  </span>
                  <span className="rounded-full border border-pg-border bg-white px-2.5 py-1 text-[11.5px] text-pg-muted">
                    Auto-retrain: Off
                  </span>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap gap-2 border-t border-pg-divider pt-3">
                <button
                  type="button"
                  disabled={simLoading}
                  onClick={() => triggerShift('long_urls_with_symbols')}
                  className="h-8 rounded-md border border-pg-border bg-white px-3 text-[12px] font-medium hover:bg-pg-card disabled:opacity-50"
                >
                  Test controlled URL shift
                </button>
                <button
                  type="button"
                  disabled={simLoading}
                  onClick={() => triggerShift('short_urgent_messages')}
                  className="h-8 rounded-md border border-pg-border bg-white px-3 text-[12px] font-medium hover:bg-pg-card disabled:opacity-50"
                >
                  Test controlled message shift
                </button>
                {monitoring.drift.includes_simulated_shift && (
                  <button
                    type="button"
                    disabled={simLoading}
                    onClick={() => triggerShift('reset')}
                    className="h-8 rounded-md border border-pg-high px-3 text-[12px] font-medium text-pg-high hover:bg-pg-high-bg disabled:opacity-50"
                  >
                    Clear simulated samples
                  </button>
                )}
              </div>
            </div>

            {/* Drift feature table */}
            <div className="overflow-x-auto">
              <table className="w-full min-w-[600px] border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-pg-divider text-pg-muted">
                    <th className="py-2 pr-3 font-medium">Modality</th>
                    <th className="py-2 px-3 font-medium">Feature</th>
                    <th className="py-2 px-3 font-medium">Samples</th>
                    <th className="py-2 px-3 font-medium">Ref Mean</th>
                    <th className="py-2 px-3 font-medium">Current Mean</th>
                    <th className="py-2 px-3 font-medium">PSI</th>
                    <th className="py-2 pl-3 font-medium">Drift Flag</th>
                  </tr>
                </thead>
                <tbody>
                  {monitoring.drift.feature_groups.map((fg) => (
                    <tr key={`${fg.modality}-${fg.feature}`} className="border-b border-pg-divider last:border-b-0">
                      <td className="py-2.5 pr-3 capitalize text-pg-muted">{fg.modality}</td>
                      <td className="py-2.5 px-3 font-medium text-pg-text">{fg.feature}</td>
                      <td className="py-2.5 px-3 tabular-nums text-pg-muted">{fg.sample_count}</td>
                      <td className="py-2.5 px-3 tabular-nums text-pg-muted">{fg.reference_mean ?? '—'}</td>
                      <td className="py-2.5 px-3 tabular-nums text-pg-text">{fg.current_mean ?? '—'}</td>
                      <td className="py-2.5 px-3 tabular-nums font-semibold text-pg-text">{fg.psi !== null ? fg.psi.toFixed(4) : '—'}</td>
                      <td className="py-2.5 pl-3">
                        <span
                          className={`inline-flex rounded-full px-2.5 py-0.5 text-[11px] font-medium capitalize ${
                            fg.status === 'significant_drift'
                              ? 'bg-pg-high-bg text-pg-high'
                              : fg.status === 'moderate_drift' || fg.status === 'mild_shift'
                                ? 'bg-pg-medium-bg text-pg-medium'
                                : fg.status === 'stable'
                                  ? 'bg-pg-low-bg text-pg-low'
                                  : 'bg-pg-subtle text-pg-muted'
                          }`}
                        >
                          {fg.status.replace(/_/g, ' ')}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      {/* Measured Model Evaluation & Comparison */}
      <section className="pg-panel p-6 sm:p-8 space-y-6">
        <div>
          <h2 className="text-[20px] font-semibold text-pg-text">Measured Model Evaluation</h2>
          <p className="mt-1 text-[13.5px] text-pg-muted">
            Held-out test metrics measured directly after training on domain-grouped / deduplicated splits.
          </p>
        </div>

        {/* Comparison table */}
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] border-collapse text-left text-[13px]">
            <thead>
              <tr className="border-b border-pg-divider text-pg-muted">
                <th className="py-2 pr-3 font-medium">Model</th>
                <th className="py-2 px-3 font-medium">Task</th>
                <th className="py-2 px-3 font-medium">Precision</th>
                <th className="py-2 px-3 font-medium">Recall</th>
                <th className="py-2 px-3 font-medium">F1</th>
                <th className="py-2 px-3 font-medium">ROC-AUC</th>
                <th className="py-2 px-3 font-medium">PR-AUC</th>
                <th className="py-2 pl-3 font-medium">Brier</th>
              </tr>
            </thead>
            <tbody>
              {urlCat && (
                <tr className="border-b border-pg-divider">
                  <td className="py-2.5 pr-3 font-semibold text-pg-text">CatBoost (active)</td>
                  <td className="py-2.5 px-3 text-pg-muted">URL classification</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlCat.test_metrics?.precision, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlCat.test_metrics?.recall, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums font-semibold">{fmtNum(urlCat.test_metrics?.f1, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlCat.test_metrics?.roc_auc)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlCat.test_metrics?.pr_auc)}</td>
                  <td className="py-2.5 pl-3 tabular-nums">{fmtNum(urlCat.test_metrics?.brier_score)}</td>
                </tr>
              )}
              {urlXgb && (
                <tr className="border-b border-pg-divider">
                  <td className="py-2.5 pr-3 text-pg-body">XGBoost (alt baseline)</td>
                  <td className="py-2.5 px-3 text-pg-muted">URL classification</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.precision, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.recall, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.f1, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.roc_auc)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.pr_auc)}</td>
                  <td className="py-2.5 pl-3 tabular-nums">{fmtNum(urlXgb.test_metrics?.brier_score)}</td>
                </tr>
              )}
              {msgBert && (
                <tr className="border-b border-pg-divider">
                  <td className="py-2.5 pr-3 font-semibold text-pg-text">DistilBERT ({msgBert.epochs_trained} ep, active)</td>
                  <td className="py-2.5 px-3 text-pg-muted">Message analysis</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgBert.test_metrics?.precision, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgBert.test_metrics?.recall, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums font-semibold">{fmtNum(msgBert.test_metrics?.f1, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgBert.test_metrics?.roc_auc)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgBert.test_metrics?.pr_auc)}</td>
                  <td className="py-2.5 pl-3 tabular-nums">{fmtNum(msgBert.test_metrics?.brier_score)}</td>
                </tr>
              )}
              {msgTfidf && (
                <tr>
                  <td className="py-2.5 pr-3 text-pg-body">TF-IDF + LogReg (baseline)</td>
                  <td className="py-2.5 px-3 text-pg-muted">Message analysis</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.precision, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.recall, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.f1, true)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.roc_auc)}</td>
                  <td className="py-2.5 px-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.pr_auc)}</td>
                  <td className="py-2.5 pl-3 tabular-nums">{fmtNum(msgTfidf.test_metrics?.brier_score)}</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* DistilBERT 10-epoch progression */}
        {epochHistory.length > 0 && (
          <div>
            <h3 className="text-[15px] font-semibold text-pg-text">
              DistilBERT 10-Epoch Training Log (best checkpoint selected: epoch {msgBert?.best_epoch_selected})
            </h3>
            <div className="mt-2 overflow-x-auto">
              <table className="w-full min-w-[540px] border-collapse text-left text-[12.5px]">
                <thead>
                  <tr className="border-b border-pg-divider text-pg-muted">
                    <th className="py-1.5 pr-3 font-medium">Epoch</th>
                    <th className="py-1.5 px-3 font-medium">Train Loss</th>
                    <th className="py-1.5 px-3 font-medium">Val Loss</th>
                    <th className="py-1.5 px-3 font-medium">Val Precision</th>
                    <th className="py-1.5 px-3 font-medium">Val Recall</th>
                    <th className="py-1.5 px-3 font-medium">Val F1</th>
                    <th className="py-1.5 pl-3 font-medium">Time</th>
                  </tr>
                </thead>
                <tbody>
                  {epochHistory.map((ep) => {
                    const isBest = ep.epoch === msgBert?.best_epoch_selected;
                    return (
                      <tr key={ep.epoch} className={`border-b border-pg-divider last:border-b-0 ${isBest ? 'bg-pg-subtle font-semibold' : ''}`}>
                        <td className="py-1.5 pr-3 tabular-nums">{ep.epoch}{isBest ? ' (best)' : ''}</td>
                        <td className="py-1.5 px-3 tabular-nums">{ep.train_loss?.toFixed(4)}</td>
                        <td className="py-1.5 px-3 tabular-nums">{ep.val_loss?.toFixed(4)}</td>
                        <td className="py-1.5 px-3 tabular-nums">{(ep.val_precision * 100).toFixed(2)}%</td>
                        <td className="py-1.5 px-3 tabular-nums">{(ep.val_recall * 100).toFixed(2)}%</td>
                        <td className="py-1.5 px-3 tabular-nums">{(ep.val_f1 * 100).toFixed(2)}%</td>
                        <td className="py-1.5 pl-3 tabular-nums text-pg-muted">{ep.epoch_seconds?.toFixed(1)}s</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}

        {/* Evaluation Plots served from trained artifacts */}
        {metrics?.plots && (
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            {metrics.plots.msg_training_curves && (
              <figure className="rounded-row border border-pg-divider bg-white p-3">
                <img src={`${API_BASE}/models/plots/msg_training_curves`} alt="DistilBERT 10-epoch loss and validation curves" className="w-full rounded" />
              </figure>
            )}
            {metrics.plots.msg_evaluation && (
              <figure className="rounded-row border border-pg-divider bg-white p-3">
                <img src={`${API_BASE}/models/plots/msg_evaluation`} alt="DistilBERT confusion matrix and ROC curve" className="w-full rounded" />
              </figure>
            )}
            {metrics.plots.url_evaluation && (
              <figure className="rounded-row border border-pg-divider bg-white p-3">
                <img src={`${API_BASE}/models/plots/url_evaluation`} alt="CatBoost URL confusion matrix and ROC curve" className="w-full rounded" />
              </figure>
            )}
            {metrics.plots.url_shap && (
              <figure className="rounded-row border border-pg-divider bg-white p-3">
                <img src={`${API_BASE}/models/plots/url_shap`} alt="CatBoost top 12 SHAP feature importances" className="w-full rounded" />
              </figure>
            )}
          </div>
        )}

        {/* Registered model checksums */}
        {monitoring && monitoring.models.length > 0 && (
          <div>
            <h3 className="text-[15px] font-semibold text-pg-text">Artifact Checksums &amp; Versions</h3>
            <div className="mt-2 space-y-1.5 text-[12.5px] text-pg-muted">
              {monitoring.models.map((m) => (
                <div key={m.model_id} className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-pg-divider bg-pg-card px-3 py-2">
                  <span>
                    <strong className="text-pg-text">{m.model_id}</strong> ({m.task}, schema: {m.feature_schema ?? '—'})
                  </span>
                  <code className="text-[11px] text-pg-muted">
                    sha256: {m.artifact_checksum ? m.artifact_checksum.slice(0, 16) + '…' : '—'}
                  </code>
                </div>
              ))}
            </div>
          </div>
        )}
      </section>
    </div>
  );
}
