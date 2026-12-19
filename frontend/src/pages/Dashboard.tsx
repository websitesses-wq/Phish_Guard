import { useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  ArrowUpDown,
  BarChart3,
  Globe,
  MessageSquareText,
  MoreVertical,
  Search,
  Trash2,
} from 'lucide-react';
import { Pagination } from '../components/Pagination';
import { RiskBadge, StatusPill } from '../components/RiskBadge';
import type { InputType, MonitoringSummaryResponse, SessionRecord } from '../types/api';

type AnalyticsTab = 'url' | 'message' | 'high_risk' | 'drift';
type SortField = 'safe_summary' | 'input_type' | 'risk_category' | 'status' | 'generated_at';

interface DashboardProps {
  records: SessionRecord[];
  monitoring: MonitoringSummaryResponse | null;
  onSelectRecord: (record: SessionRecord) => void;
  onDeleteRecord: (record: SessionRecord) => void;
  onBulkDelete: (records: SessionRecord[]) => void;
  onNavigate: (tab: 'url' | 'message' | 'screenshot' | 'combined' | 'monitoring') => void;
  onRunSampleChecks: () => Promise<void>;
  sampleLoading: boolean;
}

const TYPE_META: Record<InputType, { badge: string; label: string; short: string }> = {
  url: { badge: 'U', label: 'URL CHECK', short: 'URL' },
  message: { badge: 'M', label: 'MESSAGE', short: 'Message' },
  screenshot: { badge: 'S', label: 'SCREENSHOT', short: 'Screenshot' },
  combined: { badge: 'C', label: 'COMBINED', short: 'Combined' },
};

const RISK_ORDER = { LOW: 0, MEDIUM: 1, HIGH: 2 };

function formatShortDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, {
    day: '2-digit',
    month: 'short',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function dayKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function shortDayLabel(d: Date): string {
  return d.toLocaleDateString(undefined, { day: '2-digit', month: 'short' });
}

export function Dashboard({
  records,
  monitoring,
  onSelectRecord,
  onDeleteRecord,
  onBulkDelete,
  onNavigate,
  onRunSampleChecks,
  sampleLoading,
}: DashboardProps) {
  // Left panel pagination & selection
  const [leftPage, setLeftPage] = useState(1);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [menuOpenId, setMenuOpenId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const leftPageSize = 5;

  // Analytics panel state
  const [analyticsTab, setAnalyticsTab] = useState<AnalyticsTab>('high_risk');
  const [periodDays, setPeriodDays] = useState<7 | 14 | 30>(14);
  const [activeBarIdx, setActiveBarIdx] = useState<number | null>(null);

  // Lower-right table state
  const [search, setSearch] = useState('');
  const [sortField, setSortField] = useState<SortField>('generated_at');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('desc');
  const [tablePage, setTablePage] = useState(1);
  const [tablePageSize, setTablePageSize] = useState(5);
  const searchInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchInputRef.current?.focus();
      }
      if (e.key === 'Escape') {
        setMenuOpenId(null);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  // Close overflow menu on outside click
  useEffect(() => {
    if (!menuOpenId) return;
    const handler = () => setMenuOpenId(null);
    window.addEventListener('click', handler);
    return () => window.removeEventListener('click', handler);
  }, [menuOpenId]);

  const leftTotalPages = Math.max(1, Math.ceil(records.length / leftPageSize));
  const safeLeftPage = Math.min(leftPage, leftTotalPages);
  const leftSlice = records.slice((safeLeftPage - 1) * leftPageSize, safeLeftPage * leftPageSize);

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleBulkDelete = () => {
    const toDelete = records.filter((r) => selectedIds.has(r.id));
    if (toDelete.length) {
      onBulkDelete(toDelete);
      setSelectedIds(new Set());
    }
  };

  // Filtered and sorted records for lower-right table
  const filteredSorted = useMemo(() => {
    const q = search.trim().toLowerCase();
    const filtered = q
      ? records.filter(
          (r) =>
            r.safe_summary.toLowerCase().includes(q) ||
            r.request_id.toLowerCase().includes(q) ||
            r.input_type.toLowerCase().includes(q) ||
            r.risk_category.toLowerCase().includes(q),
        )
      : records;

    const copy = [...filtered];
    copy.sort((a, b) => {
      let cmp = 0;
      if (sortField === 'risk_category') {
        cmp = RISK_ORDER[a.risk_category] - RISK_ORDER[b.risk_category];
      } else if (sortField === 'generated_at') {
        cmp = new Date(a.generated_at).getTime() - new Date(b.generated_at).getTime();
      } else {
        cmp = String(a[sortField]).localeCompare(String(b[sortField]));
      }
      return sortDir === 'asc' ? cmp : -cmp;
    });
    return copy;
  }, [records, search, sortField, sortDir]);

  const tableTotalPages = Math.max(1, Math.ceil(filteredSorted.length / tablePageSize));
  const safeTablePage = Math.min(tablePage, tableTotalPages);
  const tableSlice = filteredSorted.slice((safeTablePage - 1) * tablePageSize, safeTablePage * tablePageSize);

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortDir((d) => (d === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortField(field);
      setSortDir(field === 'generated_at' ? 'desc' : 'asc');
    }
  };

  // Build real chart series from records or monitoring drift data
  const chartData = useMemo(() => {
    if (analyticsTab === 'drift') {
      const groups = monitoring?.drift.feature_groups ?? [];
      const bars = groups.map((g) => ({
        label: g.feature.replace(/^_/, '').replace(/_/g, ' '),
        shortLabel: g.feature.replace(/^_/, '').split('_').slice(0, 2).join(' '),
        value: g.psi ?? 0,
        denominator: g.sample_count,
        displayValue: g.psi !== null ? `PSI ${g.psi.toFixed(3)}` : 'No baseline',
        subLabel: g.status.replace(/_/g, ' '),
      }));
      const maxPsi = Math.max(...bars.map((b) => b.value), 0.3);
      return {
        isPercent: false,
        unitMax: Math.max(0.3, Math.ceil(maxPsi * 10) / 10),
        metricDisplay: monitoring ? monitoring.drift.status.replace(/_/g, ' ') : '—',
        metricSubtitle: monitoring
          ? `Feature distribution drift (labels available: ${monitoring.drift.labels_available ? 'Yes' : 'No'})`
          : 'Drift status unavailable',
        bars,
        caption: 'Population Stability Index (PSI) per monitored feature. Threshold: ≥0.20 moderate, ≥0.25 significant.',
      };
    }

    const now = new Date();
    const days: Date[] = [];
    for (let i = periodDays - 1; i >= 0; i--) {
      const d = new Date(now);
      d.setHours(0, 0, 0, 0);
      d.setDate(d.getDate() - i);
      days.push(d);
    }

    const byDay = new Map<string, SessionRecord[]>();
    for (const r of records) {
      const d = new Date(r.generated_at);
      if (Number.isNaN(d.getTime())) continue;
      const k = dayKey(d);
      const list = byDay.get(k) ?? [];
      list.push(r);
      byDay.set(k, list);
    }

    const cutoffMs = days[0].getTime();
    const inWindow = records.filter((r) => new Date(r.generated_at).getTime() >= cutoffMs);

    if (analyticsTab === 'high_risk') {
      const highTotal = inWindow.filter((r) => r.risk_category === 'HIGH').length;
      const pct = inWindow.length ? Math.round((highTotal / inWindow.length) * 1000) / 10 : null;
      const bars = days.map((d) => {
        const list = byDay.get(dayKey(d)) ?? [];
        const hi = list.filter((r) => r.risk_category === 'HIGH').length;
        const rate = list.length ? Math.round((hi / list.length) * 1000) / 10 : 0;
        return {
          label: shortDayLabel(d),
          shortLabel: String(d.getDate()),
          value: rate,
          denominator: list.length,
          displayValue: list.length ? `${rate.toFixed(1)}%` : '0%',
          subLabel: `${hi} of ${list.length} high risk`,
        };
      });
      return {
        isPercent: true,
        unitMax: 100,
        metricDisplay: pct !== null ? `${pct.toFixed(1)}%` : '—',
        metricSubtitle: inWindow.length
          ? `High-risk share (${highTotal} of ${inWindow.length} checks)`
          : 'High-risk share (no checks in selected period)',
        bars,
        caption: `Window: last ${periodDays} days · Daily share of completed checks rated HIGH risk.`,
      };
    }

    const targetType = analyticsTab === 'url' ? 'url' : 'message';
    const matching = inWindow.filter(
      (r) => r.input_type === targetType || r.input_type === 'combined' || (targetType === 'message' && r.input_type === 'screenshot'),
    );
    const bars = days.map((d) => {
      const list = (byDay.get(dayKey(d)) ?? []).filter(
        (r) => r.input_type === targetType || r.input_type === 'combined' || (targetType === 'message' && r.input_type === 'screenshot'),
      );
      return {
        label: shortDayLabel(d),
        shortLabel: String(d.getDate()),
        value: list.length,
        denominator: list.length,
        displayValue: `${list.length} scan${list.length === 1 ? '' : 's'}`,
        subLabel: targetType === 'url' ? 'URL analyses' : 'Message / OCR analyses',
      };
    });
    const maxCount = Math.max(...bars.map((b) => b.value), 4);
    return {
      isPercent: false,
      unitMax: Math.ceil(maxCount / 2) * 2,
      metricDisplay: inWindow.length ? String(matching.length) : '—',
      metricSubtitle: targetType === 'url' ? 'URL checks in period' : 'Message & OCR checks in period',
      bars,
      caption: `Window: last ${periodDays} days · Integer count of ${targetType === 'url' ? 'URL' : 'message/OCR'} analyses.`,
    };
  }, [analyticsTab, periodDays, records, monitoring]);

  // Default highlight to the highest non-zero bar (or last bar with data)
  const resolvedActiveIdx = useMemo(() => {
    if (activeBarIdx !== null && activeBarIdx < chartData.bars.length) return activeBarIdx;
    let best = -1;
    let bestVal = 0;
    chartData.bars.forEach((b, i) => {
      if (b.value > bestVal) {
        bestVal = b.value;
        best = i;
      }
    });
    return best;
  }, [activeBarIdx, chartData.bars]);

  const yTicks = chartData.isPercent
    ? [100, 75, 50, 25, 0]
    : [
        chartData.unitMax,
        +(chartData.unitMax * 0.75).toFixed(2),
        +(chartData.unitMax * 0.5).toFixed(2),
        +(chartData.unitMax * 0.25).toFixed(2),
        0,
      ];

  return (
    <div className="pg-dashboard-grid">
      {/* LEFT TALL PANEL: Recent Checks */}
      <section className="pg-panel pg-recent-checks flex flex-col p-7 sm:p-8" aria-labelledby="recent-checks-heading">
        <div className="flex items-baseline justify-between gap-3">
          <h2 id="recent-checks-heading" className="text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
            Recent Checks
          </h2>
          <span className="tabular-nums text-[14px] text-pg-muted">
            {records.length} {records.length === 1 ? 'analysis' : 'analyses'}
          </span>
        </div>

        {selectedIds.size > 0 && (
          <div className="mt-3 flex items-center justify-between rounded-row border border-pg-border bg-pg-subtle px-3 py-2 text-[12.5px]">
            <span className="text-pg-body">{selectedIds.size} selected</span>
            <button
              type="button"
              onClick={handleBulkDelete}
              className="inline-flex items-center gap-1 font-medium text-pg-high hover:underline"
            >
              <Trash2 className="h-3.5 w-3.5" /> Remove selected
            </button>
          </div>
        )}

        <div className="mt-5 flex flex-1 flex-col gap-[15px]">
          {leftSlice.length === 0 ? (
            <div className="flex flex-1 flex-col items-center justify-center rounded-row border border-dashed border-pg-border bg-pg-card px-6 py-12 text-center">
              <p className="text-[16px] font-semibold text-pg-text">No checks run in this session yet</p>
              <p className="mt-1.5 max-w-[340px] text-[13.5px] text-pg-muted">
                Inspect a URL, email/SMS message, or screenshot to see explainable evidence here. Or run a fictional sample batch through the real backend models.
              </p>
              <div className="mt-5 flex flex-wrap justify-center gap-2">
                <button
                  type="button"
                  onClick={() => onNavigate('url')}
                  className="h-9 rounded-md bg-black px-3.5 text-[13px] font-medium text-white hover:bg-[#2a2a2a]"
                >
                  Check URL
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('message')}
                  className="h-9 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium text-pg-text hover:bg-pg-subtle"
                >
                  Check Message
                </button>
                <button
                  type="button"
                  onClick={() => onNavigate('screenshot')}
                  className="h-9 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium text-pg-text hover:bg-pg-subtle"
                >
                  Screenshot OCR
                </button>
              </div>
              <button
                type="button"
                onClick={onRunSampleChecks}
                disabled={sampleLoading}
                className="mt-4 text-[12.5px] font-medium text-pg-body underline underline-offset-4 hover:text-black disabled:opacity-50"
              >
                {sampleLoading ? 'Running real model inference on 5 samples…' : 'Run 5 fictional sample checks'}
              </button>
            </div>
          ) : (
            leftSlice.map((rec) => {
              const meta = TYPE_META[rec.input_type];
              const isSelected = selectedIds.has(rec.id);
              const isConfirming = confirmDeleteId === rec.id;
              return (
                <article
                  key={rec.id}
                  className="relative flex min-h-[144px] flex-col justify-between rounded-row border border-pg-border bg-pg-card p-4 transition hover:border-[#B9BCC4]"
                >
                  <div className="flex items-start gap-3">
                    <input
                      type="checkbox"
                      checked={isSelected}
                      onChange={() => toggleSelect(rec.id)}
                      aria-label={`Select check ${rec.request_id}`}
                      className="mt-2 h-[18px] w-[18px] shrink-0 rounded border-pg-border accent-black"
                    />
                    <div
                      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#ECEEF2] text-[13px] font-semibold text-pg-body"
                      aria-hidden="true"
                    >
                      {meta.badge}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[11.5px] font-medium uppercase tracking-wide text-pg-muted">
                          {meta.label}
                        </span>
                        <span className="shrink-0 tabular-nums text-[12px] text-pg-muted">
                          {formatShortDate(rec.generated_at)}
                        </span>
                      </div>
                      <h3 className="mt-1 truncate text-[16.5px] font-semibold text-pg-text" title={rec.safe_summary}>
                        {rec.safe_summary}
                      </h3>
                      <p className="mt-0.5 truncate text-[13.5px] text-pg-muted" title={rec.teaser}>
                        {rec.teaser}
                      </p>
                    </div>
                  </div>

                  <div className="mt-3 flex items-center justify-between gap-2 pl-[68px]">
                    <div className="flex flex-wrap items-center gap-2">
                      <RiskBadge category={rec.risk_category} />
                      <button
                        type="button"
                        onClick={() => onSelectRecord(rec)}
                        className="inline-flex h-[25px] items-center rounded-full border border-pg-border bg-white px-2.5 text-[12px] font-medium text-pg-body transition hover:bg-pg-subtle"
                      >
                        View evidence
                      </button>
                      {rec.status === 'partial' && (
                        <span className="text-[11px] font-medium text-pg-medium">Partial</span>
                      )}
                    </div>

                    <div className="relative" onClick={(e) => e.stopPropagation()}>
                      <button
                        type="button"
                        onClick={() => setMenuOpenId((cur) => (cur === rec.id ? null : rec.id))}
                        aria-label={`More actions for ${rec.request_id}`}
                        className="flex h-7 w-7 items-center justify-center rounded text-pg-muted hover:bg-pg-subtle hover:text-pg-text"
                      >
                        <MoreVertical className="h-4 w-4" />
                      </button>
                      {menuOpenId === rec.id && (
                        <div className="absolute right-0 top-8 z-20 w-44 rounded-md border border-pg-border bg-white py-1 shadow-lg">
                          <button
                            type="button"
                            onClick={() => {
                              setMenuOpenId(null);
                              onSelectRecord(rec);
                            }}
                            className="block w-full px-3 py-1.5 text-left text-[13px] text-pg-body hover:bg-pg-subtle"
                          >
                            Open report
                          </button>
                          <button
                            type="button"
                            onClick={async () => {
                              setMenuOpenId(null);
                              try {
                                await navigator.clipboard.writeText(rec.request_id);
                              } catch {
                                /* ignore */
                              }
                            }}
                            className="block w-full px-3 py-1.5 text-left text-[13px] text-pg-body hover:bg-pg-subtle"
                          >
                            Copy request ID
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setMenuOpenId(null);
                              setConfirmDeleteId(rec.id);
                            }}
                            className="block w-full px-3 py-1.5 text-left text-[13px] text-pg-high hover:bg-pg-high-bg"
                          >
                            Delete item
                          </button>
                        </div>
                      )}
                    </div>
                  </div>

                  {isConfirming && (
                    <div className="absolute inset-0 z-10 flex items-center justify-between gap-3 rounded-row bg-white/95 px-5">
                      <span className="text-[13px] font-medium text-pg-text">
                        Remove this analysis entry?
                      </span>
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(null)}
                          className="h-8 rounded-md border border-pg-border px-3 text-[12.5px] font-medium hover:bg-pg-subtle"
                        >
                          Cancel
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setConfirmDeleteId(null);
                            onDeleteRecord(rec);
                          }}
                          className="h-8 rounded-md bg-pg-high px-3 text-[12.5px] font-medium text-white hover:opacity-90"
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  )}
                </article>
              );
            })
          )}
        </div>

        <div className="mt-6 flex justify-center">
          <Pagination
            page={safeLeftPage}
            totalPages={leftTotalPages}
            onChange={setLeftPage}
            ariaLabel="Recent checks pagination"
          />
        </div>
      </section>

      {/* UPPER-RIGHT PANEL: Threat Analytics */}
      <section className="pg-panel pg-threat-analytics flex flex-col" aria-labelledby="analytics-heading">
        <h2 id="analytics-heading" className="sr-only">
          Threat Analytics
        </h2>

        {/* Tab strip matching reference */}
        <div
          className="flex overflow-x-auto border-b border-pg-divider px-6 pt-3 sm:px-7"
          role="tablist"
          aria-label="Analytics metrics"
        >
          {(
            [
              { id: 'url', label: 'URL Scans', icon: Globe },
              { id: 'message', label: 'Message Scans', icon: MessageSquareText },
              { id: 'high_risk', label: 'High-risk Rate', icon: BarChart3 },
              { id: 'drift', label: 'Drift', icon: Activity },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = analyticsTab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setAnalyticsTab(t.id);
                  setActiveBarIdx(null);
                }}
                className={`-mb-px mr-6 inline-flex shrink-0 items-center gap-2 border-b-2 pb-3.5 pt-2 text-[13.5px] transition ${
                  active
                    ? 'border-[#1E1E1E] font-semibold text-pg-text'
                    : 'border-transparent font-medium text-pg-muted hover:text-pg-text'
                }`}
              >
                <Icon className="h-4 w-4" strokeWidth={1.6} />
                {t.label}
              </button>
            );
          })}
        </div>

        {/* Metric row + Period Selector */}
        <div className="flex flex-wrap items-start justify-between gap-4 px-6 pt-5 sm:px-7">
          <div>
            <div className="flex items-center gap-3">
              <span className="tabular-nums text-[40px] font-semibold leading-none tracking-[-0.03em] text-pg-text capitalize">
                {chartData.metricDisplay}
              </span>
            </div>
            <p className="mt-1.5 text-[13.5px] text-pg-muted">{chartData.metricSubtitle}</p>
          </div>

          {analyticsTab !== 'drift' ? (
            <label className="sr-only" htmlFor="period-select">
              Reporting period
            </label>
          ) : null}
          {analyticsTab !== 'drift' ? (
            <select
              id="period-select"
              value={periodDays}
              onChange={(e) => {
                setPeriodDays(Number(e.target.value) as 7 | 14 | 30);
                setActiveBarIdx(null);
              }}
              className="h-[39px] rounded-md border border-[#1E1E1E]/80 bg-white px-3 text-[13px] font-medium text-pg-text"
            >
              <option value={7}>Last 7 days</option>
              <option value={14}>Last 14 days</option>
              <option value={30}>Last 30 days</option>
            </select>
          ) : (
            <button
              type="button"
              onClick={() => onNavigate('monitoring')}
              className="h-[39px] rounded-md border border-pg-border bg-white px-3 text-[13px] font-medium text-pg-text hover:bg-pg-subtle"
            >
              Open Monitoring
            </button>
          )}
        </div>

        {/* Bar chart plot area */}
        <div className="relative flex flex-1 flex-col px-6 pb-5 pt-7 sm:px-7">
          {chartData.bars.length === 0 ? (
            <div className="flex h-[220px] items-center justify-center rounded-row border border-dashed border-pg-border text-[13.5px] text-pg-muted">
              No drift observations recorded yet. Run checks to collect anonymized feature samples.
            </div>
          ) : (
            <div className="relative flex h-[220px] gap-4">
              {/* Y-axis labels */}
              <div className="flex w-10 shrink-0 flex-col justify-between pb-6 text-right tabular-nums text-[12px] text-pg-muted">
                {yTicks.map((t, i) => (
                  <span key={i}>{chartData.isPercent ? `${t}%` : t}</span>
                ))}
              </div>

              {/* Gridlines + bars */}
              <div className="relative flex-1 pb-6">
                <div className="pointer-events-none absolute inset-x-0 bottom-6 top-0 flex flex-col justify-between">
                  {yTicks.map((_, i) => (
                    <div key={i} className="w-full border-t border-pg-divider" />
                  ))}
                </div>

                <div className="relative flex h-full items-end justify-between gap-1.5 sm:gap-2.5">
                  {chartData.bars.map((bar, idx) => {
                    const pctHeight = chartData.unitMax > 0 ? Math.min(100, (bar.value / chartData.unitMax) * 100) : 0;
                    const active = idx === resolvedActiveIdx;
                    return (
                      <div key={idx} className="relative flex h-full flex-1 flex-col items-center justify-end">
                        {active && (
                          <div
                            className="pointer-events-none absolute z-10 min-w-[146px] rounded-lg border border-pg-divider bg-white p-2.5 shadow-[0_6px_18px_rgba(23,25,29,0.10)]"
                            style={{
                              bottom: `calc(${Math.min(Math.max(pctHeight, 12), 68)}% + 10px)`,
                              left: idx < 2 ? '0' : idx > chartData.bars.length - 3 ? 'auto' : '50%',
                              right: idx > chartData.bars.length - 3 ? '0' : 'auto',
                              transform:
                                idx < 2 || idx > chartData.bars.length - 3 ? 'none' : 'translateX(-50%)',
                            }}
                          >
                            <div className="flex items-center gap-1.5 text-[11.5px] text-pg-muted">
                              <span className="inline-flex h-4 w-4 items-center justify-center rounded-full bg-black text-[9px] text-white">
                                ●
                              </span>
                              <span className="truncate font-medium text-pg-text">{bar.label}</span>
                            </div>
                            <p className="mt-1 tabular-nums text-[12.5px] text-pg-muted">
                              <strong className="text-pg-text">{bar.displayValue}</strong>
                            </p>
                            <p className="text-[11px] text-pg-muted">{bar.subLabel}</p>
                          </div>
                        )}
                        <button
                          type="button"
                          onMouseEnter={() => setActiveBarIdx(idx)}
                          onFocus={() => setActiveBarIdx(idx)}
                          onClick={() => setActiveBarIdx(idx)}
                          aria-label={`${bar.label}: ${bar.displayValue} (${bar.subLabel})`}
                          className="group flex h-full w-full items-end justify-center bg-transparent focus-visible:outline-offset-0"
                        >
                          <div
                            className="w-full max-w-[20px] rounded-t-[3px] transition-colors"
                            style={{
                              height: `${Math.max(bar.value > 0 ? 6 : 2, pctHeight)}%`,
                              backgroundColor: active ? '#1E1E1E' : '#D7D7D7',
                            }}
                          />
                        </button>
                      </div>
                    );
                  })}
                </div>

                {/* X-axis endpoints */}
                <div className="mt-2 flex items-center justify-between text-[11.5px] text-pg-muted">
                  <span className="truncate">{chartData.bars[0]?.label}</span>
                  <span className="truncate">{chartData.bars[chartData.bars.length - 1]?.label}</span>
                </div>
              </div>
            </div>
          )}
          <p className="mt-3 text-[12px] text-pg-muted">{chartData.caption}</p>
        </div>
      </section>

      {/* LOWER-RIGHT PANEL: Recent Analysis Table */}
      <section className="pg-panel pg-recent-analysis flex flex-col p-6 sm:p-7" aria-labelledby="recent-analysis-heading">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="recent-analysis-heading" className="text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
            Recent Analysis
          </h2>
          <div className="relative w-full sm:w-[225px]">
            <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-pg-muted" />
            <input
              ref={searchInputRef}
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setTablePage(1);
              }}
              placeholder="Search"
              aria-label="Search analyses by summary, request ID, or type"
              className="h-10 w-full rounded-md border border-pg-border bg-white pl-9 pr-10 text-[13.5px] text-pg-text placeholder:text-pg-muted"
            />
            <span className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-pg-divider px-1 py-0.5 text-[10px] text-pg-muted">
              ⌘K
            </span>
          </div>
        </div>

        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[560px] border-collapse text-left">
            <thead>
              <tr className="h-[42px] border-b border-pg-divider text-[13px] font-medium text-pg-muted">
                {(
                  [
                    { field: 'safe_summary', label: 'Input / Summary' },
                    { field: 'input_type', label: 'Type' },
                    { field: 'risk_category', label: 'Risk' },
                    { field: 'status', label: 'Status' },
                    { field: 'generated_at', label: 'Date' },
                  ] as const
                ).map((col) => (
                  <th key={col.field} className="whitespace-nowrap px-2 py-2 font-medium first:pl-1 last:pr-1">
                    <button
                      type="button"
                      onClick={() => toggleSort(col.field)}
                      className="inline-flex items-center gap-1 hover:text-pg-text"
                    >
                      {col.label}
                      <ArrowUpDown className={`h-3 w-3 ${sortField === col.field ? 'text-pg-text' : 'opacity-50'}`} />
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {tableSlice.length === 0 ? (
                <tr>
                  <td colSpan={5} className="h-[180px] text-center text-[13.5px] text-pg-muted">
                    {search.trim()
                      ? 'No matching analyses found.'
                      : 'Completed URL, message, screenshot, and combined checks will appear here.'}
                  </td>
                </tr>
              ) : (
                tableSlice.map((rec) => (
                  <tr
                    key={rec.id}
                    onClick={() => onSelectRecord(rec)}
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' || e.key === ' ') {
                        e.preventDefault();
                        onSelectRecord(rec);
                      }
                    }}
                    className="h-[61px] cursor-pointer border-b border-pg-divider text-[13.5px] transition last:border-b-0 hover:bg-pg-subtle"
                  >
                    <td className="max-w-[240px] truncate px-2 py-2 pl-1 font-medium text-pg-text" title={rec.safe_summary}>
                      {rec.safe_summary}
                    </td>
                    <td className="px-2 py-2 text-pg-muted">{TYPE_META[rec.input_type].short}</td>
                    <td className="px-2 py-2">
                      <RiskBadge category={rec.risk_category} />
                    </td>
                    <td className="px-2 py-2">
                      <StatusPill status={rec.status} />
                    </td>
                    <td className="whitespace-nowrap px-2 py-2 pr-1 tabular-nums text-[12.5px] text-pg-muted">
                      {formatShortDate(rec.generated_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <div className="mt-auto flex flex-wrap items-center justify-between gap-3 border-t border-pg-divider pt-4">
          <div className="flex items-center gap-2 text-[13px] text-pg-muted">
            <label htmlFor="table-page-size">Show</label>
            <select
              id="table-page-size"
              value={tablePageSize}
              onChange={(e) => {
                setTablePageSize(Number(e.target.value));
                setTablePage(1);
              }}
              className="h-8 rounded-md border border-pg-border bg-white px-2 text-[13px] text-pg-text"
            >
              <option value={5}>5</option>
              <option value={10}>10</option>
              <option value={20}>20</option>
            </select>
            <span>Row</span>
          </div>

          <Pagination
            page={safeTablePage}
            totalPages={tableTotalPages}
            onChange={setTablePage}
            ariaLabel="Recent analysis table pagination"
          />
        </div>
      </section>
    </div>
  );
}
