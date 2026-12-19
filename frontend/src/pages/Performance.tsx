import {
  AlertTriangle,
  BarChart3,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  Code2,
  Gauge,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { EmptyState, LoadingState } from '../components/State';
import { api } from '../services/api';

type HistoryTab = 'timeline' | 'attempts' | 'oa' | 'interviews' | 'mistakes';

export function Performance() {
  const [data, setData] = useState<any>(null);
  const [tab, setTab] = useState<HistoryTab>('timeline');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .get('/api/candidate/performance')
      .then((response) => setData(response.data))
      .catch((err) => setError(err?.response?.data?.detail || 'Failed to load performance history.'))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState label="Loading your PostgreSQL performance history..." />;

  if (error) {
    return (
      <div className="rounded-3xl border border-rose-500/20 bg-rose-500/10 p-6 text-sm text-rose-300 backdrop-blur-xl">
        {error}
      </div>
    );
  }

  const summary = data?.summary || {};
  const benchmarks = data?.benchmarks || {};
  const scoreTrend = data?.score_trend || [];
  const recentAttempts = data?.recent_attempts || [];
  const oaHistory = data?.oa_history || [];
  const interviewHistory = data?.interview_history || [];
  const repeatedMistakes = data?.repeated_mistakes || [];

  const topicData = Object.entries(data?.topic_accuracy || {})
    .map(([topic, value]: any) => ({
      topic,
      accuracy: value.accuracy ?? (value.attempts ? Math.round((value.correct / value.attempts) * 100) : 0),
      attempts: value.attempts || 0,
    }))
    .sort((a, b) => b.attempts - a.attempts)
    .slice(0, 10);

  const diffData = ['Easy', 'Medium', 'Hard'].map((lvl) => {
    const row = data?.difficulty_accuracy?.[lvl];
    return {
      difficulty: lvl,
      attempts: row?.attempts || 0,
      correct: row?.correct || 0,
      accuracy: row?.accuracy || 0,
    };
  });

  const hasAnyActivity =
    (summary.attempts || 0) > 0 ||
    scoreTrend.length > 0 ||
    oaHistory.length > 0 ||
    interviewHistory.length > 0;

  return (
    <div className="space-y-6 w-full min-w-0 pb-16">
      <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none" />
        <div className="relative z-10 flex flex-col md:flex-row md:items-center md:justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08] text-zinc-300 font-mono text-[11px] mb-3">
              <span className="w-1.5 h-1.5 rounded-full bg-[#8B5CF6]" />
              SQL Analytics &amp; History
            </div>
            <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 tracking-tight font-display">Performance History</h1>
            <p className="mt-1.5 text-xs sm:text-sm text-zinc-400 font-light">
              Verified results across problem solves, Online Assessments, Technical Interviews, and study tasks.
            </p>
          </div>
          {benchmarks.speed_accuracy_classification && (
            <div className="rounded-2xl bg-white/[0.03] border border-white/[0.08] px-4 py-3 text-xs">
              <div className="text-zinc-500 font-mono text-[10px] uppercase tracking-wider">Speed vs Accuracy Profile</div>
              <div className="font-medium text-[#C4B5FD] mt-1">{benchmarks.speed_accuracy_classification}</div>
            </div>
          )}
        </div>
      </section>

      {/* KPI Row */}
      <section className="grid gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-5">
        <Stat label="Total Attempts" value={summary.questions_attempted ?? summary.attempts ?? 0} icon={<Code2 className="h-4 w-4 text-[#A78BFA]" />} />
        <Stat label="Correct Solves" value={summary.questions_solved ?? summary.correct ?? 0} icon={<CheckCircle2 className="h-4 w-4 text-emerald-400" />} />
        <Stat label="Overall Accuracy" value={`${summary.accuracy ?? 0}%`} icon={<BarChart3 className="h-4 w-4 text-sky-400" />} />
        <Stat
          label="Avg Solve Time"
          value={benchmarks.average_time_seconds ? `${Math.round(benchmarks.average_time_seconds)}s` : '—'}
          icon={<Clock className="h-4 w-4 text-amber-400" />}
        />
        <Stat label="Elo Rating" value={Math.round(summary.elo_rating ?? 1200)} icon={<Gauge className="h-4 w-4 text-[#C4B5FD]" />} />
      </section>

      {!hasAnyActivity ? (
        <EmptyState
          title="No recorded performance history yet."
          body="Solve recommended problems, complete daily plan tasks, or take a company OA / interview simulation to see real performance analytics."
          action={
            <Link className="primary-btn text-xs py-2 px-4" to="/recommendations">
              Solve Recommended Problems
            </Link>
          }
        />
      ) : (
        <>
          {/* Charts Row */}
          <section className="grid gap-6 lg:grid-cols-2">
            {/* Score Trend */}
            <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8">
              <div className="border-b border-white/[0.06] pb-3 mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-base font-medium text-zinc-100 flex items-center gap-2 font-display">
                    <TrendingUp className="h-4 w-4 text-[#A78BFA]" /> Score Trend Over Time
                  </h2>
                  <p className="text-xs text-zinc-500 mt-0.5">Chronological percentage scores across submissions</p>
                </div>
                <span className="text-xs font-mono text-zinc-500">{scoreTrend.length} events</span>
              </div>
              {scoreTrend.length > 0 ? (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={scoreTrend}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                      <XAxis dataKey="date" stroke="#52525b" tick={{ fill: '#71717a', fontSize: 11 }} />
                      <YAxis domain={[0, 100]} stroke="#52525b" tick={{ fill: '#71717a', fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E1015',
                          borderColor: 'rgba(255,255,255,0.1)',
                          color: '#f4f4f5',
                          borderRadius: '0.75rem',
                          fontSize: '12px',
                        }}
                      />
                      <Area type="monotone" dataKey="score" stroke="#8B5CF6" fill="#8B5CF6" fillOpacity={0.18} strokeWidth={2} />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-64 grid place-items-center text-xs text-zinc-500">
                  Submit problems or mocks to populate chronological score trends.
                </div>
              )}
            </div>

            {/* Topic Accuracy */}
            <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8">
              <div className="border-b border-white/[0.06] pb-3 mb-4 flex items-center justify-between">
                <div>
                  <h2 className="text-base font-medium text-zinc-100 font-display">Topic Accuracy</h2>
                  <p className="text-xs text-zinc-500 mt-0.5">Accuracy aggregated from persisted problem &amp; OA attempts</p>
                </div>
              </div>
              {topicData.length > 0 ? (
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={topicData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                      <XAxis dataKey="topic" stroke="#52525b" tick={{ fill: '#71717a', fontSize: 11 }} />
                      <YAxis domain={[0, 100]} stroke="#52525b" tick={{ fill: '#71717a', fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0E1015',
                          borderColor: 'rgba(255,255,255,0.1)',
                          color: '#f4f4f5',
                          borderRadius: '0.75rem',
                          fontSize: '12px',
                        }}
                      />
                      <Bar dataKey="accuracy" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <div className="h-64 grid place-items-center text-xs text-zinc-500">
                  No topic-level attempt breakdown available yet.
                </div>
              )}
            </div>
          </section>

          {/* Difficulty Breakdown */}
          <section className="grid gap-4 md:grid-cols-3">
            {diffData.map((d) => (
              <div key={d.difficulty} className="rounded-2xl bg-white/[0.02] border border-white/[0.06] p-5 flex items-center justify-between">
                <div>
                  <div className="text-xs font-medium text-zinc-100">{d.difficulty} Problems</div>
                  <div className="text-[11px] text-zinc-500 mt-0.5">
                    {d.correct} / {d.attempts} solved
                  </div>
                </div>
                <div className="text-xl font-light font-mono text-[#C4B5FD] tabular-nums">{d.accuracy}%</div>
              </div>
            ))}
          </section>

          {/* History Tabs */}
          <section className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-6 sm:p-8 space-y-4">
            <div className="flex flex-wrap gap-2 border-b border-white/[0.06] pb-4">
              {[
                { key: 'timeline', label: `All Activity (${scoreTrend.length})` },
                { key: 'attempts', label: `Problem Attempts (${recentAttempts.length})` },
                { key: 'oa', label: `OA Simulations (${oaHistory.length})` },
                { key: 'interviews', label: `Mock Interviews (${interviewHistory.length})` },
                { key: 'mistakes', label: `Repeated Mistakes (${repeatedMistakes.length})` },
              ].map((t) => (
                <button
                  key={t.key}
                  onClick={() => setTab(t.key as HistoryTab)}
                  className={`px-3.5 py-1.5 rounded-xl text-xs font-medium border transition-all ${
                    tab === t.key
                      ? 'bg-zinc-100 text-[#08090C] border-zinc-100'
                      : 'bg-white/[0.03] border-white/[0.08] text-zinc-400 hover:text-white hover:bg-white/[0.06]'
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>

            {tab === 'timeline' && (
              <div className="space-y-2.5">
                {scoreTrend.slice().reverse().map((ev: any) => (
                  <div key={ev.id} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded-md bg-white/[0.05] font-mono text-[10px] uppercase text-[#C4B5FD]">
                          {ev.event_type.replace('_', ' ')}
                        </span>
                        <span className="font-medium text-zinc-100 capitalize">
                          {ev.details?.title || ev.details?.activity || ev.company}
                        </span>
                      </div>
                      <div className="text-[11px] text-zinc-500 mt-1">
                        {ev.company} {ev.topic_id ? `• ${ev.topic_id}` : ''} • {ev.timestamp ? new Date(ev.timestamp).toLocaleString() : ev.date}
                      </div>
                    </div>
                    <div className="flex items-center gap-3 font-mono">
                      {ev.time_spent_seconds > 0 && <span className="text-zinc-500">{ev.time_spent_seconds}s</span>}
                      <span className="px-2.5 py-1 rounded-md bg-[#8B5CF6]/15 border border-[#8B5CF6]/30 text-[#C4B5FD] font-medium">
                        {ev.score}%
                      </span>
                    </div>
                  </div>
                ))}
                {!scoreTrend.length && <p className="text-xs text-zinc-500">No events logged yet.</p>}
              </div>
            )}

            {tab === 'attempts' && (
              <div className="space-y-2.5">
                {recentAttempts.map((a: any) => (
                  <div key={a.id} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div className="flex items-center gap-2.5">
                      {a.correct ? (
                        <CheckCircle2 className="h-4 w-4 text-emerald-400 shrink-0" />
                      ) : (
                        <XCircle className="h-4 w-4 text-rose-400 shrink-0" />
                      )}
                      <div>
                        <div className="font-medium text-zinc-100">{a.question_id}</div>
                        <div className="text-[11px] text-zinc-500">
                          {a.topic} • {a.difficulty} • {a.company} • {a.source_type}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-3 font-mono text-zinc-300">
                      <span>{Math.round(a.time_taken)}s</span>
                      <span className={a.correct ? 'text-emerald-300 font-medium' : 'text-rose-300 font-medium'}>
                        {a.correct ? 'Solved' : 'Attempted'}
                      </span>
                    </div>
                  </div>
                ))}
                {!recentAttempts.length && <p className="text-xs text-zinc-500">No individual problem attempts logged yet.</p>}
              </div>
            )}

            {tab === 'oa' && (
              <div className="space-y-2.5">
                {oaHistory.map((oa: any) => (
                  <div key={oa.id} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div className="flex items-center gap-2.5">
                      <ClipboardCheck className="h-4 w-4 text-[#A78BFA] shrink-0" />
                      <div>
                        <div className="font-medium text-zinc-100">{oa.company_name}</div>
                        <div className="text-[11px] text-zinc-500">
                          Status: {oa.status} • {oa.created_at ? new Date(oa.created_at).toLocaleString() : ''}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-3 font-mono">
                      <span className="text-zinc-300">
                        {oa.score}/{oa.total_possible_score} ({oa.accuracy}%)
                      </span>
                      <Link to={`/personalized-oa/${oa.id}`} className="text-[#C4B5FD] hover:text-white font-medium">
                        View →
                      </Link>
                    </div>
                  </div>
                ))}
                {!oaHistory.length && <p className="text-xs text-zinc-500">No OA simulations completed yet.</p>}
              </div>
            )}

            {tab === 'interviews' && (
              <div className="space-y-2.5">
                {interviewHistory.map((iv: any) => (
                  <div key={iv.id} className="rounded-2xl bg-white/[0.03] border border-white/[0.06] p-4 flex flex-wrap items-center justify-between gap-3 text-xs">
                    <div className="flex items-center gap-2.5">
                      <Bot className="h-4 w-4 text-emerald-400 shrink-0" />
                      <div>
                        <div className="font-medium text-zinc-100">{iv.company_name} — {iv.round_name}</div>
                        <div className="text-[11px] text-zinc-500">
                          {iv.round_type} • {iv.difficulty_level} • {iv.question_count} questions • {iv.status}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-3 font-mono">
                      <span className="text-emerald-300 font-medium">{iv.overall_score}%</span>
                      <Link to={`/interview/session/${iv.id}`} className="text-[#C4B5FD] hover:text-white font-medium">
                        Open →
                      </Link>
                    </div>
                  </div>
                ))}
                {!interviewHistory.length && <p className="text-xs text-zinc-500">No mock interviews completed yet.</p>}
              </div>
            )}

            {tab === 'mistakes' && (
              <div className="space-y-2.5">
                {repeatedMistakes.map((m: any, i: number) => (
                  <div key={i} className="rounded-2xl bg-amber-500/[0.05] border border-amber-500/20 p-4 flex items-center justify-between gap-3 text-xs">
                    <div className="flex items-center gap-2.5">
                      <AlertTriangle className="h-4 w-4 text-amber-400 shrink-0" />
                      <div>
                        <div className="font-medium text-zinc-100 capitalize">{m.error_tag}</div>
                        <div className="text-[11px] text-zinc-500">
                          Topic: {m.topic_id} • Last seen {m.most_recent_occurrence ? new Date(m.most_recent_occurrence).toLocaleDateString() : ''}
                        </div>
                      </div>
                    </div>
                    <span className="px-2.5 py-1 rounded-md bg-amber-500/15 border border-amber-500/25 font-mono font-medium text-amber-200">
                      {m.occurrence_count}× repeated
                    </span>
                  </div>
                ))}
                {!repeatedMistakes.length && (
                  <p className="text-xs text-zinc-500">No repeated mistake patterns (≥3 occurrences) detected.</p>
                )}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

function Stat({ label, value, icon }: { label: string; value: string | number; icon?: React.ReactNode }) {
  return (
    <div className="rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] p-5">
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-mono uppercase tracking-widest text-zinc-500">{label}</p>
        {icon}
      </div>
      <p className="mt-2.5 text-2xl sm:text-3xl font-light text-zinc-100 font-mono tabular-nums">{value}</p>
    </div>
  );
}
