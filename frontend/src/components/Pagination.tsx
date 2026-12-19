import { ChevronLeft, ChevronRight } from 'lucide-react';

interface PaginationProps {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  ariaLabel: string;
}

export function Pagination({ page, totalPages, onChange, ariaLabel }: PaginationProps) {
  const safeTotal = Math.max(1, totalPages);
  const pages: Array<number | '...'> = [];

  if (safeTotal <= 6) {
    for (let i = 1; i <= safeTotal; i++) pages.push(i);
  } else {
    pages.push(1);
    if (page > 3) pages.push('...');
    const start = Math.max(2, page - 1);
    const end = Math.min(safeTotal - 1, page + 1);
    for (let i = start; i <= end; i++) pages.push(i);
    if (page < safeTotal - 2) pages.push('...');
    pages.push(safeTotal);
  }

  return (
    <nav className="inline-flex items-center gap-1" aria-label={ariaLabel}>
      <button
        type="button"
        onClick={() => onChange(page - 1)}
        disabled={page <= 1}
        aria-label="Previous page"
        className="flex h-8 w-8 items-center justify-center rounded-md border border-pg-border bg-white text-pg-text transition hover:bg-pg-subtle disabled:cursor-not-allowed disabled:opacity-35"
      >
        <ChevronLeft className="h-4 w-4" strokeWidth={1.7} />
      </button>
      {pages.map((p, idx) =>
        p === '...' ? (
          <span key={`ellipsis-${idx}`} className="px-1.5 text-[13px] text-pg-muted">
            ...
          </span>
        ) : (
          <button
            key={p}
            type="button"
            onClick={() => onChange(p)}
            aria-current={p === page ? 'page' : undefined}
            className={`h-8 min-w-[32px] rounded-md px-2 text-[13px] font-medium tabular-nums transition ${
              p === page
                ? 'bg-black text-white'
                : 'text-pg-body hover:bg-pg-subtle'
            }`}
          >
            {p}
          </button>
        ),
      )}
      <button
        type="button"
        onClick={() => onChange(page + 1)}
        disabled={page >= safeTotal}
        aria-label="Next page"
        className="flex h-8 w-8 items-center justify-center rounded-md border border-pg-border bg-white text-pg-text transition hover:bg-pg-subtle disabled:cursor-not-allowed disabled:opacity-35"
      >
        <ChevronRight className="h-4 w-4" strokeWidth={1.7} />
      </button>
    </nav>
  );
}
