import { useState } from 'react';
import { Clipboard, Globe, RotateCcw } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { ReportView } from '../components/ReportView';
import type { AnalysisResponse } from '../types/api';

interface UrlCheckProps {
  saveHistory: boolean;
  onResult: (res: AnalysisResponse) => void;
}

const SAMPLE_URLS = [
  { label: 'Suspicious lookalike', value: 'http://paypal-verify-login.secure-account.test/signin?step=2' },
  { label: 'IP literal path', value: 'http://198.51.100.42/banking/update-kyc.php' },
  { label: 'Standard docs link', value: 'https://docs.python.org/3/library/urllib.parse.html' },
];

export function UrlCheck({ saveHistory, onResult }: UrlCheckProps) {
  const [url, setUrl] = useState('');
  const [includeRep, setIncludeRep] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<AnalysisResponse | null>(null);

  const handlePaste = async () => {
    try {
      const text = await navigator.clipboard.readText();
      if (text) {
        setUrl(text.trim());
        setError(null);
      }
    } catch {
      setError('Clipboard access is blocked by your browser. Paste manually with Ctrl+V.');
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = url.trim();
    if (!cleaned) {
      setError('Enter a URL or domain to check.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzeUrl({
        url: cleaned,
        include_reputation: includeRep,
        save_history: saveHistory,
      });
      setResult(res);
      onResult(res);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'URL check failed.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="pg-panel p-6 sm:p-8">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <h1 className="flex items-center gap-2.5 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
              <Globe className="h-5 w-5" strokeWidth={1.7} />
              URL Inspection
            </h1>
            <p className="mt-1 text-[14px] text-pg-muted">
              Extracts lexical and structural features strictly as text. PhishGuard never opens, crawls, or resolves submitted links.
            </p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div>
            <label htmlFor="url-input" className="block text-[13px] font-medium text-pg-body">
              Suspicious URL or domain
            </label>
            <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
              <input
                id="url-input"
                type="text"
                value={url}
                onChange={(e) => {
                  setUrl(e.target.value);
                  if (error) setError(null);
                }}
                placeholder="https://example.com/account/verify"
                autoComplete="off"
                spellCheck={false}
                className="h-11 flex-1 rounded-md border border-pg-border bg-white px-3.5 text-[14px] text-pg-text placeholder:text-pg-muted"
              />
              <button
                type="button"
                onClick={handlePaste}
                className="inline-flex h-11 items-center justify-center gap-1.5 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium text-pg-body hover:bg-pg-subtle"
              >
                <Clipboard className="h-4 w-4" /> Paste
              </button>
              <button
                type="button"
                onClick={() => {
                  setUrl('');
                  setError(null);
                }}
                className="inline-flex h-11 items-center justify-center gap-1.5 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium text-pg-body hover:bg-pg-subtle"
              >
                <RotateCcw className="h-4 w-4" /> Clear
              </button>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="inline-flex cursor-pointer items-start gap-2 text-[13px] text-pg-body">
              <input
                type="checkbox"
                checked={includeRep}
                onChange={(e) => setIncludeRep(e.target.checked)}
                className="mt-0.5 h-4 w-4 accent-black"
              />
              <span>
                Request external domain reputation check (when configured on server, only the domain/URL indicator is queried)
              </span>
            </label>

            <button
              type="submit"
              disabled={loading}
              className="h-11 rounded-md bg-black px-5 text-[14px] font-medium text-white transition hover:bg-[#2a2a2a] disabled:opacity-50"
            >
              {loading ? 'Analyzing URL…' : 'Analyze URL'}
            </button>
          </div>

          {error && (
            <div role="alert" className="rounded-row border border-[#E5B8B8] bg-pg-high-bg px-3.5 py-2.5 text-[13px] text-pg-high">
              {error}
            </div>
          )}
        </form>

        <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-pg-divider pt-3.5 text-[12px]">
          <span className="text-pg-muted">Try fictional example:</span>
          {SAMPLE_URLS.map((s) => (
            <button
              key={s.label}
              type="button"
              onClick={() => {
                setUrl(s.value);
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
        <section className="pg-panel p-6 sm:p-8" aria-label="URL analysis result">
          <ReportView report={result} />
        </section>
      )}
    </div>
  );
}
