import {
  CheckCircle2,
  Clock,
  Code2,
  ExternalLink,
  Maximize2,
  Play,
  Plus,
  Terminal,
  X,
  XCircle,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import { LoadingState } from './State';
import { api } from '../services/api';
import {
  CODE_LANGUAGE_OPTIONS,
  CodeLanguage,
  handleCodeEditorKeyDown,
} from '../utils/codeEditor';

const ERROR_TAG_OPTIONS = ['Time Complexity', 'Edge Cases', 'Wrong Approach', 'Implementation Bug'];

interface SampleCase {
  input: string;
  expected_output: string;
}

interface ProblemDetailPayload {
  question_id: string;
  question_type?: 'coding' | 'mcq' | string;
  title: string;
  difficulty: string;
  topics: string[];
  companies: string[];
  leetcode_url?: string | null;
  has_executable_tests: boolean;
  description: string;
  constraints: string[];
  options?: string[];
  starter_code: Record<string, string>;
  visible_test_cases: SampleCase[];
}

interface Props {
  open: boolean;
  questionId: string | null;
  planId?: string;
  planItemId?: string;
  onClose: () => void;
  onSubmitted: (summaryText: string, data: any) => void;
}

export function ProblemSolverModal({
  open,
  questionId,
  planId,
  planItemId,
  onClose,
  onSubmitted,
}: Props) {
  const [loading, setLoading] = useState(false);
  const [problem, setProblem] = useState<ProblemDetailPayload | null>(null);
  const [language, setLanguage] = useState<CodeLanguage>('python');
  const [codeByLang, setCodeByLang] = useState<Record<string, string>>({});
  const [sampleCases, setSampleCases] = useState<SampleCase[]>([]);
  const [runningCode, setRunningCode] = useState(false);
  const [runOutput, setRunOutput] = useState<any>(null);
  const [submitting, setSubmitting] = useState(false);
  const [selectedErrorTag, setSelectedErrorTag] = useState<string>('');
  const [selectedMcqIdx, setSelectedMcqIdx] = useState<number | null>(null);
  const [mcqSubmission, setMcqSubmission] = useState<{
    summary: string;
    data: any;
    correct: boolean;
    correct_index?: number;
    explanation?: string;
    skillChanges?: string;
  } | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    if (!open || !questionId) return;
    let active = true;
    setLoading(true);
    setLoadError(null);
    setRunOutput(null);
    setSelectedErrorTag('');
    setSelectedMcqIdx(null);
    setMcqSubmission(null);
    setElapsedSeconds(0);

    api
      .get<ProblemDetailPayload>(`/api/recommendations/${questionId}/problem`)
      .then((res) => {
        if (!active) return;
        const data = res.data;
        setProblem(data);
        setLanguage('python');
        setCodeByLang(data.starter_code || {});
        setSampleCases(
          data.visible_test_cases?.length
            ? data.visible_test_cases
            : [],
        );
      })
      .catch((err) => {
        if (!active) return;
        setLoadError(err?.response?.data?.detail || 'Failed to load coding problem specification.');
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [open, questionId]);

  useEffect(() => {
    if (!open) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const id = window.setInterval(() => setElapsedSeconds((s) => s + 1), 1000);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.clearInterval(id);
    };
  }, [open]);

  if (!open || !questionId) return null;

  async function handleRunSampleTests() {
    if (!problem) return;
    try {
      setRunningCode(true);
      setRunOutput(null);
      const res = await api.post('/api/recommendations/run-code', {
        question_id: problem.question_id,
        code: codeByLang[language] || '',
        language,
        ...(problem.has_executable_tests
          ? {}
          : {
              custom_test_cases: sampleCases.map((tc) => ({
                input: tc.input,
                expected_output: tc.expected_output,
              })),
            }),
      });
      setRunOutput(res.data);
    } catch (err: any) {
      setRunOutput({
        status: 'Execution Error',
        details: [{ passed: false, status: 'Error', stderr: err?.response?.data?.detail || 'Sandbox execution failed' }],
      });
    } finally {
      setRunningCode(false);
    }
  }

  async function handleSubmit(explicitOutcome?: boolean) {
    if (!problem) return;
    if (problem.question_type === 'mcq' && selectedMcqIdx === null) {
      setLoadError('Please select an answer option first.');
      return;
    }
    try {
      setSubmitting(true);
      setLoadError(null);
      const res = await api.post(`/api/recommendations/${problem.question_id}/submit-attempt`, {
        code: codeByLang[language] || '',
        language,
        ...(problem.question_type === 'mcq' && selectedMcqIdx !== null ? { selected_index: selectedMcqIdx } : {}),
        time_spent_seconds: Math.max(10, elapsedSeconds),
        ...(explicitOutcome !== undefined ? { marked_solved: explicitOutcome } : {}),
        error_tags: selectedErrorTag ? [selectedErrorTag] : [],
        ...(planId ? { plan_id: planId } : {}),
        ...(planItemId ? { plan_item_id: planItemId } : {}),
      });
      const data = res.data;
      const skillChanges = (data.updated_skills || [])
        .map((s: any) => `${s.topic}: ${Math.round(s.prior_mastery * 100)}% → ${Math.round(s.new_mastery * 100)}%`)
        .join(' • ');
      const newElo = data.elo_update?.overall?.new_rating;
      const summary = `${data.correct ? 'Solved' : 'Attempted'}: ${problem.title} (${data.verdict})${
        skillChanges ? ` • ${skillChanges}` : ''
      }${newElo ? ` • Elo ${Math.round(newElo)}` : ''}`;

      if (problem.question_type === 'mcq' && data.mcq_feedback) {
        setMcqSubmission({
          summary,
          data,
          correct: Boolean(data.correct),
          correct_index: data.mcq_feedback.correct_index,
          explanation: data.mcq_feedback.explanation,
          skillChanges,
        });
        return;
      }
      onSubmitted(summary, data);
    } catch (err: any) {
      setLoadError(err?.response?.data?.detail || 'Failed to submit problem attempt.');
    } finally {
      setSubmitting(false);
    }
  }

  return createPortal(
    <div className="fixed inset-0 z-[100] bg-[#08090C] text-zinc-100 flex flex-col">
      {/* Fullscreen IDE Header */}
      <header className="h-14 border-b border-white/[0.06] bg-[#08090C]/90 backdrop-blur-xl px-4 sm:px-6 flex items-center justify-between gap-4 shrink-0">
        <div className="flex items-center gap-3 min-w-0">
          <div className="p-1.5 rounded-lg bg-[#8B5CF6]/15 border border-[#8B5CF6]/30 text-[#C4B5FD] shrink-0">
            <Code2 className="h-4 w-4" />
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h2 className="text-sm sm:text-base font-medium text-zinc-100 font-display truncate">
                {problem?.title || 'Problem Workspace'}
              </h2>
              {problem?.difficulty && (
                <span
                  className={`px-2 py-0.5 rounded-md border text-[10px] font-mono shrink-0 ${
                    problem.difficulty === 'Easy'
                      ? 'border-emerald-500/20 bg-emerald-500/10 text-emerald-300'
                      : problem.difficulty === 'Hard'
                      ? 'border-rose-500/20 bg-rose-500/10 text-rose-300'
                      : 'border-amber-500/20 bg-amber-500/10 text-amber-300'
                  }`}
                >
                  {problem.difficulty}
                </span>
              )}
              <span className="hidden md:inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[10px] font-mono text-zinc-400">
                <Maximize2 className="h-2.5 w-2.5" /> Fullscreen Workspace
              </span>
            </div>
          </div>
        </div>

        <div className="flex items-center gap-3 shrink-0">
          <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-xl bg-white/[0.04] border border-white/[0.08] font-mono text-xs text-[#C4B5FD] tabular-nums">
            <Clock className="h-3.5 w-3.5" />
            {String(Math.floor(elapsedSeconds / 60)).padStart(2, '0')}:
            {String(elapsedSeconds % 60).padStart(2, '0')}
          </div>
          {problem?.leetcode_url && (
            <a
              href={problem.leetcode_url}
              target="_blank"
              rel="noreferrer"
              className="hidden sm:inline-flex items-center gap-1 px-3 py-1.5 rounded-xl bg-white/[0.04] border border-white/[0.08] text-xs font-medium text-zinc-300 hover:text-white"
            >
              <ExternalLink className="h-3.5 w-3.5" /> LeetCode
            </a>
          )}
          <button
            type="button"
            onClick={onClose}
            className="secondary-btn text-xs py-1.5 px-3 flex items-center gap-1.5"
          >
            <X className="h-4 w-4" /> Close
          </button>
        </div>
      </header>

      {/* Main Split Workspace */}
      {loading ? (
        <div className="flex-1 grid place-items-center">
          <LoadingState label="Loading fullscreen workspace..." />
        </div>
      ) : problem?.question_type === 'mcq' ? (
        <div className="flex-1 overflow-y-auto bg-[#0B0D12] p-6 sm:p-10">
          <div className="max-w-3xl mx-auto space-y-6 rounded-3xl border border-white/[0.08] bg-white/[0.02] p-6 sm:p-8">
            <div className="flex flex-wrap items-center gap-2">
              {problem.topics.map((t) => (
                <span
                  key={t}
                  className="px-2.5 py-0.5 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[11px] font-mono text-[#C4B5FD]"
                >
                  {t}
                </span>
              ))}
              {problem.companies.map((c) => (
                <span
                  key={c}
                  className="px-2.5 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[11px] font-mono text-zinc-300"
                >
                  {c}
                </span>
              ))}
            </div>

            {loadError && (
              <div className="rounded-2xl border border-rose-500/20 bg-rose-500/10 p-3.5 text-xs text-rose-300">
                {loadError}
              </div>
            )}

            <p className="text-base sm:text-lg text-zinc-100 leading-relaxed whitespace-pre-wrap">
              {problem.description}
            </p>

            <div className="space-y-3">
              {(problem.options || []).map((opt, idx) => {
                const isSelected = selectedMcqIdx === idx;
                const isSubmitted = Boolean(mcqSubmission);
                const isRightOption = isSubmitted && mcqSubmission?.correct_index === idx;
                const isWrongChoice = isSubmitted && isSelected && !isRightOption;
                return (
                  <button
                    key={idx}
                    type="button"
                    disabled={isSubmitted}
                    onClick={() => setSelectedMcqIdx(idx)}
                    className={`w-full text-left rounded-2xl border px-4 py-3.5 text-sm transition flex items-start gap-3 ${
                      isRightOption
                        ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-100'
                        : isWrongChoice
                        ? 'border-rose-500/50 bg-rose-500/15 text-rose-100'
                        : isSelected
                        ? 'border-[#8B5CF6] bg-[#8B5CF6]/15 text-white'
                        : 'border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.06]'
                    }`}
                  >
                    <span className="font-mono text-xs px-2 py-0.5 rounded-md bg-white/[0.06] text-zinc-300 shrink-0">
                      {String.fromCharCode(65 + idx)}
                    </span>
                    <span className="leading-relaxed">{opt}</span>
                  </button>
                );
              })}
            </div>

            {mcqSubmission && (
              <div
                className={`rounded-2xl border p-4 space-y-2 text-xs leading-relaxed ${
                  mcqSubmission.correct
                    ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-100'
                    : 'border-amber-500/30 bg-amber-500/10 text-amber-100'
                }`}
              >
                <div className="font-semibold text-sm flex items-center gap-2">
                  {mcqSubmission.correct ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <XCircle className="h-4 w-4 text-rose-400" />
                  )}
                  <span>{mcqSubmission.correct ? 'Correct Answer!' : 'Incorrect — Review Concept'}</span>
                </div>
                {mcqSubmission.explanation && <p className="text-zinc-200">{mcqSubmission.explanation}</p>}
                {mcqSubmission.skillChanges && (
                  <div className="font-mono text-[11px] text-emerald-300 pt-1">
                    Updated Skill: {mcqSubmission.skillChanges}
                  </div>
                )}
              </div>
            )}

            <div className="flex justify-end gap-3 pt-2 border-t border-white/[0.06]">
              {!mcqSubmission ? (
                <button
                  type="button"
                  disabled={submitting || selectedMcqIdx === null}
                  onClick={() => handleSubmit()}
                  className="primary-btn text-xs py-2.5 px-5 flex items-center gap-1.5 disabled:opacity-50"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  {submitting ? 'Submitting...' : 'Submit Answer & Update Skills'}
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => onSubmitted(mcqSubmission.summary, mcqSubmission.data)}
                  className="primary-btn text-xs py-2.5 px-5 flex items-center gap-1.5"
                >
                  <CheckCircle2 className="h-4 w-4" /> Done &amp; Refresh Recommendations
                </button>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-[44%_56%]">
          {/* Left Pane: Problem Description & Sample Test Cases */}
          <div className="border-r border-white/[0.06] bg-[#0B0D12] p-5 sm:p-6 overflow-y-auto space-y-5">
            {loadError && (
              <div className="rounded-2xl border border-rose-500/20 bg-rose-500/10 p-3.5 text-xs text-rose-300">
                {loadError}
              </div>
            )}

            {problem && (
              <>
                <div className="flex flex-wrap gap-1.5">
                  {problem.topics.map((t) => (
                    <span
                      key={t}
                      className="px-2.5 py-0.5 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[11px] font-mono text-[#C4B5FD]"
                    >
                      {t}
                    </span>
                  ))}
                  {problem.companies.slice(0, 4).map((c) => (
                    <span
                      key={c}
                      className="px-2.5 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[11px] capitalize text-zinc-300"
                    >
                      {c}
                    </span>
                  ))}
                </div>

                <div>
                  <h3 className="text-[11px] font-mono uppercase tracking-widest text-zinc-500 mb-2">
                    Problem Statement
                  </h3>
                  <p className="text-sm text-zinc-200 whitespace-pre-wrap leading-relaxed font-light">
                    {problem.description}
                  </p>
                </div>

                {problem.constraints.length > 0 && (
                  <div>
                    <h3 className="text-[11px] font-mono uppercase tracking-widest text-zinc-500 mb-2">
                      Constraints
                    </h3>
                    <ul className="space-y-1 text-xs font-mono text-zinc-300 list-disc pl-4">
                      {problem.constraints.map((c, idx) => (
                        <li key={idx}>{c}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Sample Test Cases Panel */}
                <div className="space-y-3 pt-3 border-t border-white/[0.06]">
                  <div className="flex items-center justify-between">
                    <h3 className="text-[11px] font-mono uppercase tracking-widest text-zinc-400">
                      Sample Input &amp; Expected Output Test Cases
                    </h3>
                    {!problem.has_executable_tests && (
                      <button
                        type="button"
                        onClick={() =>
                          setSampleCases((prev) => [...prev, { input: '', expected_output: '' }])
                        }
                        className="text-[11px] text-[#C4B5FD] hover:text-white font-medium flex items-center gap-1"
                      >
                        <Plus className="h-3 w-3" /> Add Custom Test Case
                      </button>
                    )}
                  </div>

                  {sampleCases.length === 0 && (
                    <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-3.5 text-xs text-zinc-400">
                      No built-in sample test cases for this problem title. Click <b className="text-[#C4B5FD]">+ Add Custom Test Case</b> above to test your Python, JavaScript, Java, C++, or C code against sample input &amp; expected output.
                    </div>
                  )}

                  <div className="space-y-2.5">
                    {sampleCases.map((tc, idx) => {
                      const runDetail = runOutput?.details?.[idx];
                      return (
                        <div
                          key={idx}
                          className={`rounded-2xl border p-4 font-mono text-xs space-y-2.5 ${
                            runDetail
                              ? runDetail.passed
                                ? 'bg-emerald-500/[0.06] border-emerald-500/30'
                                : 'bg-rose-500/[0.06] border-rose-500/30'
                              : 'bg-white/[0.03] border-white/[0.06]'
                          }`}
                        >
                          <div className="flex items-center justify-between">
                            <span className="text-[11px] font-medium text-zinc-300">
                              Sample Case #{idx + 1}
                            </span>
                            {runDetail && (
                              <span
                                className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-medium ${
                                  runDetail.passed
                                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                                    : 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                                }`}
                              >
                                {runDetail.passed ? (
                                  <>
                                    <CheckCircle2 className="h-3 w-3" /> PASS ({runDetail.time_ms ?? 0}ms)
                                  </>
                                ) : (
                                  <>
                                    <XCircle className="h-3 w-3" /> {runDetail.status || 'FAIL'}
                                  </>
                                )}
                              </span>
                            )}
                          </div>

                          <div className="grid sm:grid-cols-2 gap-2.5">
                            <div>
                              <div className="text-[10px] text-zinc-500 mb-1">Input (stdin)</div>
                              {problem.has_executable_tests ? (
                                <pre className="rounded-xl bg-[#08090C] border border-white/[0.06] p-2.5 text-zinc-200 whitespace-pre-wrap break-all">
                                  {tc.input}
                                </pre>
                              ) : (
                                <textarea
                                  rows={2}
                                  value={tc.input}
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setSampleCases((prev) =>
                                      prev.map((item, i) => (i === idx ? { ...item, input: val } : item)),
                                    );
                                  }}
                                  className="w-full rounded-xl bg-[#08090C] border border-white/[0.08] p-2.5 text-zinc-200 text-xs focus:outline-none focus:border-[#8B5CF6]"
                                />
                              )}
                            </div>

                            <div>
                              <div className="text-[10px] text-zinc-500 mb-1">Expected Output</div>
                              {problem.has_executable_tests ? (
                                <pre className="rounded-xl bg-[#08090C] border border-white/[0.06] p-2.5 text-emerald-300 whitespace-pre-wrap break-all">
                                  {tc.expected_output}
                                </pre>
                              ) : (
                                <textarea
                                  rows={2}
                                  value={tc.expected_output}
                                  placeholder="Optional expected stdout..."
                                  onChange={(e) => {
                                    const val = e.target.value;
                                    setSampleCases((prev) =>
                                      prev.map((item, i) =>
                                        i === idx ? { ...item, expected_output: val } : item,
                                      ),
                                    );
                                  }}
                                  className="w-full rounded-xl bg-[#08090C] border border-white/[0.08] p-2.5 text-emerald-300 text-xs focus:outline-none focus:border-[#8B5CF6]"
                                />
                              )}
                            </div>
                          </div>

                          {runDetail && (
                            <div className="pt-2 border-t border-white/[0.06] space-y-1.5">
                              <div className="text-[10px] text-zinc-500">Your Output</div>
                              <pre className="rounded-xl bg-[#08090C] border border-white/[0.06] p-2.5 text-zinc-100 whitespace-pre-wrap break-all">
                                {runDetail.actual !== undefined
                                  ? runDetail.actual || '(empty stdout)'
                                  : runDetail.actual_output || '(empty stdout)'}
                              </pre>
                              {runDetail.stderr && (
                                <pre className="rounded-xl bg-rose-500/10 border border-rose-500/20 p-2.5 text-rose-300 whitespace-pre-wrap text-[11px]">
                                  {runDetail.stderr}
                                </pre>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              </>
            )}
          </div>

          {/* Right Pane: Code Editor + Runner Output + Submission Controls */}
          <div className="flex flex-col min-h-0 bg-[#08090C]">
            <div className="px-4 py-3 border-b border-white/[0.06] bg-white/[0.02] flex items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2">
                <span className="text-xs text-zinc-400 font-medium">Language:</span>
                <select
                  value={language}
                  onChange={(e) => setLanguage(e.target.value as CodeLanguage)}
                  className="rounded-xl bg-white/[0.04] border border-white/[0.08] px-3 py-1.5 text-xs text-zinc-100 font-mono"
                >
                  {CODE_LANGUAGE_OPTIONS.map((opt) => (
                    <option key={opt.value} value={opt.value} className="bg-[#0E1015]">
                      {opt.label}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  onClick={() => {
                    const starter = problem?.starter_code?.[language];
                    if (starter !== undefined) {
                      setCodeByLang((prev) => ({ ...prev, [language]: starter }));
                    }
                  }}
                  className="px-2.5 py-1.5 rounded-xl bg-white/[0.03] border border-white/[0.08] text-[11px] font-mono text-zinc-400 hover:text-zinc-100"
                  title="Reset starter template for selected language"
                >
                  Reset
                </button>
              </div>
              <button
                type="button"
                onClick={handleRunSampleTests}
                disabled={runningCode || !problem}
                className="secondary-btn text-xs py-1.5 px-4 flex items-center gap-1.5"
              >
                <Play className="h-3.5 w-3.5 text-emerald-400" />
                {runningCode ? 'Running Tests...' : 'Run Sample Tests'}
              </button>
            </div>

            <div className="flex-1 min-h-[260px] flex overflow-auto bg-[#08090C] font-mono text-xs sm:text-sm leading-relaxed">
              <div className="select-none py-5 px-3 text-right text-zinc-600 bg-[#08090C] border-r border-white/[0.06] min-w-[44px]">
                {Array.from(
                  { length: Math.max(16, (codeByLang[language] || '').split('\n').length) },
                  (_, i) => (
                    <div key={i}>{i + 1}</div>
                  ),
                )}
              </div>
              <textarea
                value={codeByLang[language] || ''}
                onChange={(e) => setCodeByLang((prev) => ({ ...prev, [language]: e.target.value }))}
                onKeyDown={(e) =>
                  handleCodeEditorKeyDown(
                    e,
                    codeByLang[language] || '',
                    (next) => setCodeByLang((prev) => ({ ...prev, [language]: next })),
                  )
                }
                spellCheck={false}
                className="flex-1 min-h-[260px] w-full bg-[#08090C] p-5 font-mono text-xs sm:text-sm text-zinc-100 leading-relaxed focus:outline-none resize-none"
              />
            </div>

            {/* Execution Console Summary */}
            {runOutput && (
              <div className="border-t border-white/[0.06] bg-white/[0.02] px-5 py-3 max-h-40 overflow-y-auto shrink-0">
                <div className="flex items-center justify-between text-xs font-mono mb-1">
                  <span className="flex items-center gap-1.5 font-medium text-zinc-100">
                    <Terminal className="h-3.5 w-3.5 text-[#A78BFA]" />
                    Sample Execution Result: {runOutput.status}
                  </span>
                  {runOutput.total_test_cases !== undefined && (
                    <span
                      className={
                        runOutput.test_cases_passed === runOutput.total_test_cases
                          ? 'text-emerald-300 font-medium'
                          : 'text-amber-300 font-medium'
                      }
                    >
                      {runOutput.test_cases_passed}/{runOutput.total_test_cases} Sample Cases Passed
                      {runOutput.execution_time_ms ? ` • ${runOutput.execution_time_ms}ms` : ''}
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-zinc-500">
                  Review individual sample inputs, expected outputs, and your actual outputs on the left pane.
                </p>
              </div>
            )}

            {/* Submit & Skill Update Footer */}
            <div className="border-t border-white/[0.06] bg-[#0B0D12] px-5 py-3.5 flex flex-wrap items-center justify-between gap-3 shrink-0">
              <div className="flex items-center gap-2">
                <span className="text-xs text-zinc-400">Optional Tag:</span>
                <select
                  value={selectedErrorTag}
                  onChange={(e) => setSelectedErrorTag(e.target.value)}
                  className="rounded-xl bg-white/[0.04] border border-white/[0.08] px-2.5 py-1.5 text-xs text-zinc-200"
                >
                  <option value="" className="bg-[#0E1015]">None</option>
                  {ERROR_TAG_OPTIONS.map((tag) => (
                    <option key={tag} value={tag} className="bg-[#0E1015]">
                      {tag}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-wrap items-center gap-2.5">
                {problem?.has_executable_tests && (
                  <button
                    type="button"
                    disabled={submitting}
                    onClick={() => handleSubmit()}
                    className="primary-btn text-xs py-2 px-4 flex items-center gap-1.5"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    {submitting ? 'Grading...' : 'Submit & Auto-Grade'}
                  </button>
                )}
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleSubmit(true)}
                  className="px-4 py-2 rounded-xl bg-emerald-500/15 border border-emerald-500/30 hover:bg-emerald-500/25 text-emerald-200 text-xs font-medium flex items-center gap-1.5 transition-all"
                >
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {submitting ? 'Updating Skills...' : 'Mark Solved & Update Skills'}
                </button>
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => handleSubmit(false)}
                  className="px-3.5 py-2 rounded-xl bg-white/[0.04] border border-amber-500/30 text-amber-300 hover:bg-amber-500/10 text-xs font-medium transition-all"
                >
                  Log Needs Practice
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>,
    document.body,
  );
}
