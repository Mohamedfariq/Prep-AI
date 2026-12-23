import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  Clock,
  Code2,
  ExternalLink,
  RefreshCw,
  SlidersHorizontal,
  Sparkles,
  Target,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ProblemSolverModal } from '../components/ProblemSolverModal';
import { EmptyState, LoadingState } from '../components/State';
import { api } from '../services/api';
import type { Company, PersonalizationBundle, Recommendation } from '../types/api';

const BUDGET_OPTIONS = [60, 120, 180, 240, 300, 360];

export function Recommendations() {
  const [companies, setCompanies] = useState<Company[]>([]);
  const [bundle, setBundle] = useState<PersonalizationBundle | null>(null);
  const [items, setItems] = useState<Recommendation[]>([]);
  const [viewMode, setViewMode] = useState<'topic' | 'pack'>('topic');
  const [categoryFilter, setCategoryFilter] = useState<'all' | 'DSA' | 'CS Fundamentals' | 'Languages'>('all');
  const [dailyMinutes, setDailyMinutes] = useState<number>(300);
  const [companyFilter, setCompanyFilter] = useState<string>('all');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [skillNotice, setSkillNotice] = useState<string | null>(null);
  const [activeQuestionId, setActiveQuestionId] = useState<string | null>(null);

  const loadRecommendations = useCallback(
    async (budgetOverride?: number, companyOverride?: string, isRefresh = false) => {
      try {
        if (isRefresh) setRefreshing(true);
        else setLoading(true);
        setError(null);

        const targetBudget = budgetOverride ?? dailyMinutes;
        const targetCompany = (companyOverride !== undefined ? companyOverride : companyFilter) || 'all';

        const [res, compRes] = await Promise.all([
          api.get<PersonalizationBundle>('/api/recommendations/personalized', {
            params: {
              daily_minutes: targetBudget,
              company_id: targetCompany,
              limit: 12,
            },
          }),
          companies.length === 0
            ? api.get('/api/companies', { params: { limit: 100 } }).catch(() => ({ data: { companies: [] } }))
            : Promise.resolve(null),
        ]);

        if (compRes?.data?.companies) {
          setCompanies(compRes.data.companies);
        }
        setBundle(res.data);
        setItems(res.data.questions || []);
      } catch (err: any) {
        setError(err?.response?.data?.detail || 'Failed to load personalized recommendations.');
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [dailyMinutes, companyFilter, companies.length],
  );

  useEffect(() => {
    loadRecommendations();
  }, [loadRecommendations]);

  async function handleRefresh() {
    try {
      setRefreshing(true);
      setError(null);
      await api.post('/api/recommendations/refresh', {
        daily_minutes: dailyMinutes,
        company_id: companyFilter || 'all',
        limit: 12,
      });
      await loadRecommendations(dailyMinutes, companyFilter, true);
    } catch (err: any) {
      setError(err?.response?.data?.detail || 'Unable to refresh recommendations.');
      setRefreshing(false);
    }
  }

  async function handleAction(id: string, type: 'save' | 'dismiss') {
    try {
      await api.post(`/api/recommendations/${id}/${type}`);
      setItems((current) => current.filter((item) => (item._id || item.question_id) !== id));
    } catch (err: any) {
      setError(err?.response?.data?.detail || `Failed to ${type} recommendation.`);
    }
  }

  if (loading) return <LoadingState label="Computing PostgreSQL & MMR personalized recommendations..." />;

  const summary = bundle?.summary;
  const utilization = summary?.budget_utilization_percent ?? 0;
  const allTopicGroups = bundle?.topic_wise_suggestions || [];
  const filteredTopicGroups = allTopicGroups.filter(
    (g) => categoryFilter === 'all' || g.category === categoryFilter,
  );
  const categoryCounts = {
    all: allTopicGroups.length,
    DSA: allTopicGroups.filter((g) => g.category === 'DSA').length,
    'CS Fundamentals': allTopicGroups.filter((g) => g.category === 'CS Fundamentals').length,
    Languages: allTopicGroups.filter((g) => g.category === 'Languages').length,
  };

  return (
    <div className="space-y-6 w-full min-w-0 pb-16">
      {/* Header + Controls */}
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center lg:justify-between gap-5">
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
              <span className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]" />
              Hybrid Recommender • Multi-Company Problem Solver
            </div>
            <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Recommendations</h1>
            <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light max-w-2xl">
              Ranked deterministically across companies using BKT skill gaps, forgetting decay, and Elo calibration. Open problems in fullscreen to run sample test cases and update your mastery.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <select
              value={companyFilter}
              onChange={(e) => {
                const val = e.target.value;
                setCompanyFilter(val);
                loadRecommendations(dailyMinutes, val, true);
              }}
              className="rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-100 focus:outline-none focus:border-[#8B5CF6]"
            >
              <option value="all" className="bg-[#0E1015]">All Companies (Multi-Company Mix)</option>
              {companies.map((c) => (
                <option key={c.company_id} value={c.company_id} className="bg-[#0E1015]">
                  {c.name}
                </option>
              ))}
            </select>

            <div className="flex items-center gap-1.5 rounded-xl bg-white/[0.03] border border-white/[0.08] px-3 py-2 text-xs text-zinc-300">
              <SlidersHorizontal className="h-3.5 w-3.5 text-[#A78BFA]" />
              <span>Daily Budget:</span>
              <select
                value={dailyMinutes}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  setDailyMinutes(val);
                  loadRecommendations(val, companyFilter, true);
                }}
                className="bg-transparent text-white font-medium focus:outline-none"
              >
                {BUDGET_OPTIONS.map((m) => (
                  <option key={m} value={m} className="bg-[#0E1015]">
                    {m} min
                  </option>
                ))}
              </select>
            </div>

            <button
              onClick={handleRefresh}
              disabled={refreshing}
              className="primary-btn text-xs py-2 px-4 flex items-center gap-1.5 disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              {refreshing ? 'Refreshing...' : 'Refresh Set'}
            </button>
          </div>
        </div>
      </section>

      {skillNotice && (
        <div className="rounded-2xl border border-emerald-500/20 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300 flex items-center justify-between gap-3">
          <span className="flex items-center gap-2">
            <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
            {skillNotice}
          </span>
          <button onClick={() => setSkillNotice(null)} className="text-emerald-300 hover:text-white">
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {error && (
        <div className="rounded-2xl border border-rose-500/20 bg-rose-500/10 px-4 py-3 text-xs text-rose-300 flex items-center justify-between gap-3">
          <span>{error}</span>
          <button
            onClick={() => loadRecommendations()}
            className="px-2.5 py-1 rounded-lg bg-rose-500/20 border border-rose-500/30 text-white font-medium"
          >
            Retry
          </button>
        </div>
      )}

      {/* Summary Telemetry Row */}
      {summary && (
        <section className="grid gap-4 md:grid-cols-3">
          <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-5 sm:p-6">
            <div className="flex items-center justify-between text-xs text-zinc-400">
              <span className="flex items-center gap-1.5 font-medium text-zinc-100">
                <Clock className="h-4 w-4 text-[#A78BFA]" /> Daily Time Utilization
              </span>
              <span className="font-mono font-medium text-[#C4B5FD] tabular-nums">{utilization}%</span>
            </div>
            <div className="mt-2.5 text-xl font-light text-white font-mono tabular-nums">
              {summary.total_estimated_minutes} / {summary.daily_budget_minutes} min
            </div>
            <div className="mt-3 h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
              <div
                className="h-full rounded-full bg-[#8B5CF6] transition-all"
                style={{ width: `${Math.min(100, utilization)}%` }}
              />
            </div>
            <p className="mt-2.5 text-[11px] font-mono text-zinc-500">
              {summary.count} problems packed • Elo {Math.round(summary.elo_rating)} ({summary.recommended_difficulty})
            </p>
          </div>

          <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-5 sm:p-6">
            <div className="flex items-center justify-between text-xs text-zinc-400">
              <span className="flex items-center gap-1.5 font-medium text-zinc-100">
                <Target className="h-4 w-4 text-emerald-400" /> {companyFilter === 'all' ? 'Multi-Company Mix' : summary.target_company} Coverage
              </span>
              <span className="font-mono font-medium text-emerald-300 tabular-nums">
                {summary.company_topic_coverage_percent}%
              </span>
            </div>
            <div className="mt-2.5 text-xl font-light text-white font-mono tabular-nums">
              {summary.unique_topics_count} Distinct Topics
            </div>
            <p className="mt-2.5 text-[11px] font-mono text-zinc-500">
              MMR diversity index: <span className="text-zinc-300">{summary.diversity_score}</span>
            </p>
          </div>

          <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-5 sm:p-6">
            <div className="flex items-center gap-1.5 text-xs font-medium text-zinc-100">
              <AlertTriangle className="h-4 w-4 text-amber-400" /> Weak &amp; Forgotten Topics
            </div>
            <div className="mt-3 flex flex-wrap gap-1.5">
              {(summary.weak_topics || []).slice(0, 4).map((w) => (
                <span
                  key={w.topic_id}
                  className="px-2 py-0.5 rounded-md bg-rose-500/10 border border-rose-500/20 text-[11px] font-mono text-rose-300"
                >
                  {w.topic}: {Math.round(w.prerequisite_adjusted_mastery * 100)}%
                </span>
              ))}
              {(summary.forgotten_topics || []).slice(0, 3).map((f) => (
                <span
                  key={`f-${f.topic_id}`}
                  className="px-2 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/20 text-[11px] font-mono text-amber-300"
                >
                  {f.topic} ({f.elapsed_days}d decay)
                </span>
              ))}
              {!(summary.weak_topics?.length || summary.forgotten_topics?.length) && (
                <span className="text-xs text-zinc-500">
                  {summary.is_cold_start ? 'Cold-start baseline active — solve problems to calibrate mastery.' : 'No critical weak or decaying topics.'}
                </span>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Question Cards Section: Topic-Wise (3 Questions per Topic across All Domains) or Daily Pack */}
      {bundle?.requires_diagnostic || summary?.requires_diagnostic ? (
        <EmptyState
          title="Complete the Diagnostic Assessment first"
          body="We do not show generic or mock recommendations. Take the multi-domain + coding Diagnostic Assessment (or complete an OA / Interview) so every recommendation adapts to your verified skill levels."
          action={
            <Link to="/skill-profile?diagnostic=1" className="primary-btn text-xs py-2.5 px-5">
              Take Diagnostic Assessment
            </Link>
          }
        />
      ) : (
        <div className="space-y-5">
          {/* View Mode + Domain Category Filter Bar */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              {(['all', 'DSA', 'CS Fundamentals', 'Languages'] as const).map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => {
                    setCategoryFilter(cat);
                    setViewMode('topic');
                  }}
                  className={`px-3.5 py-1.5 rounded-xl border text-xs font-medium transition ${
                    viewMode === 'topic' && categoryFilter === cat
                      ? 'bg-[#8B5CF6]/20 border-[#8B5CF6]/50 text-[#C4B5FD]'
                      : 'bg-white/[0.03] border-white/[0.08] text-zinc-400 hover:text-white'
                  }`}
                >
                  {cat === 'all' ? 'All Domains' : cat} ({categoryCounts[cat]})
                </button>
              ))}
            </div>

            <div className="inline-flex rounded-xl bg-white/[0.03] border border-white/[0.08] p-1 text-xs">
              <button
                type="button"
                onClick={() => setViewMode('topic')}
                className={`px-3 py-1 rounded-lg font-medium transition ${
                  viewMode === 'topic' ? 'bg-[#8B5CF6]/20 text-[#C4B5FD]' : 'text-zinc-400 hover:text-white'
                }`}
              >
                Topic-Wise (3 / Topic)
              </button>
              <button
                type="button"
                onClick={() => setViewMode('pack')}
                className={`px-3 py-1 rounded-lg font-medium transition ${
                  viewMode === 'pack' ? 'bg-[#8B5CF6]/20 text-[#C4B5FD]' : 'text-zinc-400 hover:text-white'
                }`}
              >
                Daily Budget Pack ({items.length})
              </button>
            </div>
          </div>

          {viewMode === 'topic' ? (
            filteredTopicGroups.length > 0 ? (
              <div className="space-y-5">
                {filteredTopicGroups.map((group) => {
                  const pct = Math.round((group.proficiency || 0) * 100);
                  const rawPct = Math.round((group.raw_mastery || 0) * 100);
                  const statusColor =
                    group.proficiency < 0.5
                      ? 'border-rose-500/30 bg-rose-500/10 text-rose-300'
                      : group.proficiency < 0.75
                      ? 'border-amber-500/30 bg-amber-500/10 text-amber-300'
                      : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300';

                  return (
                    <section
                      key={group.topic_id}
                      className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-5 sm:p-6 space-y-4"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-white/[0.06] pb-3.5">
                        <div className="flex flex-wrap items-center gap-2.5">
                          <h2 className="text-lg font-medium text-zinc-100 font-display">{group.topic_name}</h2>
                          <span className="px-2.5 py-0.5 rounded-md bg-white/[0.05] border border-white/[0.08] text-[10px] font-mono text-[#C4B5FD]">
                            {group.category}
                          </span>
                          <span className={`px-2.5 py-0.5 rounded-md border text-[10px] font-mono ${statusColor}`}>
                            {group.status_label} • {pct}%
                          </span>
                          {group.mistake_count > 0 && (
                            <span className="px-2 py-0.5 rounded-md bg-rose-500/10 border border-rose-500/20 text-[10px] font-mono text-rose-300">
                              {group.mistake_count} Mistake Tag{group.mistake_count > 1 ? 's' : ''}
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] font-mono text-zinc-400">
                          BKT {rawPct}% • {group.attempts} attempt{group.attempts === 1 ? '' : 's'} • {group.questions.length} suggested
                        </div>
                      </div>

                      <div className="grid gap-4 md:grid-cols-3">
                        {group.questions.map((q) => {
                          const qDiffBadge =
                            q.difficulty === 'Easy'
                              ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/20'
                              : q.difficulty === 'Hard'
                              ? 'bg-rose-500/10 text-rose-300 border-rose-500/20'
                              : 'bg-amber-500/10 text-amber-300 border-amber-500/20';

                          return (
                            <article
                              key={`${group.topic_id}-${q.question_id}`}
                              className="rounded-2xl bg-white/[0.03] border border-white/[0.07] p-4 flex flex-col justify-between gap-3 hover:border-white/[0.14] transition-all"
                            >
                              <div className="space-y-2.5">
                                <div className="flex flex-wrap items-center justify-between gap-1.5">
                                  <span className="px-2 py-0.5 rounded-md bg-white/[0.05] text-[10px] font-mono text-zinc-300 truncate max-w-[140px]">
                                    {q.company}
                                  </span>
                                  <div className="flex items-center gap-1.5">
                                    <span className="px-2 py-0.5 rounded-md bg-[#8B5CF6]/15 text-[10px] font-mono text-[#C4B5FD] uppercase">
                                      {q.question_type === 'mcq' ? 'Concept MCQ' : 'Coding'}
                                    </span>
                                    <span className={`px-2 py-0.5 rounded-md border text-[10px] font-mono ${qDiffBadge}`}>
                                      {q.difficulty}
                                    </span>
                                  </div>
                                </div>

                                <h3 className="text-sm font-medium text-zinc-100 leading-snug line-clamp-3">
                                  {q.title}
                                </h3>

                                <p className="text-[11px] text-zinc-400 leading-relaxed flex items-start gap-1.5">
                                  <Sparkles className="h-3 w-3 text-[#A78BFA] shrink-0 mt-0.5" />
                                  <span>{(q.reasons && q.reasons[0]) || q.reason}</span>
                                </p>
                              </div>

                              <div className="flex items-center justify-between gap-2 pt-2.5 border-t border-white/[0.06]">
                                <span className="text-[10px] font-mono text-zinc-500 flex items-center gap-1">
                                  <Clock className="h-3 w-3" /> ~{q.estimated_minutes || 20}m
                                </span>
                                <div className="flex items-center gap-1.5">
                                  {q.leetcode_url && (
                                    <a
                                      href={q.leetcode_url}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="secondary-btn text-[11px] py-1.5 px-2.5 flex items-center gap-1"
                                    >
                                      <ExternalLink className="h-3 w-3" /> LC
                                    </a>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => setActiveQuestionId(q.question_id)}
                                    className="primary-btn text-[11px] py-1.5 px-3.5 flex items-center gap-1.5"
                                  >
                                    <Code2 className="h-3 w-3" /> Solve
                                  </button>
                                </div>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </section>
                  );
                })}
              </div>
            ) : (
              <EmptyState
                title="No topic-wise questions found for this category."
                body="Try switching to All Domains or refreshing recommendations."
                action={
                  <button onClick={() => setCategoryFilter('all')} className="primary-btn text-xs py-2 px-4">
                    Show All Domains
                  </button>
                }
              />
            )
          ) : items.length > 0 ? (
            <div className="grid gap-5 xl:grid-cols-2">
              {items.map((item) => {
                const diffBadge =
                  item.difficulty === 'Easy'
                    ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/20'
                    : item.difficulty === 'Hard'
                    ? 'bg-rose-500/10 text-rose-300 border-rose-500/20'
                    : 'bg-amber-500/10 text-amber-300 border-amber-500/20';
                const cardId = item._id || item.question_id;
                const reasonsList = item.reasons?.length ? item.reasons : [item.reason];

                return (
                  <article
                    className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 hover:bg-white/[0.04] hover:border-white/[0.12] transition-all flex flex-col justify-between"
                    key={cardId}
                  >
                    <div>
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="px-2 py-0.5 rounded-md bg-white/[0.05] text-[10px] font-mono text-[#C4B5FD]">
                            {item.company || 'Multi-Company'}
                          </span>
                          <span className="px-2 py-0.5 rounded-md bg-white/[0.04] text-[10px] font-mono text-zinc-300">
                            {item.topic}
                          </span>
                          <span className={`px-2 py-0.5 rounded-md border text-[10px] font-mono ${diffBadge}`}>
                            {item.difficulty}
                          </span>
                          {item.policy && (
                            <span
                              title={`Selection policy: ${item.policy}${item.model_version ? ` (${item.model_version})` : ''}`}
                              className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[10px] font-mono text-zinc-400"
                            >
                              {item.policy}
                            </span>
                          )}
                          {item.is_exploration && (
                            <span
                              title="Thompson sampling exploration slot"
                              className="px-2 py-0.5 rounded-md bg-sky-500/10 border border-sky-500/20 text-[10px] font-mono text-sky-300"
                            >
                              Exploration
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 text-[11px] font-mono text-zinc-400">
                          <span className="flex items-center gap-1 text-zinc-500">
                            <Clock className="h-3 w-3" /> ~{item.estimated_minutes || 30}m
                          </span>
                          {typeof item.p_solve === 'number' && (
                            <span
                              title="Predicted probability of solving within target time"
                              className="px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-zinc-300"
                            >
                              P(solve) {Math.round(item.p_solve * 100)}%
                            </span>
                          )}
                          <span
                            title={`Why recommended: ${reasonsList.join(' • ')}`}
                            className="px-2 py-0.5 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/30 text-[#C4B5FD] font-medium cursor-help"
                          >
                            Score {Math.round((item.score || 0) * 100)}%
                          </span>
                        </div>
                      </div>

                      <h2 className="text-lg font-medium text-zinc-100 leading-snug font-display">{item.title}</h2>

                      <ul className="mt-3 space-y-1.5">
                        {reasonsList.slice(0, 3).map((r, idx) => (
                          <li key={idx} className="flex items-start gap-2 text-xs text-zinc-400 leading-relaxed">
                            <Sparkles className="h-3.5 w-3.5 text-[#A78BFA] shrink-0 mt-0.5" />
                            <span>{r}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <div className="mt-5 flex flex-wrap items-center justify-between gap-2.5 pt-4 border-t border-white/[0.06]">
                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => setActiveQuestionId(item.question_id)}
                          className="primary-btn text-xs py-2 px-4 flex items-center gap-1.5"
                        >
                          <Code2 className="h-3.5 w-3.5" /> Solve
                        </button>
                        {item.leetcode_url && (
                          <a
                            href={item.leetcode_url}
                            target="_blank"
                            rel="noreferrer"
                            className="secondary-btn text-xs py-2 px-3 flex items-center gap-1"
                          >
                            <ExternalLink className="h-3.5 w-3.5" /> LeetCode
                          </a>
                        )}
                      </div>

                      <div className="flex items-center gap-2">
                        <button
                          className="px-3 py-1.5 rounded-xl bg-white/[0.04] border border-white/[0.08] text-zinc-300 hover:bg-white/[0.08] hover:text-white text-xs font-medium flex items-center gap-1.5 transition-all"
                          onClick={() => handleAction(cardId, 'save')}
                        >
                          <Bookmark className="h-3.5 w-3.5" /> Save
                        </button>
                        <button
                          className="px-3 py-1.5 rounded-xl bg-white/[0.04] border border-white/[0.08] text-zinc-300 hover:border-rose-500/40 hover:text-rose-400 text-xs font-medium flex items-center gap-1.5 transition-all"
                          onClick={() => handleAction(cardId, 'dismiss')}
                        >
                          <X className="h-3.5 w-3.5" /> Dismiss
                        </button>
                      </div>
                    </div>
                  </article>
                );
              })}
            </div>
          ) : (
            <EmptyState
              title="No unsolved recommendations match the current filter."
              body="Try expanding your daily time budget or switching back to All Companies."
              action={
                <button onClick={handleRefresh} className="primary-btn text-xs py-2 px-4">
                  Refresh Recommendations
                </button>
              }
            />
          )}
        </div>
      )}

      {/* Fullscreen Problem Solver Workspace */}
      <ProblemSolverModal
        open={Boolean(activeQuestionId)}
        questionId={activeQuestionId}
        onClose={() => setActiveQuestionId(null)}
        onSubmitted={(summaryText) => {
          setSkillNotice(summaryText);
          setActiveQuestionId(null);
          loadRecommendations(dailyMinutes, companyFilter, true);
        }}
      />
    </div>
  );
}
