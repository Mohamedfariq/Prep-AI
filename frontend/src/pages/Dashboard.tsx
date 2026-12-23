import {
  ArrowRight,
  BarChart3,
  CheckCircle2,
  ClipboardCheck,
  Clock,
  ExternalLink,
  FileText,
  Flame,
  PlayCircle,
  PieChart,
  ShieldCheck,
  Target,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { MetricCard } from '../components/MetricCard';
import { EmptyState, LoadingState } from '../components/State';
import { useAuth } from '../context/AuthContext';
import { api } from '../services/api';
import type {
  CandidateProfile,
  PersonalizationBundle,
  PersonalizationSummary,
  Recommendation,
  SkillRow,
} from '../types/api';

interface ReadinessApiPayload {
  company_id: string;
  company_name: string;
  readiness_score: number;
  strong_topics: string[];
  weak_topics: string[];
  stalled_topics: string[];
  disclaimer: string;
}

export function Dashboard() {
  const { user } = useAuth();
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [skills, setSkills] = useState<SkillRow[]>([]);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [recSummary, setRecSummary] = useState<PersonalizationSummary | null>(null);
  const [readiness, setReadiness] = useState<ReadinessApiPayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      api.get('/api/candidate/profile'),
      api.get('/api/candidate/skill-profile'),
      api.get<PersonalizationBundle>('/api/recommendations/personalized').catch(() => ({ data: null })),
      api.get<ReadinessApiPayload>('/api/plans/readiness').catch(() => ({ data: null })),
    ])
      .then(([profileResponse, skillResponse, recResponse, readinessRes]) => {
        setProfile(profileResponse.data);
        setSkills(skillResponse.data.skills || []);
        if (recResponse.data) {
          setRecommendations(recResponse.data.questions || []);
          setRecSummary(recResponse.data.summary || null);
        }
        if (readinessRes.data) {
          setReadiness(readinessRes.data);
        }
      })
      .catch((err) => {
        setError(err?.response?.data?.detail || 'Failed to load dashboard data.');
      })
      .finally(() => setLoading(false));
  }, []);

  const hasHistory = Boolean(profile?.questions_attempted);
  const mastery = hasHistory ? Math.round(profile?.overall_mastery || averageMastery(skills)) : 0;
  const companyReadiness = Math.round(readiness?.readiness_score ?? mastery);
  const topSkills = useMemo(() => skills.slice().sort((a, b) => b.mastery_probability - a.mastery_probability).slice(0, 7), [skills]);
  const weakSkills = useMemo(() => skills.slice().sort((a, b) => a.mastery_probability - b.mastery_probability).slice(0, 3), [skills]);

  if (loading) return <LoadingState label="Loading your placement intelligence dashboard..." />;

  if (error) {
    return (
      <div className="rounded-3xl border border-rose-500/20 bg-rose-500/10 p-6 text-sm text-rose-300 backdrop-blur-xl">
        {error}
      </div>
    );
  }

  const resumeBanner = (
    <div className="p-5 sm:p-6 rounded-3xl bg-white/[0.02] backdrop-blur-xl border border-white/[0.06] flex flex-col md:flex-row items-start md:items-center justify-between gap-4 transition-colors hover:border-white/[0.1]">
      <div className="flex items-center gap-3.5">
        <div className="p-2.5 bg-white/[0.04] border border-white/[0.08] text-[#A78BFA] rounded-xl shrink-0">
          <FileText className="h-5 w-5" />
        </div>
        <div>
          <div className="flex items-center gap-2">
            <h3 className="font-display font-medium text-base text-zinc-100">
              {profile?.resume_filename ? profile.resume_filename : 'Technical Resume (PDF)'}
            </h3>
            {profile?.resume_filename ? (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/10 text-emerald-300 border border-emerald-500/20 font-medium flex items-center gap-1">
                <CheckCircle2 className="h-3 w-3" /> Stored in Supabase
              </span>
            ) : (
              <span className="text-[11px] px-2 py-0.5 rounded-full bg-amber-500/10 text-amber-300 border border-amber-500/20 font-medium">
                Not Uploaded Yet
              </span>
            )}
          </div>
          <p className="text-xs text-zinc-400 mt-0.5">
            {profile?.parsed_skills && profile.parsed_skills.length > 0
              ? `Extracted ${profile.parsed_skills.length} skills with AI: ${profile.parsed_skills.slice(0, 7).join(', ')}${profile.parsed_skills.length > 7 ? '...' : ''}`
              : 'Upload your resume in PDF format to auto-extract technical skills via local AI and seed your preparation plan.'}
          </p>
        </div>
      </div>
      <div className="flex items-center gap-2.5 w-full md:w-auto">
        {profile?.resume_signed_url && (
          <a
            href={profile.resume_signed_url}
            target="_blank"
            rel="noreferrer"
            className="secondary-btn text-xs py-1.5 px-3 flex items-center gap-1.5"
          >
            <ExternalLink className="h-3.5 w-3.5" /> View Resume
          </a>
        )}
        <Link to="/settings" className="primary-btn text-xs py-2 px-4 whitespace-nowrap">
          {profile?.resume_filename ? 'Manage Resume' : 'Upload Resume →'}
        </Link>
      </div>
    </div>
  );

  if (!hasHistory) {
    return (
      <div className="w-full space-y-5 pb-12">
        <Hero
          name={user?.name || 'Candidate'}
          mastery={companyReadiness}
          companyName={readiness?.company_name || profile?.target_company || 'Target Company'}
          companySlug={readiness?.company_id || 'amazon'}
          cold
        />
        {resumeBanner}
        <EmptyState
          title="Complete your diagnostic assessment to build your initial skill profile."
          body="PrepAI will use your target company, topic performance, and first assessment attempt to initialize BKT mastery estimates and generate recommendations."
          action={
            <Link className="primary-btn text-sm py-2 px-4" to="/skill-profile">
              Take Diagnostic Assessment <ArrowRight className="h-4 w-4" />
            </Link>
          }
        />
      </div>
    );
  }

  return (
    <div className="w-full space-y-5 pb-12">
      <Hero
        name={user?.name || 'Candidate'}
        mastery={companyReadiness}
        companyName={readiness?.company_name || profile?.target_company || 'Target Company'}
        companySlug={readiness?.company_id || 'amazon'}
      />
      {resumeBanner}

      {/* Metrics Row */}
      <section className="grid w-full gap-4 grid-cols-1 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          label="Overall Proficiency"
          value={`${mastery}%`}
          icon={<BarChart3 className="h-4 w-4" />}
          note={<span className="text-zinc-500">Blended proficiency &amp; prerequisite adjusted across {skills.length} topics</span>}
        />
        <MetricCard
          label="Questions Solved"
          value={`${profile?.questions_solved || 0}`}
          icon={<ShieldCheck className="h-4 w-4" />}
          note={
            recSummary ? (
              <span className="text-[#C4B5FD]">
                Daily budget: {recSummary.total_estimated_minutes}/{recSummary.daily_budget_minutes}m ({recSummary.budget_utilization_percent}%)
              </span>
            ) : (
              <span className="text-zinc-500">{profile?.questions_attempted || 0} total attempts</span>
            )
          }
        />
        <MetricCard
          label="OA Accuracy"
          value={`${Math.round(profile?.accuracy || 0)}%`}
          icon={<PieChart className="h-4 w-4" />}
          note={
            recSummary ? (
              <span className="text-emerald-400/90">
                {recSummary.company_topic_coverage_percent}% {recSummary.target_company} topic coverage
              </span>
            ) : (
              <span className="text-zinc-500">Based on completed attempts</span>
            )
          }
        />
        <MetricCard
          label="Current Streak"
          value={`${profile?.current_streak || 0} days`}
          icon={<Flame className="h-4 w-4" />}
          note={<span className="text-zinc-500">Consistent daily review prevents decay</span>}
        />
      </section>

      {/* Main Grid: Skill Profile & Focus Areas */}
      <section className="grid w-full gap-6 xl:grid-cols-[minmax(0,1fr)_380px]">
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
          <div className="flex flex-wrap items-start justify-between gap-3 border-b border-white/[0.06] pb-4">
            <div>
              <h2 className="text-base font-medium text-zinc-100 tracking-tight font-display">Your Topic Proficiency</h2>
              <p className="text-xs text-zinc-500 mt-0.5">Blended proficiency with raw BKT mastery retained in detail view</p>
            </div>
            <div className="flex flex-wrap gap-3 text-[11px] font-mono text-zinc-500">
              <Legend color="bg-emerald-400" label="Strong (≥70%)" />
              <Legend color="bg-amber-400" label="Developing (50-69%)" />
              <Legend color="bg-rose-400" label="Needs Attention (<50%)" />
            </div>
          </div>
          <div className="mt-6 space-y-4">
            {topSkills.map((skill) => (
              <SkillBar key={skill.topic} skill={skill} />
            ))}
          </div>
          <div className="mt-6 border-t border-white/[0.06] pt-4 text-xs text-zinc-500 flex items-center justify-between">
            <span>Based on {profile?.questions_attempted || 0} evaluation test cases analyzed</span>
            <Link className="font-medium text-zinc-300 hover:text-white transition-colors" to="/skill-profile">
              View Full Skill Profile →
            </Link>
          </div>
        </div>

        <aside className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 flex flex-col justify-between">
          <div>
            <div className="border-b border-white/[0.06] pb-4">
              <h2 className="text-base font-medium text-zinc-100 tracking-tight font-display">Focus Areas</h2>
              <p className="text-xs text-zinc-500 mt-0.5">Topics impacting your target OA readiness most</p>
            </div>
            <div className="mt-5 space-y-3">
              {weakSkills.map((skill, index) => (
                <FocusCard key={skill.topic} skill={skill} index={index} />
              ))}
            </div>
          </div>
          <Link
            className="secondary-btn mt-5 w-full text-xs py-2.5 justify-center"
            to="/recommendations"
          >
            <PlayCircle className="h-4 w-4 text-[#A78BFA]" /> Solve Weak Topic Problems
          </Link>
        </aside>
      </section>

      {/* Bottom Grid: Trend & Recommendations */}
      <section className="grid w-full gap-6 md:grid-cols-2">
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
          <h2 className="text-base font-medium text-zinc-100 tracking-tight font-display">Performance Trend</h2>
          <div className="mt-5 h-56">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={topSkills.map((s) => ({ topic: s.topic, mastery: Math.round(s.mastery_probability * 100) }))}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="topic" tick={{ fontSize: 11, fill: '#71717a' }} axisLine={{ stroke: 'rgba(255,255,255,0.08)' }} />
                <YAxis tick={{ fontSize: 11, fill: '#71717a' }} axisLine={{ stroke: 'rgba(255,255,255,0.08)' }} />
                <Tooltip contentStyle={{ backgroundColor: '#0E1015', borderColor: 'rgba(255,255,255,0.1)', borderRadius: '12px', color: '#f4f4f5' }} />
                <Bar dataKey="mastery" fill="#8B5CF6" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="text-base font-medium text-zinc-100 tracking-tight font-display">Personalized Recommendations</h2>
              {recSummary && (
                <p className="text-[11px] font-mono text-zinc-500 mt-1 flex items-center gap-3">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="h-3 w-3 text-[#A78BFA]" />
                    {recSummary.total_estimated_minutes}/{recSummary.daily_budget_minutes}m daily budget
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <Target className="h-3 w-3 text-emerald-400" />
                    {recSummary.company_topic_coverage_percent}% {recSummary.target_company} coverage
                  </span>
                </p>
              )}
            </div>
            <Link to="/recommendations" className="text-xs font-medium text-zinc-300 hover:text-white transition-colors">
              View All →
            </Link>
          </div>
          {recSummary && (recSummary.weak_topics.length > 0 || recSummary.forgotten_topics.length > 0) && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {recSummary.weak_topics.slice(0, 3).map((w) => (
                <span key={w.topic_id} className="px-2 py-0.5 rounded-md bg-rose-500/10 border border-rose-500/20 text-[10px] font-mono text-rose-300">
                  Weak: {w.topic} ({Math.round(w.prerequisite_adjusted_mastery * 100)}%)
                </span>
              ))}
              {recSummary.forgotten_topics.slice(0, 2).map((f) => (
                <span key={`df-${f.topic_id}`} className="px-2 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/20 text-[10px] font-mono text-amber-300">
                  Decay: {f.topic} ({f.elapsed_days}d)
                </span>
              ))}
            </div>
          )}
          <div className="mt-4 space-y-2.5">
            {recommendations.slice(0, 4).map((item) => (
              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] hover:bg-white/[0.05] p-3.5 transition-colors" key={item._id || item.question_id}>
                <div className="flex items-center justify-between gap-2">
                  <div className="font-medium text-xs sm:text-sm text-zinc-100 truncate">{item.title}</div>
                  <div className="flex items-center gap-1.5 shrink-0 text-[10px] font-mono">
                    <span className="px-1.5 py-0.5 rounded bg-white/[0.05] text-[#C4B5FD]">{item.topic}</span>
                    <span className="px-1.5 py-0.5 rounded bg-white/[0.05] text-zinc-300">{item.difficulty}</span>
                    <span className="text-zinc-500">~{item.estimated_minutes || 30}m</span>
                  </div>
                </div>
                <p className="mt-1 text-xs text-zinc-500 line-clamp-2">{item.reason}</p>
              </div>
            ))}
            {recommendations.length === 0 && (
              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.03] p-4 text-xs text-zinc-400 space-y-2.5">
                <p>
                  {recSummary?.requires_diagnostic
                    ? 'Complete the Diagnostic Assessment (or an OA/Interview) to unlock skill-tailored problem recommendations.'
                    : 'No recommendations generated yet. Visit Recommendations to configure your daily budget.'}
                </p>
                {recSummary?.requires_diagnostic && (
                  <Link to="/skill-profile?diagnostic=1" className="inline-flex items-center gap-1.5 text-xs font-medium text-[#C4B5FD] hover:text-white">
                    Take Diagnostic Assessment →
                  </Link>
                )}
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

function Hero({
  name,
  mastery,
  companyName,
  companySlug,
  cold = false,
}: {
  name: string;
  mastery: number;
  companyName: string;
  companySlug: string;
  cold?: boolean;
}) {
  return (
    <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 lg:p-10 relative overflow-hidden">
      <div className="absolute -top-24 -right-24 w-80 h-80 rounded-full bg-[#8B5CF6]/10 blur-3xl pointer-events-none" />

      <div className="grid gap-8 lg:grid-cols-[1fr_360px] items-center relative z-10">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-[11px] font-mono bg-white/[0.04] border border-white/[0.08] text-zinc-300">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" />
              Personalized Learning Track
            </span>
          </div>
          <h1 className="mt-4 text-3xl sm:text-4xl font-light tracking-tight text-zinc-100 font-display">
            Good day, <span className="font-medium text-white">{name.split(' ')[0]}</span>
          </h1>
          <p className="mt-2.5 max-w-2xl text-sm leading-relaxed text-zinc-400 font-light">
            {cold
              ? 'Start with a diagnostic OA so PrepAI can estimate topic mastery and prepare your first company-specific plan.'
              : 'Continue your personalized placement preparation. Your custom roadmap adapts to company OA patterns and your latest performance.'}
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link className="primary-btn text-xs py-2.5 px-5" to="/recommendations">
              <PlayCircle className="h-4 w-4" /> Solve Recommended Problems
            </Link>
            <Link className="secondary-btn text-xs py-2.5 px-5" to="/personalized-oa">
              <ClipboardCheck className="h-4 w-4" /> Take Diagnostic OA
            </Link>
          </div>
        </div>

        {/* Readiness Widget */}
        <div className="flex items-center gap-4 rounded-2xl border border-white/[0.08] bg-white/[0.03] backdrop-blur-xl p-5">
          <div className="grid h-16 w-16 shrink-0 place-items-center rounded-full border-2 border-[#8B5CF6] bg-[#8B5CF6]/10 text-center">
            <div>
              <div className="text-lg font-medium text-white leading-none font-mono tabular-nums">{mastery}%</div>
              <div className="text-[8px] text-[#C4B5FD] uppercase mt-1 font-mono tracking-wider">READY</div>
            </div>
          </div>
          <div className="min-w-0">
            <div className="font-medium text-sm text-zinc-100 flex items-center gap-2 flex-wrap">
              <span>{companyName} Prep</span>
              <span className="rounded-md bg-white/[0.05] text-zinc-300 border border-white/[0.08] px-1.5 py-0.5 text-[10px] font-mono">
                Target
              </span>
            </div>
            <p className="mt-1 text-xs text-zinc-500">Weighted topic readiness indicator (not selection odds)</p>
            <div className="mt-2 flex flex-wrap gap-3">
              <Link className="inline-flex items-center gap-1 text-xs font-medium text-[#C4B5FD] hover:text-white transition-colors" to="/planner">
                Open Weekly Plan <ArrowRight className="h-3.5 w-3.5" />
              </Link>
              <Link className="inline-flex items-center gap-1 text-xs text-zinc-400 hover:text-zinc-200 transition-colors" to={`/companies/${companySlug}`}>
                Company Intel
              </Link>
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}

function averageMastery(skills: SkillRow[]) {
  if (!skills.length) return 0;
  return Math.round(
    (skills.reduce((sum, item) => sum + (item.proficiency ?? item.mastery_probability), 0) / skills.length) * 100,
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className={`h-2 w-2 rounded-full ${color}`} /> {label}
    </span>
  );
}

function SkillBar({ skill }: { skill: SkillRow }) {
  const value = Math.round((skill.proficiency ?? skill.mastery_probability) * 100);
  const bktPct = Math.round((skill.bkt_mastery ?? skill.raw_mastery_probability ?? skill.mastery_probability) * 100);
  const color = value >= 70 ? 'bg-emerald-400/80' : value >= 50 ? 'bg-amber-400/80' : 'bg-rose-400/80';
  const label = value >= 70 ? 'Strong' : value >= 50 ? 'Developing' : 'Needs Attention';
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between gap-3 text-xs">
        <div className="font-medium text-zinc-200 flex items-center gap-2">
          <span>{skill.topic}</span>
          <span
            className={`rounded px-1.5 py-0.5 text-[10px] font-mono ${
              value >= 70
                ? 'bg-emerald-500/10 text-emerald-300'
                : value >= 50
                ? 'bg-amber-500/10 text-amber-300'
                : 'bg-rose-500/10 text-rose-300'
            }`}
          >
            {label}
          </span>
        </div>
        <div
          className="font-medium text-zinc-300 font-mono tabular-nums flex items-center gap-2"
          title={`Topic Proficiency ${value}% | Raw BKT Mastery ${bktPct}%`}
        >
          <span className="text-[10px] text-zinc-500">BKT {bktPct}%</span>
          <span>{value}%</span>
        </div>
      </div>
      <div className="h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
        <div className={`h-full rounded-full ${color}`} style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}

function FocusCard({ skill, index }: { skill: SkillRow; index: number }) {
  const value = Math.round(skill.mastery_probability * 100);
  const tone =
    index === 0
      ? 'border-rose-500/20 bg-rose-500/[0.04]'
      : index === 1
      ? 'border-amber-500/20 bg-amber-500/[0.04]'
      : 'border-white/[0.06] bg-white/[0.03]';
  return (
    <div className={`rounded-2xl border p-4 ${tone}`}>
      <div className="flex justify-between font-medium text-xs sm:text-sm">
        <span className="text-zinc-100">{index + 1}. {skill.topic}</span>
        <span className="font-mono text-zinc-300 tabular-nums">{value}%</span>
      </div>
      <div className="mt-1 flex justify-between text-xs text-zinc-500">
        <span>{value < 50 ? 'Needs improvement' : value < 70 ? 'Developing' : 'Strong'}</span>
        <span>{skill.attempts ? `${skill.attempts} attempts` : 'Untested'}</span>
      </div>
      <div className="mt-2.5 h-1.5 rounded-full bg-white/[0.06] overflow-hidden">
        <div className="h-full rounded-full bg-[#8B5CF6]" style={{ width: `${value}%` }} />
      </div>
    </div>
  );
}
