import type { ModuleStatus, RiskCategory } from '../types/api';

const RISK_STYLES: Record<RiskCategory, { bg: string; fg: string; dot: string; label: string }> = {
  LOW: { bg: '#EAF5EE', fg: '#2F895B', dot: '#2F895B', label: 'LOW' },
  MEDIUM: { bg: '#FFF3DF', fg: '#B87924', dot: '#B87924', label: 'MEDIUM' },
  HIGH: { bg: '#F9EAEA', fg: '#BD4A4A', dot: '#BD4A4A', label: 'HIGH' },
};

export function RiskBadge({ category }: { category: RiskCategory }) {
  const s = RISK_STYLES[category];
  return (
    <span
      className="inline-flex h-[23px] items-center gap-1.5 rounded-full px-2.5 text-[11px] font-semibold tracking-wide"
      style={{ backgroundColor: s.bg, color: s.fg }}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: s.dot }} aria-hidden="true" />
      {s.label}
    </span>
  );
}

const STATUS_LABELS: Record<string, { label: string; bg: string; fg: string }> = {
  completed: { label: 'Completed', bg: '#EAF5EE', fg: '#2F895B' },
  partial: { label: 'Partial result', bg: '#FFF3DF', fg: '#B87924' },
  not_requested: { label: 'Not requested', bg: '#F2F3F6', fg: '#686B72' },
  not_checked: { label: 'Not checked', bg: '#F2F3F6', fg: '#686B72' },
  unavailable: { label: 'Unavailable', bg: '#EEF3FC', fg: '#477BC6' },
  failed: { label: 'Failed', bg: '#F9EAEA', fg: '#BD4A4A' },
  malicious: { label: 'Malicious', bg: '#F9EAEA', fg: '#BD4A4A' },
  no_result: { label: 'No record', bg: '#EEF3FC', fg: '#477BC6' },
  available: { label: 'Available', bg: '#EAF5EE', fg: '#2F895B' },
};

export function StatusPill({ status }: { status: ModuleStatus | string }) {
  const s = STATUS_LABELS[status] ?? { label: status, bg: '#EEF3FC', fg: '#477BC6' };
  return (
    <span
      className="inline-flex h-[23px] items-center gap-1.5 rounded-full px-2.5 text-[11.5px] font-medium whitespace-nowrap"
      style={{ backgroundColor: s.bg, color: s.fg }}
    >
      <span className="h-1.5 w-1.5 rounded-full" style={{ backgroundColor: s.fg }} aria-hidden="true" />
      {s.label}
    </span>
  );
}
