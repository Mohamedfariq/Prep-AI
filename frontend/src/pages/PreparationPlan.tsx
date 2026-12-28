import {
  ArrowRight,
  Bot,
  CalendarDays,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Code2,
  Flame,
  Gauge,
  GitCompare,
  HelpCircle,
  History,
  Play,
  RefreshCw,
  Sparkles,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { MCQDrillModal } from '../components/MCQDrillModal';
import { ProblemSolverModal } from '../components/ProblemSolverModal';
import { EmptyState, LoadingState } from '../components/State';
import { api } from '../services/api';
import type { Company, PreparationPlan as PrepPlanType, RoadmapItem } from '../types/api';
import { unlockAudioSync } from '../utils/audioSession';

interface CompareDiffResult {
  from_version: { id: string; version: number; readiness_score: number; created_at: string };
  to_version: { id: string; version: number; readiness_score: number; created_at: string };
  diff: {
    readiness_delta: number;
    budget_delta_hours: number;
    allocation_deltas: Array<{
      topic: string;
      previous_hours: number;
      current_hours: number;
      delta_hours: number;
      mastery_delta: number;
      status: string;
    }>;
    new_weaknesses: string[];
    resolved_weaknesses: string[];
  };
  change_reasons: Array<{ category: string; topic?: string | null; delta: number; summary: string }>;
}

const STAGE_STYLE: Record<string, string> = {
  Fundamentals: 'bg-sky-500/10 border-sky-500/20 text-sky-300',
  'Company-Specific OA': 'bg-[#8B5CF6]/10 border-[#8B5CF6]/25 text-[#C4B5FD]',
  'Technical Interview Preparation': 'bg-amber-500/10 border-amber-500/20 text-amber-300',
  'Mock Assessments': 'bg-emerald-500/10 border-emerald-500/20 text-emerald-300',
};

export function PreparationPlan() {
  const navigate = useNavigate();
  const [companies, setCompanies] = useState<Company[]>([]);
  const [selectedCompany, setSelectedCompany] = useState<string>('amazon');
  const [weeklyHours, setWeeklyHours] = useState<number>(10);
  const [planWeeks, setPlanWeeks] = useState<number>(4);
  const [plan, setPlan] = useState<PrepPlanType | null>(null);
  const [history, setHistory] = useState<PrepPlanType[]>([]);
  const [activeWeek, setActiveWeek] = useState<number>(1);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [launchingItemId, setLaunchingItemId] = useState<string | null>(null);
  const [activityFeedback, setActivityFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  // Fullscreen Solver & MCQ Drill Modals
  const [solverTarget, setSolverTarget] = useState<{ questionId: string; planItemId: string } | null>(null);
  const [mcqTarget, setMcqTarget] = useState<{ taskId: string; itemId: string } | null>(null);

  // Version-Diff Drawer state
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [fromId, setFromId] = useState<string>('');
  const [toId, setToId] = useState<string>('');
  const [diffResult, setDiffResult] = useState<CompareDiffResult | null>(null);
  const [diffLoading, setDiffLoading] = useState(false);

  const loadPlanAndHistory = useCallback(async (companySlug?: string) => {
    try {
      setLoading(true);
      setError(null);
      const [compRes, currentRes] = await Promise.all([
        api.get('/api/companies', { params: { limit: 100 } }).catch(() => ({ data: { companies: [] } })),
        api.get<PrepPlanType>('/api/plans/current', {
          params: companySlug ? { company_id: companySlug } : undefined,
        }),
      ]);

      const compList: Company[] = compRes.data?.companies || [];
      setCompanies(compList);

      const loadedPlan = currentRes.data;
      setPlan(loadedPlan);
      setSelectedCompany(loadedPlan.company_id);
      setWeeklyHours(loadedPlan.weekly_study_hours);
      setPlanWeeks(loadedPlan.plan_weeks);
      setActiveWeek(1);

      const histRes = await api.get<{ versions: PrepPlanType[] }>('/api/plans/history', {
        params: { company_id: loadedPlan.company_id, limit: 25 },
      });
      const vers = histRes.data?.versions || [];
      setHistory(vers);
      if (vers.length >= 2) {
        setToId(vers[0].id);
        setFromId(vers[1].id);
      } else if (vers.length === 1) {
        setToId(vers[0].id);
        setFromId(vers[0].id);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to load company preparation plan.');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadPlanAndHistory();
  }, [loadPlanAndHistory]);

  async function handleGenerateVersion(trigger = 'manual') {
    try {
      setGenerating(true);
      setError(null);
      const res = await api.post<PrepPlanType>('/api/plans/generate', {
        company_id: selectedCompany,
        weekly_hours: weeklyHours,
        plan_weeks: planWeeks,
        trigger_reason: trigger,
      });
      const newPlan = res.data;
      setPlan(newPlan);
      setActiveWeek(1);

      const histRes = await api.get<{ versions: PrepPlanType[] }>('/api/plans/history', {
        params: { company_id: newPlan.company_id, limit: 25 },
      });
      const vers = histRes.data?.versions || [];
      setHistory(vers);
      if (vers.length >= 2) {
        setToId(vers[0].id);
        setFromId(vers[1].id);
      }
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Failed to generate new plan version.');
    } finally {
      setGenerating(false);
    }
  }

  async function handleLaunchItem(taskId: string, item: RoadmapItem) {
    if (!plan) return;
    setError(null);

    if (item.type === 'coding_problem' && item.question_id) {
      setSolverTarget({ questionId: item.question_id, planItemId: item.item_id });
      return;
    }

    if (item.type === 'mcq_quiz') {
      setMcqTarget({ taskId, itemId: item.item_id });
      return;
    }

    if (item.type === 'mock_oa') {
      try {
        setLaunchingItemId(item.item_id);
        const compSlug = item.company_id || plan.company_id || 'amazon';
        const res = await api.post('/api/oa/start', { company_id: compSlug });
        navigate(`/companies/${compSlug}/oa/${res.data.attempt_id}`);
      } catch (err: any) {
        setError(err?.response?.data?.detail || 'Unable to launch Mock OA.');
      } finally {
        setLaunchingItemId(null);
      }
      return;
    }

    if (item.type === 'mock_interview') {
      unlockAudioSync();
      try {
        setLaunchingItemId(item.item_id);
        const compSlug = item.company_id || plan.company_id || 'amazon';
        const res = await api.post('/api/interview/start', {
          company_id: compSlug,
          round_number: item.round_number || 2,
          interaction_mode: 'voice',
          duration_minutes: 30,
        });
        navigate(`/companies/${compSlug}/interview/${res.data.session_id}`);
      } catch (err: any) {
        setError(err?.response?.data?.detail || 'Unable to launch Mock Interview.');
      } finally {
        setLaunchingItemId(null);
      }
    }
  }

  async function runCompare(baselineId: string, targetId: string) {
    if (!baselineId || !targetId) return;
    try {
      setDiffLoading(true);
      const res = await api.get<CompareDiffResult>('/api/plans/compare', {
        params: { from_id: baselineId, to_id: targetId },
      });
      setDiffResult(res.data);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to compare plan versions.');
    } finally {
      setDiffLoading(false);
    }
  }

  useEffect(() => {
    if (drawerOpen && fromId && toId) {
      runCompare(fromId, toId);
    }
  }, [drawerOpen, fromId, toId]);

  if (loading) return <LoadingState label="Building your company-specific preparation roadmap..." />;

  if (plan?.requires_diagnostic) {
    return (
      <div className="space-y-6 w-full min-w-0 pb-16">
        <EmptyState
          title="Diagnostic Assessment Required for Personalized Roadmap"
          body={
            plan.message ||
            'Your preparation plan is strictly computed from your verified skill profile. Complete the Diagnostic Assessment (or an OA/Interview) so weekly hours and daily coding tasks match your real skill gaps.'
          }
          action={
            <Link to="/skill-profile?diagnostic=1" className="primary-btn text-xs py-2.5 px-5 inline-flex items-center gap-2">
              <ClipboardCheck className="h-4 w-4" /> Take Diagnostic Assessment
            </Link>
          }
        />
      </div>
    );
  }

  const currentWeek = plan?.weekly_roadmap.find((w) => w.week_number === activeWeek) || plan?.weekly_roadmap[0];
  const rb = plan?.readiness_breakdown;

  return (
    <div className="space-y-6 w-full min-w-0 pb-16">
      {/* Header + Plan Controls */}
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col xl:flex-row xl:items-center xl:justify-between gap-5">
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              Versioned Preparation Planner • v{plan?.version || 1} ({plan?.trigger_reason || 'initial'})
            </div>
            <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">
              {plan?.company_name || 'Company'} Preparation Plan
            </h1>
            <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
              Each day pairs executable coding problems, curated MCQs, and company OA / Interview simulations. Completing activities automatically updates your BKT skill mastery and readiness.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={selectedCompany}
              onChange={(e) => {
                setSelectedCompany(e.target.value);
                loadPlanAndHistory(e.target.value);
              }}
              className="rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-[#8B5CF6]"
            >
              {companies.length ? (
                companies.map((c) => (
                  <option key={c.company_id} value={c.company_id} className="bg-[#0E1015]">
                    {c.name}
                  </option>
                ))
              ) : (
                <option value={selectedCompany}>{plan?.company_name || selectedCompany}</option>
              )}
            </select>

            <label className="flex items-center gap-1.5 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-300">
              <span>Hours/wk:</span>
              <input
                type="number"
                min={2}
                max={60}
                value={weeklyHours}
                onChange={(e) => setWeeklyHours(Number(e.target.value))}
                className="w-12 bg-transparent text-white font-mono font-medium focus:outline-none"
              />
            </label>

            <select
              value={planWeeks}
              onChange={(e) => setPlanWeeks(Number(e.target.value))}
              className="rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100 focus:outline-none"
            >
              {[2, 4, 6, 8].map((w) => (
                <option key={w} value={w} className="bg-[#0E1015]">
                  {w} Weeks
                </option>
              ))}
            </select>

            <button
              onClick={() => handleGenerateVersion('manual')}
              disabled={generating}
              className="primary-btn text-xs py-2 px-4 flex items-center gap-1.5 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${generating ? 'animate-spin' : ''}`} />
              {generating ? 'Saving Version...' : 'Generate New Version'}
            </button>

            <button
              onClick={() => setDrawerOpen(true)}
              className="secondary-btn text-xs py-2 px-3.5 flex items-center gap-1.5"
            >
              <GitCompare className="h-3.5 w-3.5" /> Version Diff ({history.length})
            </button>
          </div>
        </div>
      </section>

      {error && (
        <div className="rounded-2xl border border-rose-500/20 bg-rose-500/10 px-4 py-3 text-xs text-rose-300 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="text-rose-300 hover:text-white">
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {activityFeedback && (
        <div className="rounded-2xl border border-emerald-500/20 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300 flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
            {activityFeedback}
          </span>
          <button onClick={() => setActivityFeedback(null)} className="text-emerald-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {!plan ? (
        <EmptyState
          title="No preparation plan generated yet."
          body="Select your target company and weekly study hours to generate version 1 of your preparation roadmap."
          action={
            <button onClick={() => handleGenerateVersion('initial')} className="primary-btn text-xs py-2 px-4">
              Generate Plan
            </button>
          }
        />
      ) : (
        <>
          {/* Readiness Meter & Weekly Topic Allocation */}
          <section className="grid gap-6 xl:grid-cols-[380px_minmax(0,1fr)]">
            <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 flex flex-col justify-between">
              <div>
                <div className="flex items-center justify-between border-b border-white/[0.06] pb-4">
                  <div className="flex items-center gap-2">
                    <Gauge className="h-4 w-4 text-[#A78BFA]" />
                    <h2 className="text-base font-medium text-zinc-100 font-display">Readiness Meter</h2>
                  </div>
                  <span className="text-[11px] font-mono text-zinc-500">
                    Updated {new Date(plan.created_at).toLocaleDateString()}
                  </span>
                </div>

                <div className="mt-6 flex items-center gap-5">
                  <div className="grid h-24 w-24 shrink-0 place-items-center rounded-full border-2 border-[#8B5CF6] bg-[#8B5CF6]/10">
                    <div className="text-center">
                      <div className="text-2xl font-medium text-white leading-none font-mono tabular-nums">
                        {Math.round(plan.readiness_score)}%
                      </div>
                      <div className="text-[9px] font-mono text-[#C4B5FD] mt-1 uppercase tracking-wider">Ready(c)</div>
                    </div>
                  </div>
                  <div className="text-xs text-zinc-300 space-y-1.5">
                    <p className="font-medium text-zinc-100">{plan.company_name} Syllabus Alignment</p>
                    <p className="text-[11px] text-zinc-500 leading-relaxed">
                      {rb?.disclaimer || 'Preparation readiness indicator; not a selection probability.'}
                    </p>
                  </div>
                </div>

                <div className="mt-6 space-y-3.5 text-xs">
                  <div>
                    <div className="text-[11px] font-medium text-amber-300 mb-1.5 flex items-center gap-1">
                      <Flame className="h-3.5 w-3.5" /> Stalled Topics (1.3× Boosted)
                    </div>
                    <div className="flex flex-wrap gap-1.5">
                      {(rb?.stalled_topics || []).length > 0 ? (
                        rb!.stalled_topics.map((t) => (
                          <span key={t} className="px-2 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/20 text-amber-300 text-[11px] font-mono">
                            {t}
                          </span>
                        ))
                      ) : (
                        <span className="text-[11px] text-zinc-500">None detected currently</span>
                      )}
                    </div>
                  </div>

                  <div>
                    <div className="text-[11px] font-medium text-rose-300 mb-1.5">Weak Priority Topics</div>
                    <div className="flex flex-wrap gap-1.5">
                      {(rb?.weak_topics || []).length > 0 ? (
                        rb!.weak_topics.slice(0, 6).map((t) => (
                          <span key={t} className="px-2 py-0.5 rounded-md bg-rose-500/10 border border-rose-500/20 text-rose-300 text-[11px] font-mono">
                            {t}
                          </span>
                        ))
                      ) : (
                        <span className="text-[11px] text-zinc-500">No weak company topics</span>
                      )}
                    </div>
                  </div>

                  <div>
                    <div className="text-[11px] font-medium text-emerald-300 mb-1.5">Strong Topics (Lending Surplus Hours)</div>
                    <div className="flex flex-wrap gap-1.5">
                      {(rb?.strong_topics || []).length > 0 ? (
                        rb!.strong_topics.slice(0, 6).map((t) => (
                          <span key={t} className="px-2 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-300 text-[11px] font-mono">
                            {t}
                          </span>
                        ))
                      ) : (
                        <span className="text-[11px] text-zinc-500">Build mastery &gt;85% to unlock surplus lending</span>
                      )}
                    </div>
                  </div>
                </div>
              </div>

              <div className="mt-6 pt-4 border-t border-white/[0.06] flex items-center justify-between text-xs">
                <span className="text-zinc-500 font-mono">Version {plan.version} • {plan.weekly_study_hours}h/wk</span>
                <Link to="/recommendations" className="text-[#C4B5FD] hover:text-white font-medium flex items-center gap-1 transition-colors">
                  Recommended Problems <ArrowRight className="h-3.5 w-3.5" />
                </Link>
              </div>
            </div>

            {/* Topic Allocations & Readiness Contributions */}
            <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/[0.06] pb-4">
                <div>
                  <h2 className="text-base font-medium text-zinc-100 font-display">Weekly Topic Hour Allocation &amp; Readiness Contributions</h2>
                  <p className="text-xs text-zinc-500 mt-0.5">
                    Sum strictly normalized to <span className="font-mono text-zinc-200">{plan.weekly_study_hours} hrs/week</span>
                  </p>
                </div>
                <span className="px-2.5 py-1 rounded-lg bg-white/[0.04] border border-white/[0.08] font-mono text-xs text-[#C4B5FD]">
                  {plan.topic_allocations.reduce((s, t) => s + t.allocated_hours, 0).toFixed(2)}h total
                </span>
              </div>

              <div className="mt-5 space-y-3 max-h-[340px] overflow-y-auto pr-1">
                {plan.topic_allocations.map((row) => (
                  <div key={row.topic} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-3.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-medium text-zinc-100">{row.topic}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded border text-[10px] font-mono uppercase ${
                            row.status === 'stalled'
                              ? 'border-amber-500/25 bg-amber-500/10 text-amber-300'
                              : row.status === 'strong'
                              ? 'border-emerald-500/25 bg-emerald-500/10 text-emerald-300'
                              : row.status === 'weak'
                              ? 'border-rose-500/25 bg-rose-500/10 text-rose-300'
                              : 'border-white/[0.08] bg-white/[0.04] text-zinc-300'
                          }`}
                        >
                          {row.status}
                        </span>
                        {row.stalled_boosted && (
                          <span className="text-[10px] font-mono text-amber-300">1.3× boost</span>
                        )}
                        {row.borrowed_delta_hours !== 0 && (
                          <span className={`text-[10px] font-mono ${row.borrowed_delta_hours > 0 ? 'text-emerald-300' : 'text-zinc-500'}`}>
                            {row.borrowed_delta_hours > 0 ? `+${row.borrowed_delta_hours}h rebalanced` : `${row.borrowed_delta_hours}h lent`}
                          </span>
                        )}
                      </div>

                      <div className="flex items-center gap-3 font-mono">
                        <span className="text-zinc-500">
                          Weight {Math.round(row.weight * 100)}% • Mastery {Math.round(row.mastery * 100)}%
                        </span>
                        <span className="text-[#C4B5FD] font-medium">
                          {row.allocated_hours}h ({row.allocated_minutes}m)
                        </span>
                      </div>
                    </div>

                    <div className="mt-2.5 h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[#8B5CF6]"
                        style={{ width: `${Math.min(100, row.allocation_share_percent * 2.2)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </section>

          {/* Interactive Weekly Roadmap */}
          <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8">
            <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-white/[0.06] pb-4">
              <div>
                <div className="flex items-center gap-2">
                  <CalendarDays className="h-4 w-4 text-[#A78BFA]" />
                  <h2 className="text-lg font-medium text-zinc-100 font-display">Weekly Practice Roadmap</h2>
                </div>
                <p className="text-xs text-zinc-500 mt-0.5">
                  Attempt daily Coding Problems (fullscreen IDE), MCQ Drills, Company OAs, and Voice Mock Interviews directly.
                </p>
              </div>

              <div className="flex flex-wrap gap-2">
                {plan.weekly_roadmap.map((w) => (
                  <button
                    key={w.week_number}
                    onClick={() => setActiveWeek(w.week_number)}
                    className={`px-3.5 py-1.5 rounded-xl text-xs font-medium border transition-all ${
                      w.week_number === (currentWeek?.week_number || 1)
                        ? 'bg-zinc-100 text-[#08090C] border-zinc-100'
                        : 'bg-white/[0.03] border-white/[0.08] text-zinc-400 hover:text-zinc-100 hover:bg-white/[0.06]'
                    }`}
                  >
                    Week {w.week_number}
                  </button>
                ))}
              </div>
            </div>

            {currentWeek && (
              <div className="mt-5 space-y-5">
                {(() => {
                  const allItems = currentWeek.days.flatMap((d) => d.items || []);
                  const totalActs = allItems.length || currentWeek.days.length;
                  const doneActs = allItems.length
                    ? allItems.filter((i) => i.completed).length
                    : currentWeek.days.filter((d) => d.completed).length;
                  const pct = totalActs ? Math.round((doneActs / totalActs) * 100) : 0;
                  return (
                    <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                      <div className="text-xs text-zinc-300">
                        <span className="font-medium text-zinc-100">{currentWeek.theme}</span> •{' '}
                        <span className="font-mono text-emerald-300 tabular-nums">
                          {doneActs} / {totalActs} activities completed ({pct}%)
                        </span>
                      </div>
                      <div className="w-full sm:w-56 h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
                        <div className="h-full rounded-full bg-emerald-400 transition-all" style={{ width: `${pct}%` }} />
                      </div>
                    </div>
                  );
                })()}

                {/* 4 Stage Summary Strip */}
                <div className="grid gap-3 grid-cols-2 lg:grid-cols-4">
                  {Object.entries(currentWeek.stage_minutes || {}).map(([stageName, mins]) => (
                    <div key={stageName} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-3.5">
                      <div className="text-[11px] font-mono text-zinc-500">{stageName}</div>
                      <div className="text-base font-light text-zinc-100 font-mono tabular-nums mt-1">{mins} min</div>
                    </div>
                  ))}
                </div>

                {/* Daily Schedule Cards with Attemptable Items */}
                <div className="grid gap-4 md:grid-cols-2">
                  {currentWeek.days.map((day) => {
                    const dayItems = day.items || [];
                    return (
                      <div
                        key={day.task_id}
                        className={`rounded-2xl border p-5 flex flex-col justify-between transition-all ${
                          day.completed
                            ? 'bg-emerald-500/[0.04] border-emerald-500/20'
                            : 'bg-white/[0.03] border-white/[0.06]'
                        }`}
                      >
                        <div>
                          <div className="flex items-center justify-between gap-2 mb-2.5">
                            <div className="flex items-center gap-2">
                              <span className="text-sm font-medium text-zinc-100 font-display">{day.day}</span>
                              {day.completed && (
                                <span className="px-2 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-[10px] font-mono text-emerald-300 flex items-center gap-1">
                                  <CheckCircle2 className="h-3 w-3" /> All Completed
                                </span>
                              )}
                            </div>
                            <span className="text-[11px] font-mono text-zinc-500 flex items-center gap-1">
                              <Clock className="h-3 w-3" /> {day.estimated_minutes} min
                            </span>
                          </div>

                          <div className="flex flex-wrap items-center gap-2 mb-3">
                            <span
                              className={`inline-block px-2 py-0.5 rounded-md border text-[10px] font-mono ${
                                STAGE_STYLE[day.stage] || 'bg-white/[0.04] border-white/[0.08] text-zinc-300'
                              }`}
                            >
                              {day.stage}
                            </span>
                            <span className="text-xs font-medium text-[#C4B5FD]">{day.topic}</span>
                          </div>

                          {/* Attemptable Daily Activities List */}
                          <div className="space-y-2 mt-2">
                            {dayItems.map((item) => {
                              const IconComp =
                                item.type === 'coding_problem'
                                  ? Code2
                                  : item.type === 'mcq_quiz'
                                  ? HelpCircle
                                  : item.type === 'mock_oa'
                                  ? ClipboardCheck
                                  : Bot;
                              const actionLabel =
                                item.type === 'coding_problem'
                                  ? item.completed
                                    ? 'Solve Again'
                                    : 'Solve Problem'
                                  : item.type === 'mcq_quiz'
                                  ? item.completed
                                    ? 'Retake Quiz'
                                    : 'Attempt Quiz'
                                  : item.type === 'mock_oa'
                                  ? 'Start Mock OA'
                                  : 'Start Interview';

                              return (
                                <div
                                  key={item.item_id}
                                  className={`rounded-xl border p-3 flex items-center justify-between gap-2.5 text-xs ${
                                    item.completed
                                      ? 'bg-emerald-500/[0.06] border-emerald-500/20'
                                      : 'bg-[#08090C]/70 border-white/[0.06]'
                                  }`}
                                >
                                  <div className="flex items-start gap-2.5 min-w-0">
                                    <IconComp
                                      className={`h-4 w-4 shrink-0 mt-0.5 ${
                                        item.completed ? 'text-emerald-400' : 'text-[#A78BFA]'
                                      }`}
                                    />
                                    <div className="min-w-0">
                                      <div className="font-medium text-zinc-100 truncate">{item.title}</div>
                                      <div className="text-[10px] font-mono text-zinc-500">
                                        {item.difficulty ? `${item.difficulty} • ` : ''}~{item.estimated_minutes}m
                                        {item.score_pct !== undefined ? ` • Scored ${item.score_pct}%` : ''}
                                        {item.last_verdict ? ` • ${item.last_verdict}` : ''}
                                      </div>
                                    </div>
                                  </div>

                                  <button
                                    type="button"
                                    disabled={launchingItemId === item.item_id}
                                    onClick={() => handleLaunchItem(day.task_id, item)}
                                    className={`shrink-0 px-3 py-1.5 rounded-lg text-[11px] font-semibold flex items-center gap-1 transition-all ${
                                      item.completed
                                        ? 'bg-emerald-500/15 border border-emerald-500/30 text-emerald-200 hover:bg-emerald-500/25'
                                        : 'bg-zinc-100 hover:bg-white text-[#08090C]'
                                    }`}
                                  >
                                    <Play className="h-3 w-3" />
                                    {launchingItemId === item.item_id ? 'Starting...' : actionLabel}
                                  </button>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </section>
        </>
      )}

      {/* Fullscreen Coding Problem Solver */}
      <ProblemSolverModal
        open={Boolean(solverTarget)}
        questionId={solverTarget?.questionId || null}
        planId={plan?.id}
        planItemId={solverTarget?.planItemId}
        onClose={() => setSolverTarget(null)}
        onSubmitted={(summaryText) => {
          setActivityFeedback(summaryText);
          setSolverTarget(null);
          loadPlanAndHistory(selectedCompany);
        }}
      />

      {/* Daily MCQ Drill Modal */}
      <MCQDrillModal
        open={Boolean(mcqTarget && plan)}
        planId={plan?.id || ''}
        taskId={mcqTarget?.taskId || null}
        itemId={mcqTarget?.itemId || null}
        onClose={() => setMcqTarget(null)}
        onCompleted={(summaryText) => {
          setActivityFeedback(summaryText);
          loadPlanAndHistory(selectedCompany);
        }}
      />

      {/* Version-Diff Drawer */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/75 backdrop-blur-sm">
          <div className="w-full max-w-xl h-full bg-[#0E1015] border-l border-white/[0.08] p-6 overflow-y-auto shadow-2xl flex flex-col gap-5">
            <div className="flex items-center justify-between border-b border-white/[0.06] pb-4">
              <div className="flex items-center gap-2">
                <History className="h-4 w-4 text-[#A78BFA]" />
                <h2 className="text-lg font-medium text-zinc-100 font-display">Plan Version History &amp; Diff</h2>
              </div>
              <button
                onClick={() => setDrawerOpen(false)}
                className="p-1.5 rounded-lg bg-white/[0.04] text-zinc-400 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {history.length < 2 ? (
              <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-5 text-xs text-zinc-300">
                Only version <span className="font-mono font-medium text-white">v{history[0]?.version || 1}</span> exists for{' '}
                {plan?.company_name}. Generate a new plan version or complete assessments to compare deltas.
              </div>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-[11px] text-zinc-500 mb-1">Baseline Version</label>
                    <select
                      value={fromId}
                      onChange={(e) => setFromId(e.target.value)}
                      className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100"
                    >
                      {history.map((v) => (
                        <option key={v.id} value={v.id} className="bg-[#0E1015]">
                          v{v.version} ({v.trigger_reason}) — {Math.round(v.readiness_score)}%
                        </option>
                      ))}
                    </select>
                  </div>
                  <div>
                    <label className="block text-[11px] text-zinc-500 mb-1">Target Version</label>
                    <select
                      value={toId}
                      onChange={(e) => setToId(e.target.value)}
                      className="w-full rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100"
                    >
                      {history.map((v) => (
                        <option key={v.id} value={v.id} className="bg-[#0E1015]">
                          v{v.version} ({v.trigger_reason}) — {Math.round(v.readiness_score)}%
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {diffLoading ? (
                  <LoadingState label="Comparing historical plan versions..." />
                ) : (
                  diffResult && (
                    <div className="space-y-4">
                      <div className="grid grid-cols-2 gap-3">
                        <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4">
                          <div className="text-[11px] text-zinc-500">Readiness Change</div>
                          <div className="mt-1 flex items-center gap-1.5 text-lg font-medium font-mono text-white">
                            {diffResult.diff.readiness_delta >= 0 ? (
                              <TrendingUp className="h-4 w-4 text-emerald-400" />
                            ) : (
                              <TrendingDown className="h-4 w-4 text-rose-400" />
                            )}
                            {diffResult.diff.readiness_delta >= 0 ? '+' : ''}
                            {diffResult.diff.readiness_delta} pts
                          </div>
                        </div>
                        <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4">
                          <div className="text-[11px] text-zinc-500">Weekly Budget Change</div>
                          <div className="mt-1 text-lg font-medium font-mono text-white">
                            {diffResult.diff.budget_delta_hours >= 0 ? '+' : ''}
                            {diffResult.diff.budget_delta_hours}h
                          </div>
                        </div>
                      </div>

                      <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 space-y-2">
                        <div className="text-xs font-medium text-white flex items-center gap-1.5">
                          <Sparkles className="h-3.5 w-3.5 text-[#A78BFA]" /> Why This Plan Changed
                        </div>
                        {diffResult.change_reasons.map((cr, idx) => (
                          <div key={idx} className="text-xs text-zinc-300 border-l-2 border-[#8B5CF6]/60 pl-2.5 py-0.5">
                            {cr.summary}
                          </div>
                        ))}
                      </div>

                      {diffResult.diff.allocation_deltas.length > 0 && (
                        <div className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 space-y-2">
                          <div className="text-xs font-medium text-white">Changed Topic Allocations</div>
                          {diffResult.diff.allocation_deltas.map((ad) => (
                            <div key={ad.topic} className="flex items-center justify-between text-xs py-1 border-b border-white/[0.06] last:border-0">
                              <span className="text-zinc-200 font-medium">{ad.topic}</span>
                              <span className="font-mono text-zinc-400">
                                {ad.previous_hours}h → {ad.current_hours}h{' '}
                                <span className={ad.delta_hours >= 0 ? 'text-emerald-300' : 'text-amber-300'}>
                                  ({ad.delta_hours >= 0 ? '+' : ''}{ad.delta_hours}h)
                                </span>
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )
                )}
              </>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
