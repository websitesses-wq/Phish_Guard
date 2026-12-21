import { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, GraduationCap, RotateCcw, XCircle } from 'lucide-react';
import { api, ApiError } from '../api/client';
import type { SimulatorGrade, SimulatorOption, SimulatorProgress, SimulatorScenario } from '../types/api';

function getSessionKey(): string {
  const keyName = 'pg_sim_session_key';
  try {
    let existing = localStorage.getItem(keyName);
    if (!existing) {
      existing = `sess_${Math.random().toString(36).slice(2, 12)}`;
      localStorage.setItem(keyName, existing);
    }
    return existing;
  } catch {
    return `sess_${Math.random().toString(36).slice(2, 12)}`;
  }
}

export function Simulator({ saveHistory }: { saveHistory: boolean }) {
  const [scenarios, setScenarios] = useState<SimulatorScenario[]>([]);
  const [signals, setSignals] = useState<SimulatorOption[]>([]);
  const [actions, setActions] = useState<SimulatorOption[]>([]);
  const [note, setNote] = useState('');
  const [index, setIndex] = useState(0);
  const [chosenSignals, setChosenSignals] = useState<string[]>([]);
  const [chosenAction, setChosenAction] = useState('');
  const [grade, setGrade] = useState<SimulatorGrade | null>(null);
  const [progress, setProgress] = useState<SimulatorProgress | null>(null);
  const [localScores, setLocalScores] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api
      .listScenarios()
      .then((d) => {
        if (!active) return;
        setScenarios(d.scenarios);
        setSignals(d.signal_options);
        setActions(d.action_options);
        setNote(d.note);
        setLoading(false);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof ApiError ? err.message : 'Could not load simulator scenarios.');
        setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  const current = scenarios[index];

  const toggleSignal = (id: string) => {
    setChosenSignals((prev) => {
      if (id === 'none_safe') {
        return prev.includes('none_safe') ? [] : ['none_safe'];
      }
      const withoutNone = prev.filter((x) => x !== 'none_safe');
      return withoutNone.includes(id) ? withoutNone.filter((x) => x !== id) : [...withoutNone, id];
    });
  };

  const handleSubmit = async () => {
    if (!current) return;
    if (!chosenAction) {
      setError('Choose the safest next action before submitting.');
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.submitAttempt({
        scenario_id: current.id,
        selected_signals: chosenSignals,
        selected_action: chosenAction,
        session_key: getSessionKey(),
        save_progress: saveHistory,
      });
      setGrade(res.result);
      setLocalScores((prev) => ({
        ...prev,
        [current.id]: Math.max(prev[current.id] ?? 0, res.result.score),
      }));
      if (res.progress) setProgress(res.progress);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Submission failed.');
    } finally {
      setSubmitting(false);
    }
  };

  const goScenario = (idx: number) => {
    setIndex(idx);
    setChosenSignals([]);
    setChosenAction('');
    setGrade(null);
    setError(null);
  };

  const totalScore = progress?.total_score ?? Object.values(localScores).reduce((a, b) => a + b, 0);
  const completedCount = progress?.unique_scenarios_completed ?? Object.keys(localScores).length;

  const signalLabel = (id: string) => signals.find((s) => s.id === id)?.label ?? id;
  const actionLabel = (id: string) => actions.find((a) => a.id === id)?.label ?? id;

  if (loading) {
    return (
      <section className="pg-panel p-8 text-[14px] text-pg-muted">
        Loading awareness scenarios…
      </section>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[300px_minmax(0,1fr)]">
      {/* Scenario list sidebar */}
      <aside className="pg-panel p-5">
        <h2 className="flex items-center gap-2 text-[17px] font-semibold text-pg-text">
          <GraduationCap className="h-5 w-5" strokeWidth={1.6} />
          Scenarios
        </h2>
        <div className="mt-3 rounded-row border border-pg-divider bg-pg-subtle p-3 text-[13px]">
          <div className="flex justify-between">
            <span className="text-pg-muted">Completed</span>
            <strong className="tabular-nums text-pg-text">
              {completedCount} / {scenarios.length}
            </strong>
          </div>
          <div className="mt-1 flex justify-between">
            <span className="text-pg-muted">Score</span>
            <strong className="tabular-nums text-pg-text">
              {totalScore} / {scenarios.length * 100}
            </strong>
          </div>
          <p className="mt-1.5 text-[11px] text-pg-muted">
            {saveHistory
              ? 'Minimal scenario scores saved in SQLite (opt-in active).'
              : 'Session-only score tracking (history opt-in is off).'}
          </p>
        </div>

        <ul className="mt-4 space-y-1.5">
          {scenarios.map((sc, i) => {
            const scScore = progress?.scenario_scores[sc.id] ?? localScores[sc.id];
            const active = i === index;
            return (
              <li key={sc.id}>
                <button
                  type="button"
                  onClick={() => goScenario(i)}
                  className={`flex w-full items-center justify-between gap-2 rounded-row px-3 py-2 text-left text-[13px] transition ${
                    active ? 'bg-black text-white' : 'text-pg-body hover:bg-pg-subtle'
                  }`}
                >
                  <span className="truncate">{i + 1}. {sc.title}</span>
                  {scScore !== undefined && (
                    <span className={`shrink-0 tabular-nums text-[11px] ${active ? 'text-white/85' : 'text-pg-muted'}`}>
                      {scScore}
                    </span>
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      </aside>

      {/* Active scenario card */}
      <section className="pg-panel p-6 sm:p-8">
        {current && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex items-center gap-2 text-[12px] text-pg-muted">
                  <span className="uppercase tracking-wide">{current.channel}</span>
                  <span>·</span>
                  <span>{current.difficulty}</span>
                </div>
                <h1 className="mt-1 text-[22px] font-semibold tracking-[-0.015em] text-pg-text">
                  {current.title}
                </h1>
              </div>
              <span className="rounded-full border border-pg-border bg-pg-card px-2.5 py-1 text-[11.5px] text-pg-muted">
                Fictional scenario
              </span>
            </div>

            <div className="rounded-row border border-pg-border bg-pg-subtle p-4">
              <pre className="whitespace-pre-wrap font-sans text-[14.5px] leading-relaxed text-pg-text">
                {current.prompt}
              </pre>
            </div>

            {/* Warning sign checkboxes */}
            <div>
              <h2 className="text-[14px] font-semibold text-pg-text">
                1. Which warning signs appear in this scenario? (select all that apply)
              </h2>
              <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {signals.map((opt) => {
                  const checked = chosenSignals.includes(opt.id);
                  return (
                    <label
                      key={opt.id}
                      className={`flex cursor-pointer items-center gap-2.5 rounded-row border px-3 py-2.5 text-[13px] transition ${
                        checked ? 'border-[#1E1E1E] bg-pg-subtle font-medium text-pg-text' : 'border-pg-border bg-white text-pg-body hover:bg-pg-card'
                      }`}
                    >
                      <input
                        type="checkbox"
                        checked={checked}
                        disabled={Boolean(grade)}
                        onChange={() => toggleSignal(opt.id)}
                        className="h-4 w-4 accent-black"
                      />
                      <span>{opt.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            {/* Action choice */}
            <div>
              <h2 className="text-[14px] font-semibold text-pg-text">
                2. What is the safest response?
              </h2>
              <div className="mt-2.5 space-y-2">
                {actions.map((opt) => {
                  const selected = chosenAction === opt.id;
                  return (
                    <label
                      key={opt.id}
                      className={`flex cursor-pointer items-center gap-2.5 rounded-row border px-3 py-2.5 text-[13px] transition ${
                        selected ? 'border-[#1E1E1E] bg-pg-subtle font-medium text-pg-text' : 'border-pg-border bg-white text-pg-body hover:bg-pg-card'
                      }`}
                    >
                      <input
                        type="radio"
                        name="safe-action"
                        checked={selected}
                        disabled={Boolean(grade)}
                        onChange={() => setChosenAction(opt.id)}
                        className="h-4 w-4 accent-black"
                      />
                      <span>{opt.label}</span>
                    </label>
                  );
                })}
              </div>
            </div>

            {error && (
              <div role="alert" className="rounded-row border border-[#E5B8B8] bg-pg-high-bg px-3.5 py-2.5 text-[13px] text-pg-high">
                {error}
              </div>
            )}

            {!grade ? (
              <div className="flex items-center justify-between gap-3 border-t border-pg-divider pt-4">
                <p className="text-[12px] text-pg-muted">{note}</p>
                <button
                  type="button"
                  onClick={handleSubmit}
                  disabled={submitting}
                  className="h-10 shrink-0 rounded-md bg-black px-5 text-[13.5px] font-medium text-white hover:bg-[#2a2a2a] disabled:opacity-50"
                >
                  {submitting ? 'Checking…' : 'Submit Answer'}
                </button>
              </div>
            ) : (
              <div className="rounded-row border border-pg-border bg-pg-card p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {grade.correct ? (
                      <CheckCircle2 className="h-5 w-5 text-pg-low" />
                    ) : (
                      <XCircle className="h-5 w-5 text-pg-medium" />
                    )}
                    <span className="text-[15px] font-semibold text-pg-text">
                      {grade.correct ? 'Exact match!' : grade.action_correct ? 'Right action — review warning signs' : 'Review the warning signs and recommended action'}
                    </span>
                  </div>
                  <span className="tabular-nums text-[15px] font-semibold text-pg-text">
                    Score: {grade.score} / 100
                  </span>
                </div>

                <p className="text-[13.5px] leading-relaxed text-pg-body">{grade.explanation}</p>

                <div className="grid grid-cols-1 gap-3 text-[12.5px] sm:grid-cols-2">
                  <div className="rounded-row bg-white p-3 border border-pg-divider">
                    <p className="font-semibold text-pg-text">Expected signals</p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4 text-pg-muted">
                      {grade.expected_signals.map((id) => (
                        <li key={id}>{signalLabel(id)}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="rounded-row bg-white p-3 border border-pg-divider">
                    <p className="font-semibold text-pg-text">Safest action</p>
                    <p className="mt-1 text-pg-muted">{actionLabel(grade.expected_action)}</p>
                  </div>
                </div>

                <div className="flex justify-end gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => goScenario(index)}
                    className="inline-flex h-9 items-center gap-1.5 rounded-md border border-pg-border bg-white px-3.5 text-[13px] font-medium hover:bg-pg-subtle"
                  >
                    <RotateCcw className="h-3.5 w-3.5" /> Retry
                  </button>
                  {index < scenarios.length - 1 && (
                    <button
                      type="button"
                      onClick={() => goScenario(index + 1)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-md bg-black px-4 text-[13px] font-medium text-white hover:bg-[#2a2a2a]"
                    >
                      Next scenario <ArrowRight className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </section>
    </div>
  );
}
