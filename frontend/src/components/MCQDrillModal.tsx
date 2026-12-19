import { CheckCircle2, Clock, HelpCircle, X, XCircle } from 'lucide-react';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { LoadingState } from './State';
import { api } from '../services/api';

interface MCQQuestion {
  question_id: string;
  section: string;
  topic: string;
  difficulty: string;
  question: string;
  options: string[];
}

interface GradedMCQItem {
  question_id: string;
  topic: string;
  is_correct: boolean;
  selected_index: number;
  correct_index: number;
  explanation: string;
}

interface Props {
  open: boolean;
  planId: string;
  taskId: string | null;
  itemId?: string | null;
  onClose: () => void;
  onCompleted: (summaryText: string) => void;
}

export function MCQDrillModal({
  open,
  planId,
  taskId,
  itemId,
  onClose,
  onCompleted,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [questions, setQuestions] = useState<MCQQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [submitting, setSubmitting] = useState(false);
  const [graded, setGraded] = useState<{
    correct_count: number;
    total_count: number;
    score_pct: number;
    results: GradedMCQItem[];
    updated_skills: Array<{ topic: string; prior_mastery: number; new_mastery: number }>;
  } | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !taskId || !planId) return;
    let active = true;
    setLoading(true);
    setError(null);
    setGraded(null);
    setAnswers({});
    setElapsedSeconds(0);

    api
      .get(`/api/plans/${planId}/days/${taskId}/mcq`)
      .then((res) => {
        if (!active) return;
        setQuestions(res.data?.questions || []);
      })
      .catch((err) => {
        if (!active) return;
        setError(err?.response?.data?.detail || 'Failed to load MCQ quiz.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [open, planId, taskId]);

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    return () => {
      document.body.style.overflow = prevOverflow;
    };
  }, [open]);

  useEffect(() => {
    if (!open || graded) return;
    const id = window.setInterval(() => setElapsedSeconds((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [open, graded]);

  if (!open || !taskId) return null;

  async function handleSubmit() {
    const formatted = questions
      .filter((q) => answers[q.question_id] !== undefined)
      .map((q) => ({ question_id: q.question_id, selected_index: answers[q.question_id] }));

    if (formatted.length < questions.length) {
      setError(`Please answer all ${questions.length} questions before submitting.`);
      return;
    }

    try {
      setSubmitting(true);
      setError(null);
      const res = await api.post(`/api/plans/${planId}/days/${taskId}/mcq/submit`, {
        item_id: itemId || `${taskId}-mcq`,
        time_spent_seconds: Math.max(15, elapsedSeconds),
        answers: formatted,
      });
      setGraded(res.data);
      const skText = (res.data.updated_skills || [])
        .map((s: any) => `${s.topic}: ${Math.round(s.prior_mastery * 100)}% → ${Math.round(s.new_mastery * 100)}%`)
        .join(' • ');
      onCompleted(
        `MCQ Quiz Completed: ${res.data.correct_count}/${res.data.total_count} (${res.data.score_pct}%)${
          skText ? ` • ${skText}` : ''
        }`,
      );
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to grade MCQ quiz.');
    } finally {
      setSubmitting(false);
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[100] bg-[#08090C]/95 backdrop-blur-xl text-zinc-100 flex flex-col">
      <header className="h-16 border-b border-white/[0.06] bg-[#08090C]/90 backdrop-blur-xl px-6 flex items-center justify-between shrink-0">
        <div className="flex items-center gap-2.5">
          <HelpCircle className="h-4 w-4 text-[#A78BFA]" />
          <h2 className="text-base font-medium text-zinc-100 font-display">Daily CS Fundamentals &amp; Aptitude MCQ Drill</h2>
        </div>
        <div className="flex items-center gap-3">
          <span className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-white/[0.04] border border-white/[0.08] font-mono text-xs text-[#C4B5FD] tabular-nums">
            <Clock className="h-3.5 w-3.5" />
            {String(Math.floor(elapsedSeconds / 60)).padStart(2, '0')}:
            {String(elapsedSeconds % 60).padStart(2, '0')}
          </span>
          <button
            onClick={onClose}
            className="secondary-btn text-xs py-1.5 px-3 flex items-center gap-1"
          >
            <X className="h-4 w-4" /> Close
          </button>
        </div>
      </header>

      <div className="flex-1 overflow-y-auto p-6 max-w-4xl w-full mx-auto space-y-5">
        {error && (
          <div className="rounded-2xl border border-rose-500/20 bg-rose-500/10 p-3.5 text-xs text-rose-300">
            {error}
          </div>
        )}

        {graded && (
          <div className="rounded-3xl border border-emerald-500/20 bg-emerald-500/10 p-6 space-y-2.5">
            <div className="flex items-center justify-between">
              <div className="text-base font-medium text-white flex items-center gap-2 font-display">
                <CheckCircle2 className="h-5 w-5 text-emerald-400" />
                Score: {graded.correct_count} / {graded.total_count} ({graded.score_pct}%)
              </div>
              <button onClick={onClose} className="primary-btn text-xs py-1.5 px-4">
                Back to Plan
              </button>
            </div>
            {graded.updated_skills.length > 0 && (
              <div className="flex flex-wrap gap-2 pt-1">
                {graded.updated_skills.map((sk) => (
                  <span
                    key={sk.topic}
                    className="px-2.5 py-1 rounded-lg bg-[#08090C]/80 border border-emerald-500/25 text-xs font-mono text-emerald-300"
                  >
                    {sk.topic}: {Math.round(sk.prior_mastery * 100)}% → {Math.round(sk.new_mastery * 100)}%
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {loading ? (
          <LoadingState label="Loading curated MCQs..." />
        ) : (
          <div className="space-y-4">
            {questions.map((q, idx) => {
              const resItem = graded?.results.find((r) => r.question_id === q.question_id);
              return (
                <div key={q.question_id} className="rounded-3xl bg-white/[0.02] border border-white/[0.06] p-6 space-y-3.5">
                  <div className="flex items-center justify-between gap-2 text-xs">
                    <span className="font-mono text-[#C4B5FD]">
                      Q{idx + 1} • {q.topic} ({q.section === 'aptitude' ? 'Aptitude' : 'CS Core'})
                    </span>
                    <span className="px-2.5 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono">
                      {q.difficulty}
                    </span>
                  </div>
                  <p className="text-sm font-medium text-zinc-100 leading-relaxed">{q.question}</p>
                  <div className="space-y-2">
                    {q.options.map((opt, optIdx) => {
                      const selected = answers[q.question_id] === optIdx;
                      const isCorrectOpt = resItem && resItem.correct_index === optIdx;
                      const isWrongSelected = resItem && selected && !resItem.is_correct;
                      return (
                        <button
                          key={optIdx}
                          type="button"
                          disabled={Boolean(graded)}
                          onClick={() => setAnswers((prev) => ({ ...prev, [q.question_id]: optIdx }))}
                          className={`w-full text-left px-4 py-3 rounded-2xl border text-xs transition-all flex items-center justify-between ${
                            isCorrectOpt
                              ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-200'
                              : isWrongSelected
                              ? 'bg-rose-500/15 border-rose-500/40 text-rose-200'
                              : selected
                              ? 'bg-[#8B5CF6]/15 border-[#8B5CF6]/50 text-white'
                              : 'bg-white/[0.03] border-white/[0.06] text-zinc-300 hover:bg-white/[0.05] hover:border-white/[0.12]'
                          }`}
                        >
                          <span>{opt}</span>
                          {isCorrectOpt && <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />}
                          {isWrongSelected && <XCircle className="h-4 w-4 text-rose-400 shrink-0" />}
                        </button>
                      );
                    })}
                  </div>
                  {resItem?.explanation && (
                    <div className="rounded-xl bg-white/[0.03] border border-white/[0.06] p-3.5 text-xs text-zinc-300">
                      <b className="text-[#C4B5FD]">Explanation:</b> {resItem.explanation}
                    </div>
                  )}
                </div>
              );
            })}

            {!graded && questions.length > 0 && (
              <div className="flex justify-end pt-2">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={handleSubmit}
                  className="primary-btn text-xs py-2.5 px-6"
                >
                  {submitting ? 'Grading...' : 'Submit MCQ Quiz & Update Skills'}
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>,
    document.body,
  );
}
