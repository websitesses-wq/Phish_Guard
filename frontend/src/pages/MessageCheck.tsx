import { useState } from 'react';
import { MessageSquareText } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { ReportView } from '../components/ReportView';
import type { AnalysisResponse } from '../types/api';

interface MessageCheckProps {
  saveHistory: boolean;
  onResult: (res: AnalysisResponse) => void;
}

const SAMPLE_MESSAGES = [
  {
    label: 'Bank KYC lure',
    value:
      'ALERT: Your bank account will be suspended within 24 hours. Complete KYC verification and enter your OTP immediately at http://bank-kyc-update.secure-portal.test/login. Do not share this message.',
  },
  {
    label: 'Digital-arrest threat',
    value:
      'Official Notice: Cyber Enforcement Desk. A warrant has been issued regarding your ID. Remain on video call, keep this strictly confidential, and transfer a clearance deposit immediately to avoid arrest.',
  },
  {
    label: 'Routine update',
    value:
      'Hi, here is the project update we discussed yesterday. Let me know if Thursday at 2:00 PM still works to review the slides.',
  },
];

export function MessageCheck({ saveHistory, onResult }: MessageCheckProps) {
  const [text, setText] = useState('');
  const [extractUrls, setExtractUrls] = useState(true);
  const [includeRep, setIncludeRep] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResponse | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim()) {
      setError('Paste an email, SMS, or chat message to analyze.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzeMessage({
        text: text.trim(),
        extract_urls: extractUrls,
        include_reputation: includeRep,
        save_history: saveHistory,
      });
      setResult(res);
      onResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Message analysis failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="pg-panel p-6 sm:p-8">
        <h1 className="flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
          <MessageSquareText className="h-5 w-5" strokeWidth={1.7} />
          Message &amp; Email Analysis
        </h1>
        <p className="mt-1 text-[14px] text-pg-muted">
          Evaluates contextual suspiciousness with DistilBERT, highlights influential tokens with Integrated Gradients, checks embedded URLs separately, and flags rule-based social-engineering cues.
        </p>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="msg-input" className="text-[13px] font-medium text-pg-body">
                Message / email content
              </label>
              <span className="tabular-nums text-[12px] text-pg-muted">
                {text.length.toLocaleString()} / 15,000 chars
              </span>
            </div>
            <textarea
              id="msg-input"
              rows={7}
              maxLength={15000}
              value={text}
              onChange={(e) => {
                setText(e.target.value);
                if (error) setError(null);
              }}
              placeholder="Paste the full SMS, email, or chat text here. Raw messages are not saved unless history opt-in is enabled (and even then only redacted metadata is stored)."
              className="mt-1.5 w-full resize-y rounded-md border border-pg-border bg-white p-3.5 text-[14px] leading-relaxed text-pg-text placeholder:text-pg-muted"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-col gap-1.5 text-[13px] text-pg-body">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={extractUrls}
                  onChange={(e) => setExtractUrls(e.target.checked)}
                  className="h-4 w-4 accent-black"
                />
                Extract and inspect embedded URLs separately
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeRep}
                  disabled={!extractUrls}
                  onChange={(e) => setIncludeRep(e.target.checked)}
                  className="h-4 w-4 accent-black disabled:opacity-40"
                />
                <span className={!extractUrls ? 'text-pg-muted' : ''}>
                  Check external reputation for embedded URLs (when configured)
                </span>
              </label>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setText('');
                  setError(null);
                }}
                className="h-11 rounded-md border border-pg-border bg-white px-4 text-[13.5px] font-medium text-pg-body hover:bg-pg-subtle"
              >
                Clear
              </button>
              <button
                type="submit"
                disabled={loading}
                className="h-11 rounded-md bg-black px-5 text-[14px] font-medium text-white transition hover:bg-[#2a2a2a] disabled:opacity-50"
              >
                {loading ? 'Analyzing message…' : 'Analyze Message'}
              </button>
            </div>
          </div>

          {error && (
            <div role="alert" className="rounded-row border border-[#E5B8B8] bg-pg-high-bg px-3.5 py-2.5 text-[13px] text-pg-high">
              {error}
            </div>
          )}
        </form>

        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-pg-divider pt-3.5 text-[12px]">
          <span className="text-pg-muted">Try fictional example:</span>
          {SAMPLE_MESSAGES.map((s) => (
            <button
              key={s.label}
              type="button"
              onClick={() => {
                setText(s.value);
                setError(null);
              }}
              className="rounded-full border border-pg-border bg-pg-card px-2.5 py-1 text-pg-body hover:bg-pg-subtle"
            >
              {s.label}
            </button>
          ))}
        </div>
      </section>

      {result && (
        <section className="pg-panel p-6 sm:p-8" aria-label="Message analysis result">
          <ReportView report={result} />
        </section>
      )}
    </div>
  );
}
