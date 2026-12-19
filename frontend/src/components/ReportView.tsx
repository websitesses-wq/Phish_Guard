import { useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, ChevronRight, Copy, ShieldAlert } from 'lucide-react';
import type { AnalysisResponse, ShapFeatureItem, TokenAttributionItem } from '../types/api';
import { RiskBadge, StatusPill } from './RiskBadge';

function originLabel(origin: string): string {
  switch (origin) {
    case 'user_submitted_url':
      return 'Submitted URL';
    case 'message_embedded_url':
      return 'Embedded URL';
    case 'ocr_extracted_url':
      return 'OCR-extracted URL';
    case 'ocr_extracted_text':
      return 'OCR-extracted text';
    case 'user_submitted_message':
      return 'Submitted message';
    default:
      return origin;
  }
}

function ShapChart({ items }: { items: ShapFeatureItem[] }) {
  if (!items.length) {
    return <p className="text-[13px] text-pg-muted">SHAP feature attribution is unavailable for this result.</p>;
  }
  const maxAbs = Math.max(...items.map((i) => Math.abs(i.shap_value)), 0.01);
  return (
    <div className="space-y-2.5">
      {items.map((item) => {
        const widthPct = Math.max(4, Math.round((Math.abs(item.shap_value) / maxAbs) * 100));
        const barColor =
          item.direction === 'increases_risk'
            ? '#BD4A4A'
            : item.direction === 'decreases_risk'
              ? '#2F895B'
              : '#A0A4AC';
        const sign = item.shap_value > 0 ? '+' : '';
        return (
          <div key={item.feature} className="rounded-row border border-pg-divider bg-pg-card px-3 py-2">
            <div className="flex items-center justify-between gap-2 text-[13px]">
              <span className="font-medium text-pg-text">{item.label}</span>
              <span className="tabular-nums text-[12px] text-pg-muted">
                value: <strong className="text-pg-text">{Number.isInteger(item.value) ? item.value : item.value.toFixed(3)}</strong>
                {' · '}
                SHAP: <strong style={{ color: barColor }}>{sign}{item.shap_value.toFixed(3)}</strong>
              </span>
            </div>
            <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-[#ECEEF2]">
              <div
                className="h-full rounded-full transition-all"
                style={{ width: `${widthPct}%`, backgroundColor: barColor }}
              />
            </div>
            <p className="mt-1 text-[12px] text-pg-muted">{item.explanation}</p>
          </div>
        );
      })}
    </div>
  );
}

function TokenHighlights({ tokens }: { tokens: TokenAttributionItem[] }) {
  if (!tokens.length) {
    return <p className="text-[13px] text-pg-muted">Token-level attribution is unavailable for this message.</p>;
  }
  return (
    <div className="flex flex-wrap gap-1.5 leading-7">
      {tokens.map((t, i) => {
        const intensity = Math.min(0.45, Math.max(0.1, Math.abs(t.score) * 0.42));
        const style =
          t.direction === 'increases_risk'
            ? { backgroundColor: `rgba(189, 74, 74, ${intensity})`, color: '#5E1A1A' }
            : t.direction === 'decreases_risk'
              ? { backgroundColor: `rgba(47, 137, 91, ${intensity})`, color: '#14422A' }
              : { backgroundColor: 'transparent', color: '#252A31' };
        return (
          <span
            key={`${t.token}-${i}`}
            title={`Attribution score: ${t.score.toFixed(3)}`}
            className="rounded px-1 py-0.5 text-[13.5px]"
            style={style}
          >
            {t.token}
          </span>
        );
      })}
    </div>
  );
}

export function ReportView({ report }: { report: AnalysisResponse }) {
  const [techOpen, setTechOpen] = useState(false);
  const [copied, setCopied] = useState(false);

  const copyId = async () => {
    try {
      await navigator.clipboard.writeText(report.request_id);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      /* ignore clipboard restrictions */
    }
  };

  return (
    <div className="space-y-5">
      {/* Top summary strip */}
      <div className="rounded-row border border-pg-border bg-pg-card p-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <RiskBadge category={report.risk.category} />
              <StatusPill status={report.status} />
              <span className="text-[12px] uppercase tracking-wide text-pg-muted">
                {report.input_type} check
              </span>
            </div>
            <h3 className="mt-2 text-[17px] font-semibold text-pg-text">{report.safe_summary}</h3>
            <p className="mt-1 text-[13.5px] leading-relaxed text-pg-muted">{report.risk.rationale}</p>
          </div>
          <button
            type="button"
            onClick={copyId}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-pg-border bg-white px-2.5 text-[12px] text-pg-body hover:bg-pg-subtle"
          >
            <Copy className="h-3.5 w-3.5" />
            {copied ? 'Copied ID' : report.request_id}
          </button>
        </div>

        {/* Module status strip */}
        <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-pg-divider pt-3 text-[12px]">
          {Object.entries(report.module_statuses).map(([mod, st]) => (
            <div key={mod} className="inline-flex items-center gap-1.5">
              <span className="capitalize text-pg-muted">{mod.replace('_', ' ')}:</span>
              <StatusPill status={st} />
            </div>
          ))}
        </div>
      </div>

      {/* Recommendations */}
      {report.recommendations.length > 0 && (
        <div className="rounded-row border border-pg-border bg-white p-4">
          <h4 className="flex items-center gap-2 text-[14px] font-semibold text-pg-text">
            {report.risk.category === 'LOW' ? (
              <CheckCircle2 className="h-4 w-4 text-pg-low" />
            ) : (
              <ShieldAlert className="h-4 w-4 text-pg-high" />
            )}
            Recommended Next Steps
          </h4>
          <ul className="mt-2.5 space-y-2">
            {report.recommendations.map((rec) => (
              <li
                key={rec.code}
                className="flex items-start gap-2.5 rounded-row bg-pg-subtle px-3 py-2 text-[13.5px] text-pg-body"
              >
                <span
                  className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full"
                  style={{
                    backgroundColor:
                      rec.priority === 'high' ? '#BD4A4A' : rec.priority === 'medium' ? '#B87924' : '#2F895B',
                  }}
                />
                <span>{rec.text}</span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* OCR Details (if screenshot input) */}
      {report.ocr_result && (
        <div className="rounded-row border border-pg-border bg-white p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-[14px] font-semibold text-pg-text">OCR Extraction (PaddleOCR)</h4>
            <div className="flex items-center gap-2">
              <StatusPill status={report.ocr_result.status} />
              {report.ocr_result.avg_confidence !== null && (
                <span className="tabular-nums text-[12px] text-pg-muted">
                  Avg confidence: {(report.ocr_result.avg_confidence * 100).toFixed(1)}%
                </span>
              )}
            </div>
          </div>
          <p className="mt-1.5 text-[12px] text-pg-medium">{report.ocr_result.caveat}</p>
          {report.ocr_result.error_message && (
            <p className="mt-2 text-[13px] text-pg-high">{report.ocr_result.error_message}</p>
          )}
          {report.ocr_result.extracted_text && (
            <pre className="mt-2.5 max-h-44 overflow-auto whitespace-pre-wrap rounded-row border border-pg-divider bg-pg-subtle p-3 font-sans text-[13px] text-pg-body">
              {report.ocr_result.extracted_text}
            </pre>
          )}
          <p className="mt-2 text-[11.5px] text-pg-muted">
            Temporary image bytes deleted after processing: {report.ocr_result.image_deleted ? 'Yes' : 'No'}.
          </p>
        </div>
      )}

      {/* Message analysis section */}
      {report.message_result && (
        <div className="rounded-row border border-pg-border bg-white p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h4 className="text-[14px] font-semibold text-pg-text">
                Message Model Analysis ({originLabel(report.message_result.origin)})
              </h4>
              <p className="text-[12px] text-pg-muted">
                {report.message_result.char_count} characters · DistilBERT calibrated probability kept separate from overall category
              </p>
            </div>
            <div className="flex items-center gap-2">
              {report.message_result.suspicious_probability !== null && (
                <span className="tabular-nums text-[14px] font-semibold text-pg-text">
                  {(report.message_result.suspicious_probability * 100).toFixed(1)}% suspicious
                </span>
              )}
              {report.message_result.risk_category && <RiskBadge category={report.message_result.risk_category} />}
            </div>
          </div>

          {report.message_result.error_message && (
            <p className="text-[13px] text-pg-high">{report.message_result.error_message}</p>
          )}

          {/* Social-engineering tactic indicators */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-1">
              <h5 className="text-[13px] font-semibold text-pg-text">Social-Engineering Indicators</h5>
              <span className="rounded bg-pg-subtle px-2 py-0.5 text-[11px] font-medium text-pg-muted">
                Indicator rules only
              </span>
            </div>
            <p className="mt-0.5 text-[11.5px] text-pg-muted">{report.message_result.tactic_source_note}</p>
            <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-2">
              {report.message_result.tactic_indicators.map((tac) => (
                <div
                  key={tac.tactic}
                  className={`rounded-row border px-3 py-2 text-[12.5px] ${
                    tac.detected ? 'border-[#E6C597] bg-[#FFF8EC]' : 'border-pg-divider bg-pg-card'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-pg-text">{tac.label}</span>
                    <span
                      className={`text-[11px] font-semibold ${
                        tac.detected ? 'text-pg-medium' : 'text-pg-muted'
                      }`}
                    >
                      {tac.detected ? 'Matched' : 'Not matched'}
                    </span>
                  </div>
                  {tac.detected && tac.matched_phrases.length > 0 && (
                    <p className="mt-1 text-[11.5px] text-pg-body">
                      Phrases: {tac.matched_phrases.join(', ')}
                    </p>
                  )}
                </div>
              ))}
            </div>
          </div>

          {/* Token attribution */}
          <div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h5 className="text-[13px] font-semibold text-pg-text">Token-Level Attribution (Integrated Gradients)</h5>
              <StatusPill status={report.message_result.token_attribution_status} />
            </div>
            <p className="mt-0.5 text-[11.5px] text-pg-muted">{report.message_result.token_attribution_note}</p>
            <div className="mt-2 rounded-row border border-pg-divider bg-pg-card p-3">
              <TokenHighlights tokens={report.message_result.token_attributions} />
            </div>
            <div className="mt-1.5 flex items-center gap-4 text-[11px] text-pg-muted">
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#BD4A4A]/40" /> Pushed toward suspicious
              </span>
              <span className="inline-flex items-center gap-1">
                <span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#2F895B]/40" /> Pushed toward legitimate
              </span>
            </div>
          </div>
        </div>
      )}

      {/* URL analysis cards */}
      {report.url_results.map((u, idx) => (
        <div key={`${u.normalized_url}-${idx}`} className="rounded-row border border-pg-border bg-white p-4 space-y-3.5">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <span className="text-[11px] font-semibold uppercase tracking-wide text-pg-muted">
                {originLabel(u.origin)}
              </span>
              <p className="mt-0.5 break-all text-[14px] font-semibold text-pg-text">{u.normalized_url}</p>
              <p className="text-[12px] text-pg-muted">
                Host: {String(u.parsed.hostname ?? '—')} · Registrable domain: {String(u.parsed.registrable_domain ?? '—')} · Not fetched or opened
              </p>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {u.phishing_probability !== null && (
                <span className="tabular-nums text-[14px] font-semibold text-pg-text">
                  {(u.phishing_probability * 100).toFixed(1)}% phishing prob.
                </span>
              )}
              {u.risk_category ? <RiskBadge category={u.risk_category} /> : <StatusPill status={u.module_status} />}
            </div>
          </div>

          {/* Separate External Reputation Status */}
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-pg-divider bg-pg-subtle px-3 py-2 text-[12.5px]">
            <div>
              <span className="font-medium text-pg-text">External Reputation: </span>
              <span className="text-pg-muted">{u.reputation.detail}</span>
            </div>
            <StatusPill status={u.reputation.status} />
          </div>

          {/* SHAP feature attributions */}
          <div>
            <h5 className="mb-2 text-[13px] font-semibold text-pg-text">
              Top Feature Contributions (SHAP — model behavior, not causal proof)
            </h5>
            <ShapChart items={u.shap_features} />
          </div>
        </div>
      ))}

      {/* Technical details accordion */}
      <div className="rounded-row border border-pg-divider bg-white">
        <button
          type="button"
          onClick={() => setTechOpen((v) => !v)}
          className="flex w-full items-center justify-between px-4 py-2.5 text-[13px] font-medium text-pg-body hover:bg-pg-subtle"
        >
          <span>Technical Details &amp; Traceability</span>
          {techOpen ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
        {techOpen && (
          <div className="border-t border-pg-divider px-4 py-3 text-[12.5px] text-pg-muted space-y-1.5">
            <p><strong>Request ID:</strong> {report.request_id}</p>
            <p><strong>Generated (UTC):</strong> {report.generated_at}</p>
            <p><strong>URL Model:</strong> {report.model_versions.url_model ?? 'unavailable'}</p>
            <p><strong>Message Model:</strong> {report.model_versions.message_model ?? 'unavailable'}</p>
            <p><strong>Feature Schema:</strong> {report.model_versions.feature_schema ?? '—'}</p>
            <p><strong>Risk Policy:</strong> {report.model_versions.risk_policy ?? '—'}</p>
            <p><strong>Metadata saved to DB:</strong> {report.history_saved ? 'Yes (redacted metadata only)' : 'No (session memory only)'}</p>
          </div>
        )}
      </div>

      {/* Mandatory disclaimer */}
      <div className="flex items-start gap-2 rounded-row border border-pg-divider bg-pg-subtle px-3.5 py-2.5 text-[12px] text-pg-muted">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-pg-medium" />
        <p>{report.disclaimer}</p>
      </div>
    </div>
  );
}
