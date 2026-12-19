import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Globe,
  GraduationCap,
  ImageUp,
  Layers,
  LayoutDashboard,
  MessageSquareText,
  ShieldCheck,
  Trash2,
} from 'lucide-react';
import { api } from './api/client';
import { EvidenceDrawer } from './components/EvidenceDrawer';
import { Dashboard } from './pages/Dashboard';
import { UrlCheck } from './pages/UrlCheck';
import { MessageCheck } from './pages/MessageCheck';
import { ScreenshotCheck } from './pages/ScreenshotCheck';
import { CombinedCheck } from './pages/CombinedCheck';
import { Simulator } from './pages/Simulator';
import { Monitoring } from './pages/Monitoring';
import type { AnalysisResponse, HealthResponse, MonitoringSummaryResponse, SessionRecord } from './types/api';

type PageTab = 'dashboard' | 'url' | 'message' | 'screenshot' | 'combined' | 'simulator' | 'monitoring';

const SAMPLE_BATCH: Array<{ type: 'url' | 'message' | 'combined'; url?: string; text?: string; urls?: string[] }> = [
  { type: 'url', url: 'http://paypal-verify-login.secure-account.test/signin?session=481' },
  {
    type: 'message',
    text: 'URGENT: Your courier parcel is held at customs. Pay a $2.50 fee today at http://parcel-redeliver-fee.test/pay to avoid return.',
  },
  {
    type: 'message',
    text: 'Official Notice: A warrant is pending against your ID. Keep this strictly confidential and transfer a clearance deposit immediately to avoid arrest.',
  },
  {
    type: 'combined',
    text: 'Hi team, please review the updated API documentation before Friday.',
    urls: ['https://docs.python.org/3/library/urllib.parse.html'],
  },
  { type: 'url', url: 'https://www.wikipedia.org/' },
];

function buildTeaser(res: AnalysisResponse): string {
  const firstMeaningful = res.evidence.find(
    (e) => e.source_module === 'tactic_rules' || e.source_module === 'url_shap' || e.source_module === 'ocr',
  );
  if (firstMeaningful) return firstMeaningful.summary;
  if (res.message_result && res.message_result.suspicious_probability !== null) {
    return `Message model: ${(res.message_result.suspicious_probability * 100).toFixed(1)}% suspicious`;
  }
  if (res.url_results[0]?.phishing_probability !== null && res.url_results[0]?.phishing_probability !== undefined) {
    return `URL model: ${(res.url_results[0].phishing_probability * 100).toFixed(1)}% phishing probability`;
  }
  return res.risk.rationale;
}

export default function App() {
  const [tab, setTab] = useState<PageTab>('dashboard');
  const [records, setRecords] = useState<SessionRecord[]>([]);
  const [selectedRecord, setSelectedRecord] = useState<SessionRecord | null>(null);
  const [saveHistory, setSaveHistory] = useState(false);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [monitoring, setMonitoring] = useState<MonitoringSummaryResponse | null>(null);
  const [sampleLoading, setSampleLoading] = useState(false);
  const [confirmClearAll, setConfirmClearAll] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const refreshStatus = useCallback(async () => {
    try {
      const [h, m] = await Promise.all([api.health(), api.monitoringSummary()]);
      setHealth(h);
      setMonitoring(m);
    } catch {
      setHealth(null);
    }
  }, []);

  // Load any user-approved saved minimal metadata from SQLite on initial mount.
  useEffect(() => {
    refreshStatus();
    api
      .listHistory(100)
      .then((res) => {
        if (res.items.length > 0) {
          const loaded: SessionRecord[] = res.items.map((item) => ({
            id: item.request_id,
            request_id: item.request_id,
            input_type: item.input_type,
            safe_summary: item.safe_summary,
            teaser: item.evidence_preview[0]?.safe_summary ?? 'Saved minimal metadata summary.',
            generated_at: item.created_at,
            risk_category: item.risk_category,
            status: item.status,
            saved_in_db: true,
            evidence_preview: item.evidence_preview,
          }));
          setRecords(loaded);
        }
      })
      .catch(() => {});
  }, [refreshStatus]);

  const showToast = (msg: string) => {
    setNotice(msg);
    setTimeout(() => setNotice(null), 3200);
  };

  const handleAnalysisResult = useCallback(
    (res: AnalysisResponse) => {
      const rec: SessionRecord = {
        id: res.request_id,
        request_id: res.request_id,
        input_type: res.input_type,
        safe_summary: res.safe_summary,
        teaser: buildTeaser(res),
        generated_at: res.generated_at,
        risk_category: res.risk.category,
        status: res.status,
        saved_in_db: res.history_saved,
        response: res,
      };
      setRecords((prev) => [rec, ...prev.filter((r) => r.request_id !== res.request_id)]);
      refreshStatus();
    },
    [refreshStatus],
  );

  const handleDeleteRecord = async (rec: SessionRecord) => {
    if (rec.saved_in_db) {
      try {
        await api.deleteHistoryItem(rec.request_id);
      } catch {
        /* ignore if already deleted */
      }
    }
    setRecords((prev) => prev.filter((r) => r.id !== rec.id));
    if (selectedRecord?.id === rec.id) setSelectedRecord(null);
    showToast('Analysis entry removed.');
  };

  const handleBulkDelete = async (targets: SessionRecord[]) => {
    for (const rec of targets) {
      if (rec.saved_in_db) {
        try {
          await api.deleteHistoryItem(rec.request_id);
        } catch {
          /* ignore */
        }
      }
    }
    const ids = new Set(targets.map((t) => t.id));
    setRecords((prev) => prev.filter((r) => !ids.has(r.id)));
    showToast(`Removed ${targets.length} item(s).`);
  };

  const handleClearAllHistory = async () => {
    setConfirmClearAll(false);
    try {
      await api.clearHistory();
    } catch {
      /* ignore network issue and still clear session */
    }
    setRecords([]);
    setSelectedRecord(null);
    refreshStatus();
    showToast('Saved history and session list cleared.');
  };

  const handleRunSampleChecks = async () => {
    setSampleLoading(true);
    try {
      for (const s of SAMPLE_BATCH) {
        if (s.type === 'url' && s.url) {
          const r = await api.analyzeUrl({ url: s.url, include_reputation: true, save_history: saveHistory });
          handleAnalysisResult(r);
        } else if (s.type === 'message' && s.text) {
          const r = await api.analyzeMessage({
            text: s.text,
            extract_urls: true,
            include_reputation: false,
            save_history: saveHistory,
          });
          handleAnalysisResult(r);
        } else if (s.type === 'combined' && s.text) {
          const r = await api.analyzeCombined({
            message_text: s.text,
            urls: s.urls ?? [],
            extract_urls_from_message: true,
            ocr_origin: false,
            include_reputation: false,
            save_history: saveHistory,
          });
          handleAnalysisResult(r);
        }
      }
      showToast('Completed 5 fictional sample checks using live models.');
    } catch {
      showToast('Some sample checks failed — verify backend is running.');
    } finally {
      setSampleLoading(false);
    }
  };

  const navItems: Array<{ id: PageTab; label: string; icon: typeof LayoutDashboard }> = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'url', label: 'URL Check', icon: Globe },
    { id: 'message', label: 'Message', icon: MessageSquareText },
    { id: 'screenshot', label: 'Screenshot', icon: ImageUp },
    { id: 'combined', label: 'Combined', icon: Layers },
    { id: 'simulator', label: 'Simulator', icon: GraduationCap },
    { id: 'monitoring', label: 'Monitoring', icon: Activity },
  ];

  const apiHealthy = Boolean(
    health &&
      health.modules.url_model.status === 'available' &&
      health.modules.message_model.status === 'available',
  );

  return (
    <div className="min-h-screen w-full bg-pg-canvas px-4 pb-10 pt-4 sm:px-8 sm:pt-6">
      <div className="mx-auto max-w-[1440px] space-y-6">
        {/* Clean, understated top navigation bar */}
        <header className="flex flex-wrap items-center justify-between gap-4 rounded-[14px] bg-white px-4 py-2.5 shadow-[0_2px_8px_rgba(23,25,29,0.04)] border border-black/[0.06] sm:px-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#1E1E1E] text-white">
              <ShieldCheck className="h-[18px] w-[18px]" strokeWidth={1.8} />
            </div>
            <span className="text-[16px] font-semibold tracking-[-0.02em] text-pg-text">PhishGuard</span>
          </div>

          <nav className="flex max-w-full items-center gap-1 overflow-x-auto" aria-label="Primary navigation">
            {navItems.map((item) => {
              const Icon = item.icon;
              const active = tab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => setTab(item.id)}
                  aria-current={active ? 'page' : undefined}
                  className={`inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md px-3 text-[13px] transition ${
                    active
                      ? 'bg-[#1E1E1E] font-medium text-white'
                      : 'text-pg-muted hover:bg-pg-subtle hover:text-pg-text'
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" strokeWidth={1.7} />
                  {item.label}
                </button>
              );
            })}
          </nav>

          <div className="flex items-center gap-2.5">
            <label
              className="inline-flex cursor-pointer items-center gap-1.5 rounded-full border border-pg-border bg-pg-card px-2.5 py-1 text-[12px] text-pg-body"
              title="Off by default. When enabled, only redacted metadata summaries are persisted in SQLite — never raw URLs, message text, or screenshots."
            >
              <input
                type="checkbox"
                checked={saveHistory}
                onChange={(e) => setSaveHistory(e.target.checked)}
                className="h-3.5 w-3.5 accent-black"
              />
              <span>Save history</span>
            </label>

            {records.length > 0 && (
              <button
                type="button"
                onClick={() => setConfirmClearAll(true)}
                aria-label="Clear saved and session history"
                title="Clear history"
                className="flex h-8 w-8 items-center justify-center rounded-md border border-pg-border bg-white text-pg-muted hover:bg-pg-high-bg hover:text-pg-high"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            )}

            <span
              className="inline-flex items-center gap-1.5 text-[12px] text-pg-muted"
              title={apiHealthy ? 'URL and Message models are loaded and ready' : 'One or more backend modules unavailable'}
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: apiHealthy ? '#2F895B' : health ? '#B87924' : '#BD4A4A' }}
                aria-hidden="true"
              />
              <span className="hidden xl:inline">
                {apiHealthy ? 'Models ready' : health ? 'Partial' : 'API offline'}
              </span>
            </span>
          </div>
        </header>

        {notice && (
          <div role="status" className="rounded-md bg-[#1E1E1E] px-4 py-2 text-[13px] text-white shadow">
            {notice}
          </div>
        )}

        {/* Active page content */}
        <main>
          {tab === 'dashboard' && (
            <Dashboard
              records={records}
              monitoring={monitoring}
              onSelectRecord={setSelectedRecord}
              onDeleteRecord={handleDeleteRecord}
              onBulkDelete={handleBulkDelete}
              onNavigate={(t) => setTab(t)}
              onRunSampleChecks={handleRunSampleChecks}
              sampleLoading={sampleLoading}
            />
          )}
          {tab === 'url' && <UrlCheck saveHistory={saveHistory} onResult={handleAnalysisResult} />}
          {tab === 'message' && <MessageCheck saveHistory={saveHistory} onResult={handleAnalysisResult} />}
          {tab === 'screenshot' && <ScreenshotCheck saveHistory={saveHistory} onResult={handleAnalysisResult} />}
          {tab === 'combined' && <CombinedCheck saveHistory={saveHistory} onResult={handleAnalysisResult} />}
          {tab === 'simulator' && <Simulator saveHistory={saveHistory} />}
          {tab === 'monitoring' && <Monitoring monitoring={monitoring} onRefresh={refreshStatus} />}
        </main>

        {/* Mandatory permanent disclaimer & privacy notice */}
        <footer className="rounded-[12px] bg-white/80 px-5 py-3 text-[12px] leading-relaxed text-pg-muted">
          <p>
            <strong className="text-pg-body">Decision-support notice:</strong> PhishGuard provides an automated, indicative assessment for awareness and decision support. It can make mistakes and cannot guarantee that a URL, message, or screenshot is safe or malicious. Do not rely on it as the only security control. Verify unexpected requests through an independently obtained official contact channel.
          </p>
          <p className="mt-1">
            <strong className="text-pg-body">Privacy:</strong> Raw messages, original URLs, and uploaded screenshots are processed transiently and are not stored by default. Optional reputation checks are sent only when enabled and configured server-side.
          </p>
        </footer>
      </div>

      {/* Evidence Detail Drawer */}
      <EvidenceDrawer record={selectedRecord} onClose={() => setSelectedRecord(null)} />

      {/* Confirm clear-all modal */}
      {confirmClearAll && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4" role="dialog" aria-modal="true">
          <div className="w-full max-w-md rounded-[14px] bg-white p-6 shadow-xl">
            <h2 className="text-[17px] font-semibold text-pg-text">Clear all history?</h2>
            <p className="mt-2 text-[13.5px] text-pg-muted">
              This removes all session checks and deletes any redacted metadata history saved in the local SQLite database.
            </p>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setConfirmClearAll(false)}
                className="h-9 rounded-md border border-pg-border px-4 text-[13px] font-medium hover:bg-pg-subtle"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={handleClearAllHistory}
                className="h-9 rounded-md bg-pg-high px-4 text-[13px] font-medium text-white hover:opacity-90"
              >
                Clear history
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
