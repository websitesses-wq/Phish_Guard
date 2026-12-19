import { useEffect } from 'react';
import { X } from 'lucide-react';
import type { SessionRecord } from '../types/api';
import { ReportView } from './ReportView';
import { RiskBadge, StatusPill } from './RiskBadge';

interface EvidenceDrawerProps {
  record: SessionRecord | null;
  onClose: () => void;
}

export function EvidenceDrawer({ record, onClose }: EvidenceDrawerProps) {
  useEffect(() => {
    if (!record) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [record, onClose]);

  if (!record) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/30"
      role="dialog"
      aria-modal="true"
      aria-labelledby="evidence-drawer-title"
      onClick={onClose}
    >
      <div
        className="flex h-full w-full max-w-[760px] flex-col bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-pg-divider px-6 py-4">
          <div>
            <h2 id="evidence-drawer-title" className="text-[18px] font-semibold text-pg-text">
              Analysis Evidence Report
            </h2>
            <p className="text-[12px] text-pg-muted">
              {record.request_id} · {new Date(record.generated_at).toLocaleString()}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close report"
            className="flex h-9 w-9 items-center justify-center rounded-md border border-pg-border hover:bg-pg-subtle"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          {record.response ? (
            <ReportView report={record.response} />
          ) : (
            <div className="space-y-4">
              <div className="rounded-row border border-pg-border bg-pg-card p-4">
                <div className="flex items-center gap-2">
                  <RiskBadge category={record.risk_category} />
                  <StatusPill status={record.status} />
                  <span className="text-[12px] uppercase text-pg-muted">{record.input_type}</span>
                </div>
                <p className="mt-2 text-[15px] font-semibold text-pg-text">{record.safe_summary}</p>
                <p className="mt-1 text-[13px] text-pg-muted">
                  This saved record contains minimal redacted metadata only (raw URLs, message text, and images are not persisted).
                </p>
              </div>
              {record.evidence_preview && record.evidence_preview.length > 0 && (
                <div className="rounded-row border border-pg-border bg-white p-4">
                  <h3 className="text-[14px] font-semibold text-pg-text">Saved Evidence Summaries</h3>
                  <ul className="mt-2.5 space-y-2">
                    {record.evidence_preview.map((ev, i) => (
                      <li key={i} className="rounded-row bg-pg-subtle px-3 py-2 text-[13px] text-pg-body">
                        <span className="font-medium text-pg-text">[{ev.source_module}]</span> {ev.safe_summary}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
