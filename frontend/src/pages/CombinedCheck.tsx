import { useState } from 'react';
import { Layers } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { ReportView } from '../components/ReportView';
import type { AnalysisResponse } from '../types/api';

interface CombinedCheckProps {
  saveHistory: boolean;
  onResult: (res: AnalysisResponse) => void;
}

export function CombinedCheck({ saveHistory, onResult }: CombinedCheckProps) {
  const [messageText, setMessageText] = useState('');
  const [urlsText, setUrlsText] = useState('');
  const [extractEmbedded, setExtractEmbedded] = useState(true);
  const [includeRep, setIncludeRep] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResponse | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const urls = urlsText
      .split(/\r?\n/)
      .map((s) => s.trim())
      .filter(Boolean);
    if (!messageText.trim() && urls.length === 0) {
      setError('Enter message text, at least one URL, or both.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzeCombined({
        message_text: messageText.trim() || undefined,
        urls,
        extract_urls_from_message: extractEmbedded,
        ocr_origin: false,
        include_reputation: includeRep,
        save_history: saveHistory,
      });
      setResult(res);
      onResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Combined analysis failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="pg-panel p-6 sm:p-8">
        <h1 className="flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
          <Layers className="h-5 w-5" strokeWidth={1.7} />
          Combined Message &amp; URL Analysis
        </h1>
        <p className="mt-1 text-[14px] text-pg-muted">
          Inspect a suspicious message alongside one or more supplied URLs in a single report while preserving the exact source module and provenance of every finding.
        </p>

        <form onSubmit={handleSubmit} className="mt-5 grid grid-cols-1 gap-5 lg:grid-cols-2">
          <div>
            <label htmlFor="combined-msg" className="block text-[13px] font-medium text-pg-body">
              Message / email text (optional)
            </label>
            <textarea
              id="combined-msg"
              rows={7}
              value={messageText}
              onChange={(e) => {
                setMessageText(e.target.value);
                if (error) setError(null);
              }}
              placeholder="Paste the email or chat message here…"
              className="mt-1.5 w-full rounded-md border border-pg-border bg-white p-3.5 text-[13.5px] text-pg-text placeholder:text-pg-muted"
            />
          </div>

          <div>
            <label htmlFor="combined-urls" className="block text-[13px] font-medium text-pg-body">
              Additional URLs — one per line (optional, up to 10)
            </label>
            <textarea
              id="combined-urls"
              rows={7}
              value={urlsText}
              onChange={(e) => {
                setUrlsText(e.target.value);
                if (error) setError(null);
              }}
              placeholder={'http://account-verify-example.test/login\nhttps://example.org/info'}
              spellCheck={false}
              className="mt-1.5 w-full rounded-md border border-pg-border bg-white p-3.5 font-mono text-[12.5px] text-pg-text placeholder:text-pg-muted"
            />
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3 lg:col-span-2">
            <div className="flex flex-wrap gap-5 text-[13px] text-pg-body">
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={extractEmbedded}
                  onChange={(e) => setExtractEmbedded(e.target.checked)}
                  className="h-4 w-4 accent-black"
                />
                Also extract URLs from message text
              </label>
              <label className="inline-flex cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  checked={includeRep}
                  onChange={(e) => setIncludeRep(e.target.checked)}
                  className="h-4 w-4 accent-black"
                />
                Include optional reputation check
              </label>
            </div>
            <button
              type="submit"
              disabled={loading}
              className="h-11 rounded-md bg-black px-5 text-[14px] font-medium text-white hover:bg-[#2a2a2a] disabled:opacity-50"
            >
              {loading ? 'Running combined checks…' : 'Run Combined Analysis'}
            </button>
          </div>

          {error && (
            <div role="alert" className="rounded-row border border-[#E5B8B8] bg-pg-high-bg px-3.5 py-2.5 text-[13px] text-pg-high lg:col-span-2">
              {error}
            </div>
          )}
        </form>
      </section>

      {result && (
        <section className="pg-panel p-6 sm:p-8" aria-label="Combined analysis result">
          <ReportView report={result} />
        </section>
      )}
    </div>
  );
}
