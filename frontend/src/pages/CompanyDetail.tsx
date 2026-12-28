import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Building2,
  CheckCircle2,
  ChevronDown,
  Clock,
  Code2,
  Cpu,
  FileCode,
  History,
  Layers,
  ListChecks,
  Mic,
  Play,
  RotateCcw,
  Shield,
  Sparkles,
  Terminal,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts';
import { LoadingState } from '../components/State';
import { api } from '../services/api';
import { unlockAudioSync } from '../utils/audioSession';

export function CompanyDetail() {
  const { companyId } = useParams();
  const navigate = useNavigate();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [showOADetails, setShowOADetails] = useState(false);
  const [startingOA, setStartingOA] = useState(false);
  const [startingRoundNum, setStartingRoundNum] = useState<number | null>(null);
  const [startError, setStartError] = useState<string | null>(null);
  const [interviewHistory, setInterviewHistory] = useState<any[]>([]);
  const [oaHistory, setOaHistory] = useState<any[]>([]);
  const [expandedHistoryRound, setExpandedHistoryRound] = useState<number | null>(null);
  const [showOAHistory, setShowOAHistory] = useState(false);

  const oaSectionRef = useRef<HTMLDivElement>(null);
  const roundsSectionRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setLoading(true);
    Promise.all([
      api.get(`/api/companies/${companyId}`),
      api.get(`/api/interview/sessions?company_id=${companyId}&limit=50`).catch(() => ({ data: { sessions: [] } })),
      api.get(`/api/oa/attempts?company_id=${companyId}&limit=30`).catch(() => ({ data: { attempts: [] } })),
    ])
      .then(([compRes, ivRes, oaRes]) => {
        setData(compRes.data);
        setInterviewHistory(ivRes.data?.sessions || []);
        setOaHistory(oaRes.data?.attempts || []);
      })
      .finally(() => setLoading(false));
  }, [companyId]);

  const topics = useMemo(() => {
    const topicProfile = data?.oa_profile?.topic_profile || {};
    return Object.entries(topicProfile)
      .map(([topic, value]: any) => ({ topic, count: value.count || 0 }))
      .sort((a, b) => b.count - a.count)
      .slice(0, 8);
  }, [data]);

  const difficulty = useMemo(() => {
    const profile = data?.oa_profile?.difficulty_profile || {};
    return ['Easy', 'Medium', 'Hard'].map((name) => ({ name, value: profile[name]?.count || 0 }));
  }, [data]);

  const blueprint = useMemo(() => {
    return (
      data?.oa_blueprint || {
        coding_count: 2,
        aptitude_count: 6,
        cs_mcq_count: 6,
        duration_minutes: 70,
        total_marks: 100,
      }
    );
  }, [data]);

  function handleStartPreparationClick() {
    setShowOADetails(true);
    setTimeout(() => {
      oaSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }, 100);
  }

  async function handleStartOA() {
    setStartingOA(true);
    setStartError(null);
    try {
      const response = await api.post('/api/oa/start', {
        company_id: companyId,
        coding_count: blueprint.coding_count,
        aptitude_count: blueprint.aptitude_count,
        cs_mcq_count: blueprint.cs_mcq_count,
        duration_minutes: blueprint.duration_minutes,
      });

      const attemptId = response.data.attempt_id;
      // Navigate to company-specific OA exam room
      navigate(`/companies/${companyId}/oa/${attemptId}`);
    } catch (err: any) {
      console.error('Failed to start company OA', err);
      setStartError(
        err.response?.data?.detail ||
          'Failed to initialize company OA session. Please verify backend connection.',
      );
    } finally {
      setStartingOA(false);
    }
  }

  function isOARound(stage: any): boolean {
    const name = (stage?.round_name || '').toLowerCase();
    const rt = (stage?.round_type || '').toLowerCase();
    return (
      rt === 'oa' ||
      rt === 'aptitude' ||
      name.includes('online assessment') ||
      name.includes('(oa)') ||
      name.includes(' oa') ||
      name.includes('codility') ||
      name.includes('hackerrank') ||
      name.includes('aptitude') ||
      name.includes('cognitive') ||
      name.includes('coding challenge')
    );
  }

  async function handleStartInterviewRound(roundNumber: number) {
    unlockAudioSync();
    setStartingRoundNum(roundNumber);
    setStartError(null);
    try {
      const response = await api.post('/api/interview/start', {
        company_id: companyId,
        round_number: roundNumber,
        interaction_mode: 'voice',
        duration_minutes: 30,
      });
      const sessionId = response.data.session_id;
      navigate(`/companies/${companyId}/interview/${sessionId}`);
    } catch (err: any) {
      console.error('Failed to start interview round', err);
      setStartError(
        err.response?.data?.detail ||
          'Failed to initialize Voice Interview session. Please verify backend connection.',
      );
    } finally {
      setStartingRoundNum(null);
    }
  }

  async function handleLaunchRound(stage: any, idx: number) {
    if (isOARound(stage)) {
      await handleStartOA();
    } else {
      await handleStartInterviewRound(stage?.round_number || idx + 1);
    }
  }

  if (loading) return <LoadingState label="Loading company OA profile..." />;
  if (!data?.company) return <div className="soft-card p-8 text-muted">Company profile not found.</div>;

  const totalQuestions =
    (blueprint.coding_count || 2) +
    (blueprint.aptitude_count || 5) +
    (blueprint.cs_mcq_count || 5);

  return (
    <div className="w-full space-y-6 pb-16">
      {/* Hero Header */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 relative overflow-hidden shadow-xl">
        <div className="absolute right-0 top-0 -mt-6 -mr-6 w-72 h-72 bg-[#8B5CF6]/10 rounded-full blur-3xl pointer-events-none" />

        <div className="flex flex-wrap items-center justify-between gap-4 relative z-10">
          <div className="flex items-center gap-4">
            <div className="grid h-16 w-16 place-items-center rounded-2xl bg-white/[0.05] text-xl font-bold text-[#A78BFA] border border-[#8B5CF6]/25 shadow-md shadow-black/40">
              {data.company.logo}
            </div>
            <div>
              <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold bg-white/[0.04] border border-white/[0.08] text-[#C4B5FD] font-mono mb-1.5">
                Target Recruiter Profile
              </div>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                {data.company.name} Preparation
              </h1>
              <p className="mt-1 text-xs sm:text-sm text-zinc-400 max-w-2xl leading-relaxed">
                {data.company.description}
              </p>
            </div>
          </div>

          {/* Start Preparation Button */}
          <button
            onClick={handleStartPreparationClick}
            className="primary-btn inline-flex items-center gap-2 px-5 py-2.5 text-sm font-bold shadow-md cursor-pointer hover:scale-[1.02] transition-transform"
          >
            <span>Start Preparation</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        </div>
      </section>

      {/* COMPANY OA SECTION DETAILS (Displayed on Start Preparation) */}
      <section
        ref={oaSectionRef}
        id="company-oa-section"
        className={`rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-6 transition-all duration-300 shadow-xl ${
          showOADetails
            ? 'ring-2 ring-[#8B5CF6]/80 shadow-2xl shadow-black/40 bg-gradient-to-b from-[#161e31] via-[#111520] to-[#111520]'
            : ''
        }`}
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-white/[0.06] pb-5">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-bold bg-white/[0.04] border border-white/[0.08] text-[#C4B5FD] font-mono">
              <Shield className="h-3.5 w-3.5" />
              Round 1 Online Assessment (OA) Blueprint
            </div>
            <h2 className="text-xl sm:text-2xl font-black text-white tracking-tight">
              {data.company.name} Online Assessment Environment
            </h2>
            <p className="text-xs sm:text-sm text-zinc-400">
              Company-specific evaluation simulating real hiring rounds, coding sandboxes, and aptitude assessments.
            </p>
          </div>

          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setShowOAHistory((v) => !v)}
              className="secondary-btn text-xs py-2.5 px-3.5 inline-flex items-center gap-1.5 font-bold border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.05]"
            >
              <History className="h-3.5 w-3.5 text-[#A78BFA]" />
              <span>History ({oaHistory.length})</span>
            </button>

            {/* Start OA Option Button */}
            <button
              onClick={handleStartOA}
              disabled={startingOA}
              className="primary-btn text-sm py-2.5 px-5 inline-flex items-center gap-2 font-black shadow-md bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer hover:scale-[1.02] transition"
            >
              {startingOA ? (
                <>
                  <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
                  <span>Launching Sandbox...</span>
                </>
              ) : (
                <>
                  <Play className="h-4 w-4 fill-white" />
                  <span>Start OA</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </div>
        </div>

        {showOAHistory && (
          <div className="rounded-xl border border-white/[0.08] bg-[#0B0D12] p-4 space-y-2.5">
            <div className="text-xs font-bold text-white flex items-center justify-between">
              <span>{data.company.name} Online Assessment History</span>
              <span className="text-[11px] font-mono text-zinc-400">{oaHistory.length} attempt(s)</span>
            </div>
            {oaHistory.length === 0 ? (
              <p className="text-xs text-zinc-400">No OA attempts recorded for {data.company.name} yet.</p>
            ) : (
              <div className="space-y-2">
                {oaHistory.map((oa: any) => (
                  <div
                    key={oa.attempt_id}
                    className="rounded-lg border border-white/[0.06] bg-white/[0.03] px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs"
                  >
                    <div className="flex items-center gap-3">
                      <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                        oa.status === 'submitted' ? 'bg-emerald-950/60 text-emerald-300 border border-emerald-800/50' : 'bg-amber-950/60 text-amber-300 border border-amber-800/50'
                      }`}>
                        {oa.status === 'submitted' ? 'Completed' : 'In Progress'}
                      </span>
                      <span className="font-mono font-bold text-white">
                        {oa.score} / {oa.total_possible} ({oa.accuracy}%)
                      </span>
                      <span className="text-[11px] text-zinc-400">
                        {oa.created_at ? new Date(oa.created_at).toLocaleString() : ''}
                      </span>
                    </div>
                    <Link
                      to={`/companies/${companyId}/oa/${oa.attempt_id}`}
                      className="text-[11px] font-bold text-[#C4B5FD] hover:text-[#DDD6FE] inline-flex items-center gap-1"
                    >
                      <span>{oa.status === 'submitted' ? 'View Report' : 'Resume OA'}</span>
                      <ArrowRight className="h-3 w-3" />
                    </Link>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Error notification if OA fails to start */}
        {startError && (
          <div className="p-4 rounded-xl bg-rose-50 text-rose-700 dark:bg-rose-950/50 dark:text-rose-300 border border-rose-200 dark:border-rose-900 text-xs flex items-center justify-between">
            <div className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{startError}</span>
            </div>
            <button onClick={() => setStartError(null)} className="font-bold underline">
              Dismiss
            </button>
          </div>
        )}

        {/* Blueprint Overview Stats */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <div className="rounded-xl p-4 bg-white/[0.03] border border-white/[0.08] shadow-sm">
            <div className="flex items-center gap-2 text-xs font-bold text-zinc-400 uppercase">
              <Clock className="h-3.5 w-3.5 text-[#A78BFA]" />
              Duration
            </div>
            <div className="text-2xl font-black text-white mt-1 font-mono">
              {blueprint.duration_minutes} Mins
            </div>
            <div className="text-[10px] text-zinc-400 mt-0.5">Server-timed limit</div>
          </div>

          <div className="rounded-xl p-4 bg-white/[0.03] border border-white/[0.08] shadow-sm">
            <div className="flex items-center gap-2 text-xs font-bold text-zinc-400 uppercase">
              <Sparkles className="h-3.5 w-3.5 text-emerald-400" />
              Total Marks
            </div>
            <div className="text-2xl font-black text-emerald-400 mt-1 font-mono">
              {blueprint.total_marks || 100} Pts
            </div>
            <div className="text-[10px] text-zinc-400 mt-0.5">Passing cutoff: 75%</div>
          </div>

          <div className="rounded-xl p-4 bg-white/[0.03] border border-white/[0.08] shadow-sm">
            <div className="flex items-center gap-2 text-xs font-bold text-zinc-400 uppercase">
              <ListChecks className="h-3.5 w-3.5 text-[#A78BFA]" />
              Questions
            </div>
            <div className="text-2xl font-black text-[#A78BFA] mt-1 font-mono">
              {totalQuestions} Total
            </div>
            <div className="text-[10px] text-zinc-400 mt-0.5">3 Structured Sections</div>
          </div>

          <div className="rounded-xl p-4 bg-white/[0.03] border border-white/[0.08] shadow-sm">
            <div className="flex items-center gap-2 text-xs font-bold text-zinc-400 uppercase">
              <Shield className="h-3.5 w-3.5 text-amber-400" />
              Proctoring
            </div>
            <div className="text-2xl font-black text-white mt-1">
              Anti-Cheat
            </div>
            <div className="text-[10px] text-zinc-400 mt-0.5">Tab & focus tracking</div>
          </div>
        </div>

        {/* 3 Detailed Section Cards */}
        <div className="grid gap-4 md:grid-cols-3">
          {/* Section 1: Coding Sandbox */}
          <div className="rounded-2xl border border-white/[0.08] p-5 bg-white/[0.03] space-y-3 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-lg bg-white/[0.05] border border-indigo-500/20 text-[#A78BFA]">
                  <Code2 className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-sm text-white">
                    Section 1: Coding Sandbox
                  </h3>
                  <span className="text-[10px] font-semibold text-zinc-400">
                    {blueprint.coding_count || 2} Problems • 60 Marks
                  </span>
                </div>
              </div>
            </div>

            <p className="text-xs text-zinc-400 leading-relaxed">
              Algorithmic problem solving tailored to {data.company.name}'s verified questions with live test runner.
            </p>

            <div className="space-y-1.5 pt-2 border-t border-white/[0.06] text-xs">
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <Terminal className="h-3.5 w-3.5 text-[#A78BFA]" />
                <span>Multi-language: Python, C++, Java, JS</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <Play className="h-3.5 w-3.5 text-emerald-400" />
                <span>Run Code against visible test cases</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <Shield className="h-3.5 w-3.5 text-[#A78BFA]" />
                <span>Hidden test cases & memory limits</span>
              </div>
            </div>
          </div>

          {/* Section 2: Quantitative Aptitude */}
          <div className="rounded-2xl border border-white/[0.08] p-5 bg-white/[0.03] space-y-3 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-lg bg-[#142d2b] border border-emerald-500/30 text-emerald-400">
                  <ListChecks className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-sm text-white">
                    Section 2: Aptitude & Reasoning
                  </h3>
                  <span className="text-[10px] font-semibold text-zinc-400">
                    {blueprint.aptitude_count || 6} Questions • 20 Marks
                  </span>
                </div>
              </div>
            </div>

            <p className="text-xs text-zinc-400 leading-relaxed">
              Parametric numerical & analytical questions with guaranteed 100% mathematically correct keys.
            </p>

            <div className="space-y-1.5 pt-2 border-t border-white/[0.06] text-xs">
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                <span>Work & Time, Speed & Distance</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                <span>Combinatorics, Probability & Logic</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                <span>Deterministic auto-scoring</span>
              </div>
            </div>
          </div>

          {/* Section 3: CS Fundamentals */}
          <div className="rounded-2xl border border-white/[0.08] p-5 bg-white/[0.03] space-y-3 shadow-xs">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="p-2 rounded-lg bg-[#271d47] border border-violet-500/30 text-violet-400">
                  <Cpu className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="font-extrabold text-sm text-white">
                    Section 3: CS Fundamentals
                  </h3>
                  <span className="text-[10px] font-semibold text-zinc-400">
                    {blueprint.cs_mcq_count || 6} Questions • 20 Marks
                  </span>
                </div>
              </div>
            </div>

            <p className="text-xs text-zinc-400 leading-relaxed">
              Targeted MCQs on Operating Systems, DBMS transactions, Computer Networks, and OOP concepts.
            </p>

            <div className="space-y-1.5 pt-2 border-t border-white/[0.06] text-xs">
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                <span>OS processes, virtual memory, paging</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                <span>DBMS ACID, normalization, indexing</span>
              </div>
              <div className="flex items-center gap-2 text-[11px] text-zinc-300">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                <span>TCP/IP, sockets, OOP polymorphism</span>
              </div>
            </div>
          </div>
        </div>

        {/* Call-to-Action Footer inside OA Section */}
        <div className="pt-4 border-t border-line dark:border-[#1e293b] flex flex-col sm:flex-row items-center justify-between gap-3">
          <div className="text-xs text-[#60708d] dark:text-zinc-400">
            Click <b>Start OA</b> to initialize the sandbox and display questions for {data.company.name}.
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={handleStartOA}
              disabled={startingOA}
              className="primary-btn text-sm py-2 px-5 inline-flex items-center gap-2 font-bold bg-brand hover:bg-brand/90 text-white cursor-pointer"
            >
              {startingOA ? (
                <>
                  <span className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
                  <span>Loading Assessment...</span>
                </>
              ) : (
                <>
                  <Play className="h-4 w-4 fill-white" />
                  <span>Start OA Now</span>
                  <ArrowRight className="h-4 w-4" />
                </>
              )}
            </button>
          </div>
        </div>
      </section>
      <section className="grid gap-4 grid-cols-2 md:grid-cols-4 w-full">
        <Stat label="Total Questions" value={data.oa_profile?.total_questions || 0} />
        <Stat label="Unique Questions" value={data.oa_profile?.unique_questions || 0} />
        <Stat label="Mean Frequency" value={`${data.oa_profile?.frequency_profile?.mean || 0}%`} />
        <Stat label="Mean Acceptance" value={`${data.oa_profile?.acceptance_profile?.mean || 0}%`} />
      </section>

      <section className="grid gap-5 xl:grid-cols-[1fr_420px] w-full">
        <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 shadow-xl">
          <h2 className="text-xl font-bold text-white tracking-tight">Most Frequent Topics</h2>
          <div className="mt-5 space-y-4">
            {topics.map((item) => (
              <div key={item.topic}>
                <div className="mb-2 flex justify-between text-xs font-semibold">
                  <span className="text-white">{item.topic}</span>
                  <span className="text-zinc-400 font-mono">{item.count} questions</span>
                </div>
                <div className="h-2 rounded-full bg-[#1e2638]">
                  <div className="h-full rounded-full bg-[#8B5CF6] shadow-xs" style={{ width: `${Math.min(100, item.count * 4)}%` }} />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 shadow-xl">
          <h2 className="text-xl font-bold text-white tracking-tight">Difficulty Distribution</h2>
          <div className="h-72 mt-2">
            <ResponsiveContainer>
              <PieChart>
                <Pie data={difficulty} dataKey="value" nameKey="name" outerRadius={95} label>
                  {difficulty.map((_, index) => <Cell key={index} fill={['#34d399', '#f59e0b', '#f43f5e'][index]} />)}
                </Pie>
                <Tooltip contentStyle={{ backgroundColor: '#101626', borderColor: '#1e2638', borderRadius: '8px', color: '#fff' }} />
              </PieChart>
            </ResponsiveContainer>
          </div>
        </div>
      </section>

      {/* Target Role & Structured Hiring Rounds */}
      {data.company.hiring_stages && data.company.hiring_stages.length > 0 && (
        <section ref={roundsSectionRef} className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-6 shadow-xl w-full">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-white/[0.06] pb-4">
            <div>
              <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-semibold bg-white/[0.04] border border-white/[0.08] text-[#C4B5FD] font-mono mb-2">
                Interactive Hiring Simulator — All Rounds Accessible
              </div>
              <h2 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight">
                Interview Rounds & What Is Asked
              </h2>
              <p className="text-xs sm:text-sm text-zinc-400 mt-1">
                Target Role: <b className="text-[#A78BFA] font-semibold">{data.company.role || 'Software Development Engineer'}</b> • {data.company.hiring_stages.length} Interactive Evaluation Stages
              </p>
            </div>
          </div>

          {/* Quick Round Simulation Launcher Strip */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {data.company.hiring_stages.map((stage: any, idx: number) => {
              const oa = isOARound(stage);
              const rNum = stage.round_number || idx + 1;
              const isBusy = oa ? startingOA : startingRoundNum === rNum;
              return (
                <button
                  key={`quick-${idx}`}
                  onClick={() => handleLaunchRound(stage, idx)}
                  disabled={startingOA || startingRoundNum !== null}
                  className="text-left p-3.5 rounded-xl border border-white/[0.08] bg-white/[0.03] hover:border-[#8B5CF6]/45 hover:bg-white/[0.05] transition-all flex flex-col justify-between gap-2 group disabled:opacity-50"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] font-mono">
                      Round {rNum}
                    </span>
                    <span className={`text-[10px] font-bold flex items-center gap-1 ${oa ? 'text-emerald-400' : 'text-[#C4B5FD]'}`}>
                      {oa ? <Terminal className="h-3 w-3" /> : <Mic className="h-3 w-3" />}
                      {oa ? 'OA Sandbox' : 'Voice Interview'}
                    </span>
                  </div>
                  <div className="text-xs font-bold text-white line-clamp-1">
                    {stage.round_name}
                  </div>
                  <div className="text-[11px] font-bold text-[#A78BFA] group-hover:text-[#C4B5FD] inline-flex items-center gap-1">
                    <span>{isBusy ? 'Starting...' : oa ? 'Start OA' : 'Start Interview'}</span>
                    <ArrowRight className="h-3 w-3" />
                  </div>
                </button>
              );
            })}
          </div>

          <div className="grid gap-4 w-full">
            {data.company.hiring_stages.map((stage: any, idx: number) => {
              const rNum = stage.round_number || idx + 1;
              const isOA = isOARound(stage);
              const roundAttempts = isOA
                ? oaHistory
                : interviewHistory.filter((s) => Number(s.round_number) === Number(rNum));
              const completedScores = roundAttempts
                .filter((a: any) => a.status === 'completed' || a.status === 'submitted')
                .map((a: any) => Number(isOA ? a.accuracy : a.overall_score || 0));
              const bestScore = completedScores.length > 0 ? Math.max(...completedScores) : null;
              const isHistoryOpen = expandedHistoryRound === rNum;

              return (
              <div
                key={idx}
                className="p-5 rounded-xl border border-white/[0.08] bg-white/[0.03] hover:border-[#8B5CF6]/30 hover:bg-white/[0.04] space-y-3.5 transition-all shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-3">
                    <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white/[0.05] border border-[#8B5CF6]/25 text-[#C4B5FD] font-bold text-xs shrink-0 font-mono">
                      {rNum}
                    </span>
                    <h3 className="font-bold text-base text-white">
                      {stage.round_name}
                    </h3>
                    {bestScore !== null && (
                      <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-emerald-950/60 border border-emerald-700/40 text-emerald-300">
                        Best: {Math.round(bestScore)}%
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {stage.round_type && (
                      <span className="text-[11px] font-semibold px-2 py-0.5 rounded bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] font-mono capitalize">
                        {stage.round_type.replace('_', ' ')}
                      </span>
                    )}
                    {stage.difficulty && (
                      <span className={`text-[11px] font-semibold px-2 py-0.5 rounded border font-mono ${
                        stage.difficulty === 'Hard' ? 'bg-rose-950/60 text-rose-300 border-rose-900' :
                        stage.difficulty === 'Medium' ? 'bg-amber-950/60 text-amber-300 border-amber-900' :
                        'bg-emerald-950/60 text-emerald-300 border-emerald-900'
                      }`}>
                        {stage.difficulty}
                      </span>
                    )}
                    <button
                      type="button"
                      onClick={() => setExpandedHistoryRound(isHistoryOpen ? null : rNum)}
                      className={`text-[11px] py-1.5 px-3 rounded-lg border inline-flex items-center gap-1.5 font-bold transition ${
                        isHistoryOpen
                          ? 'border-indigo-500 bg-white/[0.05] text-white'
                          : 'border-white/[0.10] bg-white/[0.03] hover:bg-white/[0.05] text-zinc-200'
                      }`}
                      title={`View your performance history for Round ${rNum}`}
                    >
                      <History className="h-3 w-3 text-[#A78BFA]" />
                      <span>History ({roundAttempts.length})</span>
                    </button>
                    {isOA ? (
                      <button
                        onClick={handleStartOA}
                        disabled={startingOA}
                        className="primary-btn text-[11px] py-1.5 px-3 inline-flex items-center gap-1.5 font-bold bg-emerald-600 hover:bg-emerald-700 text-white cursor-pointer"
                        title="Start this company's Online Assessment simulation"
                      >
                        <Play className="h-3 w-3 fill-white" />
                        <span>{startingOA ? 'Starting OA...' : 'Start OA'}</span>
                      </button>
                    ) : (
                      <button
                        onClick={() => handleStartInterviewRound(rNum)}
                        disabled={startingRoundNum !== null}
                        className="primary-btn text-[11px] py-1.5 px-3 inline-flex items-center gap-1.5 font-bold bg-zinc-100 hover:bg-white text-[#08090C] cursor-pointer disabled:opacity-50"
                        title="Start Voice-Enabled Technical Interview for this round"
                      >
                        <Mic className="h-3 w-3" />
                        <span>
                          {startingRoundNum === rNum
                            ? 'Launching...'
                            : 'Start Voice Interview'}
                        </span>
                      </button>
                    )}
                  </div>
                </div>

                {/* Round-Specific Stored Performance History Panel */}
                {isHistoryOpen && (
                  <div className="rounded-xl border border-[#8B5CF6]/25 bg-[#08090C] p-4 space-y-2.5">
                    <div className="flex items-center justify-between border-b border-white/[0.06] pb-2">
                      <span className="text-xs font-bold text-[#C4B5FD] flex items-center gap-1.5">
                        <History className="h-3.5 w-3.5" />
                        {data.company.name} • Round {rNum} Performance History
                      </span>
                      <span className="text-[10px] font-mono text-zinc-400">
                        {roundAttempts.length} stored record(s)
                      </span>
                    </div>

                    {roundAttempts.length === 0 ? (
                      <p className="text-xs text-zinc-400 py-1">
                        No past attempts recorded for this round yet. Start this round to track your scores, skill updates, and feedback over time.
                      </p>
                    ) : (
                      <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                        {roundAttempts.map((item: any) =>
                          isOA ? (
                            <div
                              key={item.attempt_id}
                              className="rounded-lg border border-white/[0.06] bg-[#0E1015] p-3 flex flex-wrap items-center justify-between gap-2 text-xs"
                            >
                              <div className="space-y-1">
                                <div className="flex items-center gap-2">
                                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                                    item.status === 'submitted' ? 'bg-emerald-950/60 text-emerald-300' : 'bg-amber-950/60 text-amber-300'
                                  }`}>
                                    {item.status === 'submitted' ? 'Completed' : 'In Progress'}
                                  </span>
                                  <span className="font-mono font-bold text-white">
                                    Score: {item.score}/{item.total_possible} ({item.accuracy}%)
                                  </span>
                                </div>
                                <div className="text-[11px] text-zinc-400">
                                  {item.created_at ? new Date(item.created_at).toLocaleString() : ''}
                                </div>
                              </div>
                              <Link
                                to={`/companies/${companyId}/oa/${item.attempt_id}`}
                                className="py-1.5 px-3 rounded-lg bg-white/[0.06] hover:bg-[#25304a] border border-white/[0.10] text-[11px] font-bold text-[#DDD6FE] inline-flex items-center gap-1"
                              >
                                <span>{item.status === 'submitted' ? 'View Scorecard' : 'Resume'}</span>
                                <ArrowRight className="h-3 w-3" />
                              </Link>
                            </div>
                          ) : (
                            <div
                              key={item.session_id}
                              className="rounded-lg border border-white/[0.06] bg-[#0E1015] p-3 flex flex-wrap items-center justify-between gap-3 text-xs"
                            >
                              <div className="space-y-1 min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                                    item.status === 'completed'
                                      ? 'bg-emerald-950/60 text-emerald-300 border border-emerald-800/40'
                                      : 'bg-amber-950/60 text-amber-300 border border-amber-800/40'
                                  }`}>
                                    {item.status === 'completed' ? 'Completed' : item.current_state}
                                  </span>
                                  <span className="font-mono font-bold text-white">
                                    {item.status === 'completed' ? `Score: ${item.overall_score ?? item.technical_score}%` : `Q ${item.question_count}/${item.max_questions}`}
                                  </span>
                                  <span className="text-[10px] font-mono text-[#C4B5FD]">
                                    {item.difficulty_level} • {item.duration_minutes}m
                                  </span>
                                  <span className="text-[10px] text-zinc-400">
                                    {item.created_at ? new Date(item.created_at).toLocaleString() : ''}
                                  </span>
                                </div>
                                {item.topic_scores && Object.keys(item.topic_scores).length > 0 && (
                                  <div className="flex flex-wrap gap-1.5 pt-0.5">
                                    {Object.entries(item.topic_scores as Record<string, number>).slice(0, 4).map(([tp, sc]) => (
                                      <span key={tp} className="px-1.5 py-0.5 rounded bg-[#0B0D12] border border-white/[0.08] text-[10px] font-mono text-zinc-300">
                                        {tp}: <b className={sc >= 70 ? 'text-emerald-400' : sc >= 45 ? 'text-amber-400' : 'text-rose-400'}>{sc}%</b>
                                      </span>
                                    ))}
                                  </div>
                                )}
                                {item.summary && (
                                  <p className="text-[11px] text-zinc-400 line-clamp-2">{item.summary}</p>
                                )}
                              </div>

                              <Link
                                to={`/companies/${companyId}/interview/${item.session_id}`}
                                className="py-1.5 px-3 rounded-lg bg-white/[0.06] hover:bg-[#25304a] border border-white/[0.10] text-[11px] font-bold text-[#DDD6FE] inline-flex items-center gap-1 shrink-0"
                              >
                                <span>{item.status === 'completed' ? 'View Scorecard' : 'Resume Interview'}</span>
                                <ArrowRight className="h-3 w-3" />
                              </Link>
                            </div>
                          ),
                        )}
                      </div>
                    )}
                  </div>
                )}

                {/* What is asked in this round */}
                {stage.what_is_asked && (
                  <div className="bg-white/[0.03] p-3.5 rounded-lg border border-white/[0.08] text-xs sm:text-sm text-zinc-300 leading-relaxed">
                    <span className="font-bold text-white block mb-1">
                      📋 What is Asked in This Round:
                    </span>
                    {stage.what_is_asked}
                  </div>
                )}

                {/* Real Questions Asked */}
                {stage.questions && stage.questions.length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    <span className="text-xs font-bold text-zinc-400 uppercase tracking-wider block font-mono">
                      Target Problems & Questions Asked:
                    </span>
                    <ul className="space-y-1">
                      {stage.questions.map((q: string, qIdx: number) => (
                        <li key={qIdx} className="flex items-start gap-2 text-xs text-zinc-200">
                          <span className="text-[#A78BFA] font-bold mt-0.5">•</span>
                          <span>{q}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Topics & Tips */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-white/[0.06] text-xs">
                  {stage.topics && stage.topics.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] text-zinc-400 font-medium">Topics:</span>
                      {stage.topics.map((t: string) => (
                        <span key={t} className="px-2 py-0.5 rounded text-[11px] bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#C4B5FD] font-mono font-medium">
                          {t}
                        </span>
                      ))}
                    </div>
                  )}
                  {stage.tips && (
                    <span className="text-emerald-400 font-medium text-[11px] italic">
                      💡 Tip: {stage.tips}
                    </span>
                  )}
                </div>
              </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="p-4 sm:p-5 rounded-xl border border-white/[0.08] bg-white/[0.03] hover:border-[#8B5CF6]/30 hover:bg-white/[0.04] transition-all shadow-sm">
      <p className="text-xs font-semibold text-zinc-400">{label}</p>
      <p className="mt-2 text-2xl sm:text-3xl font-extrabold text-white font-mono">{value}</p>
    </div>
  );
}
