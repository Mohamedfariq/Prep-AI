import { useEffect, useState } from 'react';
import { Award, CheckCircle2, Code2, Play, XCircle } from 'lucide-react';
import { useSearchParams } from 'react-router-dom';
import { LoadingState } from '../components/State';
import { api } from '../services/api';
import {
  CODE_LANGUAGE_OPTIONS,
  CodeLanguage,
  handleCodeEditorKeyDown,
} from '../utils/codeEditor';

interface DiagnosticQuestion {
  id: string;
  topic_id: string;
  topic_name: string;
  question: string;
  options: string[];
}

interface DiagnosticCodingQuestion {
  question_id: string;
  title: string;
  difficulty: string;
  topics: string[];
  description: string;
  constraints: string[];
  starter_code: Record<string, string>;
  visible_test_cases: Array<{ input: string; expected_output: string }>;
}

export function SkillProfile() {
  const [searchParams] = useSearchParams();
  const [skills, setSkills] = useState<any[]>([]);
  const [profileSummary, setProfileSummary] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState<string>('ALL');

  // Diagnostic Assessment State (Multi-Domain MCQs + Coding)
  const [showDiagnostic, setShowDiagnostic] = useState(false);
  const [diagTab, setDiagTab] = useState<'mcqs' | 'coding'>('mcqs');
  const [questions, setQuestions] = useState<DiagnosticQuestion[]>([]);
  const [codingQuestions, setCodingQuestions] = useState<DiagnosticCodingQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, number>>({});
  const [codingLangs, setCodingLangs] = useState<Record<string, CodeLanguage>>({});
  const [codingCodes, setCodingCodes] = useState<Record<string, string>>({});
  const [codingRunOutputs, setCodingRunOutputs] = useState<Record<string, any>>({});
  const [runningQid, setRunningQid] = useState<string | null>(null);
  const [quizLoading, setQuizLoading] = useState(false);
  const [quizResult, setQuizResult] = useState<any>(null);

  function fetchSkills() {
    setLoading(true);
    api.get('/api/candidate/skill-profile')
      .then((res) => {
        setSkills(res.data.skills || []);
        setProfileSummary(res.data.profile || {});
      })
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    fetchSkills();
  }, []);

  useEffect(() => {
    if (searchParams.get('diagnostic') === '1' && !showDiagnostic) {
      void openDiagnostic();
    }
  }, [searchParams]);

  async function openDiagnostic() {
    setShowDiagnostic(true);
    setDiagTab('mcqs');
    setQuizResult(null);
    setAnswers({});
    setCodingRunOutputs({});
    setQuizLoading(true);
    try {
      const res = await api.get('/api/candidate/diagnostic/bundle');
      const mcqs: DiagnosticQuestion[] = res.data?.mcq_questions || [];
      const cods: DiagnosticCodingQuestion[] = res.data?.coding_questions || [];
      setQuestions(mcqs);
      setCodingQuestions(cods);
      const initLangs: Record<string, CodeLanguage> = {};
      const initCodes: Record<string, string> = {};
      cods.forEach((cq) => {
        initLangs[cq.question_id] = 'python';
        initCodes[cq.question_id] = cq.starter_code?.python || '';
      });
      setCodingLangs(initLangs);
      setCodingCodes(initCodes);
    } catch (e) {
      console.error('Failed to load diagnostic questions', e);
    } finally {
      setQuizLoading(false);
    }
  }

  async function runDiagnosticSample(qid: string) {
    try {
      setRunningQid(qid);
      const res = await api.post('/api/candidate/diagnostic/run-code', {
        question_id: qid,
        code: codingCodes[qid] || '',
        language: codingLangs[qid] || 'python',
      });
      setCodingRunOutputs((prev) => ({ ...prev, [qid]: res.data }));
    } catch (e: any) {
      setCodingRunOutputs((prev) => ({
        ...prev,
        [qid]: { status: 'Execution Error', test_cases_passed: 0, total_test_cases: 0 },
      }));
    } finally {
      setRunningQid(null);
    }
  }

  async function submitDiagnostic() {
    const formattedAnswers = Object.entries(answers).map(([question_id, selected_index]) => ({
      question_id,
      selected_index,
    }));
    const formattedCoding = codingQuestions
      .filter((cq) => (codingCodes[cq.question_id] || '').trim().length > 0)
      .map((cq) => ({
        question_id: cq.question_id,
        code: codingCodes[cq.question_id] || '',
        language: codingLangs[cq.question_id] || 'python',
      }));

    setQuizLoading(true);
    try {
      const res = await api.post('/api/candidate/diagnostic/submit', {
        answers: formattedAnswers,
        coding_answers: formattedCoding,
      });
      setQuizResult(res.data);
      fetchSkills();
    } catch (e) {
      console.error('Failed to submit diagnostic', e);
    } finally {
      setQuizLoading(false);
    }
  }

  const categories = ['ALL', 'DSA', 'CS Fundamentals', 'Languages'];
  const filteredSkills = selectedCategory === 'ALL'
    ? skills
    : skills.filter((s) => s.category === selectedCategory);

  if (loading) return <LoadingState />;

  return (
    <div className="space-y-6 w-full min-w-0 pb-16">
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none"></div>
        <div className="relative z-10">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
            <span className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]"></span>
            BKT Mastery Model
          </div>
          <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Skill Mastery Profile</h1>
          <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
            Bayesian Knowledge Tracing (BKT) topic mastery calibrated across DSA, CS Fundamentals, Languages, and runnable Coding challenges.
          </p>
        </div>
        <button
          onClick={openDiagnostic}
          className="primary-btn relative z-10 py-2.5 px-4 text-xs whitespace-nowrap self-start md:self-auto"
        >
          <Award className="h-4 w-4" /> Take Full Diagnostic (32 MCQs + 2 Coding)
        </button>
      </section>

      {/* Summary KPI Bar */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="rounded-3xl bg-white/[0.02] border border-white/[0.06] p-5">
          <span className="text-[11px] font-mono text-zinc-500 uppercase tracking-widest">Overall BKT Mastery</span>
          <div className="mt-2.5 text-3xl font-light text-[#C4B5FD] font-mono tabular-nums">
            {Math.round((profileSummary?.overall_mastery || 0) * 100)}%
          </div>
        </div>
        <div className="rounded-3xl bg-white/[0.02] border border-white/[0.06] p-5">
          <span className="text-[11px] font-mono text-zinc-500 uppercase tracking-widest">Diagnostic Accuracy</span>
          <div className="mt-2.5 text-3xl font-light text-emerald-300 font-mono tabular-nums">
            {profileSummary?.accuracy ? `${profileSummary.accuracy}%` : 'Not Taken'}
          </div>
        </div>
        <div className="rounded-3xl bg-white/[0.02] border border-white/[0.06] p-5">
          <span className="text-[11px] font-mono text-zinc-500 uppercase tracking-widest">Target Company</span>
          <div className="mt-2.5 text-3xl font-light capitalize text-zinc-100 font-display">
            {profileSummary?.target_company || 'Unset'}
          </div>
        </div>
      </div>

      {/* Category Tabs */}
      <div className="flex gap-2 border-b border-white/[0.06] pb-3">
        {categories.map((cat) => (
          <button
            key={cat}
            onClick={() => setSelectedCategory(cat)}
            className={`px-3.5 py-1.5 rounded-xl text-xs font-medium transition-all ${
              selectedCategory === cat
                ? 'bg-zinc-100 text-[#08090C]'
                : 'bg-white/[0.03] border border-white/[0.08] text-zinc-400 hover:text-white hover:bg-white/[0.06]'
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Skill List */}
      <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8">
        <div className="space-y-4">
          {filteredSkills.map((skill) => {
            const mastery = Math.round((skill.mastery_probability || 0) * 100);
            return (
              <div key={skill.topic_id || skill.topic} className="space-y-1.5">
                <div className="flex justify-between items-center text-xs sm:text-sm">
                  <div>
                    <span className="font-medium text-zinc-100">{skill.topic}</span>
                    <span className="ml-2 text-[10px] px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-zinc-400 font-mono">
                      {skill.category}
                    </span>
                  </div>
                  <div className="text-xs text-zinc-500 font-mono">
                    <span className="font-medium text-[#C4B5FD]">{mastery}% Mastery</span>
                    <span className="mx-1.5 text-zinc-700">•</span>
                    <span>Self-Rate: {skill.self_rating || 2.5}/5</span>
                  </div>
                </div>
                <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                  <div
                    className="h-full rounded-full bg-[#8B5CF6] transition-all duration-500"
                    style={{ width: `${mastery}%` }}
                  />
                </div>
              </div>
            );
          })}
          {!filteredSkills.length && (
            <p className="text-zinc-500 text-center py-6 text-xs">No skills found in this category.</p>
          )}
        </div>
      </div>

      {/* Diagnostic Modal */}
      {showDiagnostic && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-md p-3 sm:p-4 overflow-y-auto">
          <div className="bg-[#0E1015] border border-white/[0.08] rounded-3xl max-w-4xl w-full max-h-[92vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="p-4 sm:p-5 border-b border-white/[0.06] flex flex-wrap justify-between items-center gap-3 bg-white/[0.02]">
              <div>
                <h3 className="text-lg font-medium text-zinc-100 font-display">
                  Multi-Domain &amp; Coding Diagnostic Assessment
                </h3>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Assesses {questions.length} core concepts (DSA, CS Fundamentals, Languages) + {codingQuestions.length} runnable coding problems.
                </p>
              </div>
              <div className="flex items-center gap-2">
                {!quizResult && !quizLoading && (
                  <div className="flex rounded-xl bg-white/[0.04] border border-white/[0.08] p-0.5 text-xs">
                    <button
                      type="button"
                      onClick={() => setDiagTab('mcqs')}
                      className={`px-3 py-1 rounded-lg font-medium transition ${
                        diagTab === 'mcqs' ? 'bg-[#8B5CF6] text-white' : 'text-zinc-400 hover:text-zinc-200'
                      }`}
                    >
                      MCQs ({Object.keys(answers).length}/{questions.length})
                    </button>
                    <button
                      type="button"
                      onClick={() => setDiagTab('coding')}
                      className={`px-3 py-1 rounded-lg font-medium transition flex items-center gap-1 ${
                        diagTab === 'coding' ? 'bg-[#8B5CF6] text-white' : 'text-zinc-400 hover:text-zinc-200'
                      }`}
                    >
                      <Code2 className="h-3.5 w-3.5" /> Coding ({codingQuestions.length})
                    </button>
                  </div>
                )}
                <button
                  onClick={() => setShowDiagnostic(false)}
                  className="text-zinc-400 hover:text-white text-base font-medium p-1.5 rounded-lg hover:bg-white/[0.06] transition"
                >
                  ✕
                </button>
              </div>
            </div>

            <div className="p-4 sm:p-5 overflow-y-auto flex-1 space-y-4">
              {quizLoading ? (
                <div className="py-12 text-center text-zinc-400 text-xs">Grading and calibrating skills...</div>
              ) : quizResult ? (
                <div className="space-y-4 text-center py-5">
                  <div className="w-14 h-14 bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 rounded-full flex items-center justify-center mx-auto">
                    <CheckCircle2 className="h-7 w-7" />
                  </div>
                  <h4 className="text-xl font-medium text-zinc-100 font-display">Diagnostic Complete!</h4>
                  <p className="text-zinc-300 text-xs sm:text-sm">
                    Overall Accuracy: <b className="text-emerald-400">{quizResult.accuracy_percentage}%</b> ({quizResult.correct_count} / {quizResult.total_questions})
                    {quizResult.coding_total > 0 && (
                      <> • Coding Passed: <b className="text-[#C4B5FD]">{quizResult.coding_passed}/{quizResult.coding_total}</b></>
                    )}
                  </p>
                  {quizResult.coding_results?.length > 0 && (
                    <div className="max-w-lg mx-auto space-y-2 text-left">
                      {quizResult.coding_results.map((cr: any) => (
                        <div key={cr.question_id} className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-3.5 py-2 text-xs flex items-center justify-between">
                          <span className="text-zinc-200 font-medium">{cr.title}</span>
                          <span className={cr.passed ? 'text-emerald-300 font-mono' : 'text-amber-300 font-mono'}>
                            {cr.status} ({cr.test_cases_passed}/{cr.total_test_cases})
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                  <p className="text-xs text-zinc-500">
                    Your BKT priors, Elo ratings, and personalized recommendations are now calibrated.
                  </p>
                  <button
                    onClick={() => setShowDiagnostic(false)}
                    className="primary-btn mt-3 py-2 px-4 text-xs inline-block"
                  >
                    Done &amp; View Calibrated Profile
                  </button>
                </div>
              ) : diagTab === 'mcqs' ? (
                <div className="space-y-4">
                  {questions.map((q, qIndex) => (
                    <div key={q.id} className="p-4 rounded-2xl border border-white/[0.06] bg-white/[0.03] space-y-3">
                      <div className="flex items-start justify-between gap-2">
                        <span className="font-medium text-xs sm:text-sm text-zinc-100">
                          {qIndex + 1}. {q.question}
                        </span>
                        <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] whitespace-nowrap">
                          {q.topic_name}
                        </span>
                      </div>
                      <div className="space-y-2">
                        {q.options.map((opt, optIndex) => (
                          <label
                            key={optIndex}
                            className={`flex items-center gap-2.5 p-2.5 rounded-xl border text-xs cursor-pointer transition-all ${
                              answers[q.id] === optIndex
                                ? 'border-[#8B5CF6]/60 bg-[#8B5CF6]/15 text-zinc-100 font-medium'
                                : 'border-white/[0.06] bg-[#08090C]/70 hover:border-white/[0.14] text-zinc-300'
                            }`}
                          >
                            <input
                              type="radio"
                              name={q.id}
                              checked={answers[q.id] === optIndex}
                              onChange={() => setAnswers({ ...answers, [q.id]: optIndex })}
                              className="accent-[#8B5CF6]"
                            />
                            <span>{opt}</span>
                          </label>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="space-y-6">
                  {codingQuestions.map((cq, idx) => {
                    const lang = codingLangs[cq.question_id] || 'python';
                    const runOut = codingRunOutputs[cq.question_id];
                    return (
                      <div key={cq.question_id} className="rounded-2xl border border-white/[0.08] bg-white/[0.02] p-4 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h4 className="text-sm font-medium text-zinc-100">
                              Coding #{idx + 1}: {cq.title} ({cq.difficulty})
                            </h4>
                            <p className="text-[11px] font-mono text-zinc-400">{cq.topics.join(' • ')}</p>
                          </div>
                          <div className="flex items-center gap-2">
                            <select
                              value={lang}
                              onChange={(e) => {
                                const nextLang = e.target.value as CodeLanguage;
                                setCodingLangs((prev) => ({ ...prev, [cq.question_id]: nextLang }));
                                if (!(codingCodes[cq.question_id] || '').trim() || codingCodes[cq.question_id] === cq.starter_code?.[lang]) {
                                  setCodingCodes((prev) => ({
                                    ...prev,
                                    [cq.question_id]: cq.starter_code?.[nextLang] || '',
                                  }));
                                }
                              }}
                              className="rounded-xl bg-[#08090C] border border-white/[0.1] px-2.5 py-1 text-xs text-zinc-200 font-mono"
                            >
                              {CODE_LANGUAGE_OPTIONS.map((o) => (
                                <option key={o.value} value={o.value}>{o.label}</option>
                              ))}
                            </select>
                            <button
                              type="button"
                              onClick={() => runDiagnosticSample(cq.question_id)}
                              disabled={runningQid === cq.question_id}
                              className="secondary-btn text-xs py-1 px-3 flex items-center gap-1"
                            >
                              <Play className="h-3 w-3 text-emerald-400" />
                              {runningQid === cq.question_id ? 'Running...' : 'Run Sample'}
                            </button>
                          </div>
                        </div>

                        <p className="text-xs text-zinc-300 whitespace-pre-wrap leading-relaxed">{cq.description}</p>

                        <div className="grid sm:grid-cols-2 gap-2">
                          {cq.visible_test_cases.slice(0, 2).map((tc, tIdx) => (
                            <div key={tIdx} className="rounded-xl bg-[#08090C] border border-white/[0.06] p-2.5 font-mono text-[11px] space-y-1">
                              <div className="text-zinc-500">Sample #{tIdx + 1} Input:</div>
                              <pre className="text-zinc-200 whitespace-pre-wrap">{tc.input}</pre>
                              <div className="text-zinc-500">Expected Output:</div>
                              <pre className="text-emerald-300 whitespace-pre-wrap">{tc.expected_output}</pre>
                            </div>
                          ))}
                        </div>

                        <textarea
                          rows={10}
                          value={codingCodes[cq.question_id] || ''}
                          onChange={(e) => setCodingCodes((prev) => ({ ...prev, [cq.question_id]: e.target.value }))}
                          onKeyDown={(e) =>
                            handleCodeEditorKeyDown(
                              e,
                              codingCodes[cq.question_id] || '',
                              (next) => setCodingCodes((prev) => ({ ...prev, [cq.question_id]: next })),
                            )
                          }
                          spellCheck={false}
                          className="w-full rounded-xl bg-[#08090C] border border-white/[0.08] p-3 font-mono text-xs text-zinc-100 leading-relaxed focus:outline-none focus:border-[#8B5CF6]"
                        />

                        {runOut && (
                          <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-2 text-xs font-mono flex items-center justify-between">
                            <span className="flex items-center gap-1.5">
                              {runOut.status === 'Accepted' ? (
                                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                              ) : (
                                <XCircle className="h-3.5 w-3.5 text-rose-400" />
                              )}
                              {runOut.status}
                            </span>
                            <span className="text-zinc-400">
                              {runOut.test_cases_passed}/{runOut.total_test_cases} Sample Cases Passed
                            </span>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>

            {!quizResult && !quizLoading && (
              <div className="p-3.5 sm:p-4 border-t border-white/[0.06] bg-white/[0.02] flex flex-wrap justify-between items-center gap-2">
                <span className="text-xs text-zinc-400">
                  MCQs Answered: <b className="text-zinc-100">{Object.keys(answers).length}/{questions.length}</b> • Coding Attempted: <b className="text-zinc-100">{codingQuestions.filter((c) => (codingCodes[c.question_id] || '').trim().length > 0).length}/{codingQuestions.length}</b>
                </span>
                <div className="flex items-center gap-2">
                  {diagTab === 'mcqs' && codingQuestions.length > 0 && (
                    <button
                      type="button"
                      onClick={() => setDiagTab('coding')}
                      className="secondary-btn py-2 px-4 text-xs"
                    >
                      Next: Coding Section →
                    </button>
                  )}
                  <button
                    onClick={submitDiagnostic}
                    disabled={Object.keys(answers).length === 0 && codingQuestions.every((c) => !(codingCodes[c.question_id] || '').trim())}
                    className="primary-btn py-2 px-4 text-xs disabled:opacity-40"
                  >
                    Submit &amp; Calibrate Mastery
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

