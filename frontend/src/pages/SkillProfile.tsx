import { useEffect, useState } from 'react';
import { Award, CheckCircle2, ChevronRight, HelpCircle, RefreshCw, Star } from 'lucide-react';
import { LoadingState } from '../components/State';
import { api } from '../services/api';

interface DiagnosticQuestion {
  id: string;
  topic_id: string;
  topic_name: string;
  question: string;
  options: string[];
}

export function SkillProfile() {
  const [skills, setSkills] = useState<any[]>([]);
  const [profileSummary, setProfileSummary] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [selectedCategory, setSelectedCategory] = useState<string>('ALL');

  // Diagnostic Quiz Modal State
  const [showDiagnostic, setShowDiagnostic] = useState(false);
  const [questions, setQuestions] = useState<DiagnosticQuestion[]>([]);
  const [answers, setAnswers] = useState<Record<string, number>>({});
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

  async function openDiagnostic() {
    setShowDiagnostic(true);
    setQuizResult(null);
    setAnswers({});
    setQuizLoading(true);
    try {
      const res = await api.get('/api/candidate/diagnostic/questions');
      setQuestions(res.data || []);
    } catch (e) {
      console.error('Failed to load diagnostic questions', e);
    } finally {
      setQuizLoading(false);
    }
  }

  async function submitDiagnostic() {
    const formattedAnswers = Object.entries(answers).map(([question_id, selected_index]) => ({
      question_id,
      selected_index,
    }));

    setQuizLoading(true);
    try {
      const res = await api.post('/api/candidate/diagnostic/submit', { answers: formattedAnswers });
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
            Bayesian Knowledge Tracing (BKT) topic mastery initialized by self-rating and 15-question diagnostic calibration.
          </p>
        </div>
        <button
          onClick={openDiagnostic}
          className="primary-btn relative z-10 py-2.5 px-4 text-xs whitespace-nowrap self-start md:self-auto"
        >
          <Award className="h-4 w-4" /> Take Diagnostic Quiz (15 Qs)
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
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-md p-4 overflow-y-auto">
          <div className="bg-[#0E1015] border border-white/[0.08] rounded-3xl max-w-2xl w-full max-h-[90vh] flex flex-col shadow-2xl overflow-hidden">
            <div className="p-4 sm:p-5 border-b border-white/[0.06] flex justify-between items-center bg-white/[0.02]">
              <div>
                <h3 className="text-lg font-medium text-zinc-100 font-display">15-Question Initial Diagnostic Assessment</h3>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Calibrate your prior Bayesian mastery across DSA and CS fundamentals.
                </p>
              </div>
              <button
                onClick={() => setShowDiagnostic(false)}
                className="text-zinc-400 hover:text-white text-base font-medium p-1.5 rounded-lg hover:bg-white/[0.06] transition"
              >
                ✕
              </button>
            </div>

            <div className="p-4 sm:p-5 overflow-y-auto flex-1 space-y-4">
              {quizLoading ? (
                <div className="py-12 text-center text-zinc-400 text-xs">Loading questions...</div>
              ) : quizResult ? (
                <div className="space-y-3.5 text-center py-5">
                  <div className="w-14 h-14 bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 rounded-full flex items-center justify-center mx-auto">
                    <CheckCircle2 className="h-7 w-7" />
                  </div>
                  <h4 className="text-xl font-medium text-zinc-100 font-display">Assessment Complete!</h4>
                  <p className="text-zinc-300 text-xs sm:text-sm">
                    Accuracy: <b className="text-emerald-400">{quizResult.accuracy_percentage}%</b> ({quizResult.correct_count} / {quizResult.total_questions} correct)
                  </p>
                  <p className="text-xs text-zinc-500">
                    Your topic priors have been calibrated using the 70/30 diagnostic + self-rating formula.
                  </p>
                  <button
                    onClick={() => setShowDiagnostic(false)}
                    className="primary-btn mt-3 py-2 px-4 text-xs inline-block"
                  >
                    Done &amp; View Updated Profile
                  </button>
                </div>
              ) : (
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
              )}
            </div>

            {!quizResult && !quizLoading && (
              <div className="p-3.5 sm:p-4 border-t border-white/[0.06] bg-white/[0.02] flex justify-between items-center">
                <span className="text-xs text-zinc-400">
                  Answered: <b className="text-zinc-100">{Object.keys(answers).length}</b> of <b className="text-zinc-100">{questions.length}</b>
                </span>
                <button
                  onClick={submitDiagnostic}
                  disabled={Object.keys(answers).length === 0}
                  className="primary-btn py-2 px-4 text-xs disabled:opacity-40"
                >
                  Submit &amp; Calibrate Mastery
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

