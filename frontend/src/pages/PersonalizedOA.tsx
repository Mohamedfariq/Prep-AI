import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Brain,
  Building2,
  CheckCircle2,
  Clock,
  Code2,
  Cpu,
  Layers,
  ListChecks,
  Play,
  Shield,
  Sparkles,
  Target,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { LoadingState, EmptyState } from '../components/State';
import { api } from '../services/api';
import type { Company } from '../types/api';

interface OABlueprintCard {
  id: string;
  name: string;
  tier: string;
  time: number;
  coding: number;
  apt: number;
  cs: number;
}

function deriveCompanyOABlueprint(comp: Company): OABlueprintCard {
  const id = (comp.company_id || '').toLowerCase();
  const stagesStr = (comp.hiring_stages || []).map((s) => `${s.round_name} ${s.what_is_asked || ''}`).join(' ').toLowerCase();
  let coding = 2;
  let apt = 5;
  let cs = 5;
  let time = 60;
  if (id.includes('amazon')) {
    apt = 6; cs = 6; time = 70;
  } else if (id.includes('google') || id.includes('uber')) {
    apt = 4; cs = 6; time = 60;
  } else if (id.includes('goldman')) {
    apt = 8; cs = 5; time = 75;
  } else if (stagesStr.includes('aptitude')) {
    apt = 6;
  }
  return {
    id: comp.company_id,
    name: comp.name,
    tier: comp.tier || 'Tech',
    time,
    coding,
    apt,
    cs,
  };
}

export function PersonalizedOA() {
  const [blueprints, setBlueprints] = useState<OABlueprintCard[]>([]);
  const [selectedCompany, setSelectedCompany] = useState<string>('');
  const [fetchingCompanies, setFetchingCompanies] = useState(true);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    setFetchingCompanies(true);
    api
      .get('/api/companies', { params: { limit: 12 } })
      .then((res) => {
        const list: Company[] = res.data?.companies || [];
        const derived = list.slice(0, 8).map(deriveCompanyOABlueprint);
        setBlueprints(derived);
        if (derived.length > 0) {
          setSelectedCompany(derived[0].id);
        }
      })
      .catch(() => {
        setError('Unable to load companies from PostgreSQL.');
      })
      .finally(() => setFetchingCompanies(false));
  }, []);

  if (fetchingCompanies) {
    return <LoadingState label="Loading live company OA blueprints..." />;
  }

  if (blueprints.length === 0) {
    return (
      <EmptyState
        title="No Company OA Blueprints Available"
        body={error || 'Run company ingestion or seed company intelligence first to launch a company-specific OA.'}
        action={
          <Link to="/companies" className="primary-btn text-xs py-2.5 px-5">
            Browse Companies
          </Link>
        }
      />
    );
  }

  const currentComp = blueprints.find((c) => c.id === selectedCompany) || blueprints[0];

  async function startAssessment() {
    setLoading(true);
    setError(null);
    try {
      const response = await api.post('/api/oa/start', {
        company_id: selectedCompany,
        coding_count: currentComp.coding,
        aptitude_count: currentComp.apt,
        cs_mcq_count: currentComp.cs,
        duration_minutes: currentComp.time,
      });

      const attemptId = response.data.attempt_id;
      navigate(`/personalized-oa/${attemptId}`);
    } catch (err: any) {
      console.error('Failed to start OA simulation', err);
      setError(
        err.response?.data?.detail ||
          'Failed to initialize OA session. Please verify backend connectivity.',
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="w-full min-w-0 space-y-6 pb-16">
      {/* Hero Banner */}
      <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 relative overflow-hidden">
        <div className="absolute right-0 top-0 -mt-6 -mr-6 w-72 h-72 bg-[#8B5CF6]/10 rounded-full blur-3xl pointer-events-none" />

        <div className="max-w-3xl space-y-2.5">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-white/[0.04] border border-white/[0.08] px-3 py-1 text-xs font-mono text-zinc-300">
            <Shield className="h-3.5 w-3.5 text-[#A78BFA]" />
            Realistic Online Assessment (OA) Simulation
          </div>
          <h1 className="text-2xl sm:text-3xl font-light text-zinc-100 font-display tracking-tight">
            Company-Specific Online Assessment Environment
          </h1>
          <p className="text-sm text-zinc-400 font-light leading-relaxed">
            Simulate realistic company hiring assessments with server-authoritative timers,
            Judge0 code execution against hidden test cases, guaranteed-correct parametric aptitude,
            core CS fundamentals MCQs, and anti-cheat event monitoring.
          </p>
        </div>
      </section>

      {/* Target Company Selector */}
      <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-5">
        <div className="flex items-center justify-between flex-wrap gap-2">
          <div>
            <h2 className="text-sm sm:text-base font-medium text-zinc-100 flex items-center gap-2 font-display">
              <Building2 className="h-4 w-4 text-[#A78BFA]" />
              Select Target Company Blueprint
            </h2>
            <p className="text-xs text-zinc-500 mt-0.5">
              Each company features a tailored evaluation blueprint reflecting actual hiring rounds and difficulty.
            </p>
          </div>
          <span className="text-xs font-mono text-[#C4B5FD] px-3 py-1 rounded-full bg-white/[0.04] border border-white/[0.08]">
            {blueprints.length} Live Company Blueprints
          </span>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          {blueprints.map((company) => {
            const isSelected = selectedCompany === company.id;
            return (
              <button
                key={company.id}
                onClick={() => setSelectedCompany(company.id)}
                className={`p-4 rounded-2xl border text-left transition-all relative ${
                  isSelected
                    ? 'border-[#8B5CF6]/60 bg-[#8B5CF6]/10 ring-1 ring-[#8B5CF6]/30'
                    : 'border-white/[0.06] bg-white/[0.03] hover:border-white/[0.12] hover:bg-white/[0.05]'
                }`}
              >
                {isSelected && (
                  <span className="absolute top-2.5 right-2.5 flex h-4 w-4 items-center justify-center rounded-full bg-zinc-100 text-[#08090C] text-[10px] font-bold">
                    ✓
                  </span>
                )}
                <div className="font-medium text-sm text-zinc-100 font-display">{company.name}</div>
                <div className="text-[11px] font-mono text-zinc-500 mt-0.5">{company.tier}</div>
                <div className="mt-2.5 text-[10px] font-mono text-zinc-400 flex items-center gap-2">
                  <span>{company.time}m</span>
                  <span>•</span>
                  <span>{company.coding + company.apt + company.cs} Questions</span>
                </div>
              </button>
            );
          })}
        </div>
      </section>

      {/* Blueprint Breakdown Cards */}
      <section className="grid gap-4 md:grid-cols-4">
        {/* Section 1: Coding */}
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] p-5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-white/[0.04] border border-white/[0.08] text-[#A78BFA]">
              <Code2 className="h-4 w-4" />
            </span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-white/[0.04] border border-white/[0.08] text-[#C4B5FD]">
              {currentComp.coding * 30} Marks
            </span>
          </div>
          <h3 className="text-base font-medium text-zinc-100 font-display">
            {currentComp.coding} Coding Problems
          </h3>
          <p className="text-xs text-zinc-500 leading-relaxed">
            Executed in isolated Judge0 sandbox. Tested against both visible sample cases and hidden edge test cases with partial scoring.
          </p>
        </div>

        {/* Section 2: Aptitude */}
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] p-5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-emerald-400">
              <Brain className="h-4 w-4" />
            </span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-emerald-500/10 border border-emerald-500/20 text-emerald-300">
              {currentComp.apt * 4} Marks
            </span>
          </div>
          <h3 className="text-base font-medium text-zinc-100 font-display">
            {currentComp.apt} Aptitude Questions
          </h3>
          <p className="text-xs text-zinc-500 leading-relaxed">
            Parametric mathematical and logical reasoning questions with guaranteed mathematically exact answer keys (no LLM hallucination).
          </p>
        </div>

        {/* Section 3: Core CS */}
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] p-5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-[#8B5CF6]/10 border border-[#8B5CF6]/20 text-[#A78BFA]">
              <Cpu className="h-4 w-4" />
            </span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-[#8B5CF6]/10 border border-[#8B5CF6]/20 text-[#C4B5FD]">
              {currentComp.cs * 4} Marks
            </span>
          </div>
          <h3 className="text-base font-medium text-zinc-100 font-display">
            {currentComp.cs} CS MCQs
          </h3>
          <p className="text-xs text-zinc-500 leading-relaxed">
            Curated high-frequency questions covering Operating Systems, DBMS transactions &amp; indexing, Computer Networks, and OOP.
          </p>
        </div>

        {/* Section 4: Timer & Anti-Cheat */}
        <div className="rounded-3xl border border-white/[0.06] bg-white/[0.02] p-5 space-y-2.5">
          <div className="flex items-center justify-between">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-400">
              <Clock className="h-4 w-4" />
            </span>
            <span className="text-[11px] font-mono px-2 py-0.5 rounded-md bg-amber-500/10 border border-amber-500/20 text-amber-300">
              Server Timer
            </span>
          </div>
          <h3 className="text-base font-medium text-zinc-100 font-display">
            {currentComp.time} Minutes
          </h3>
          <p className="text-xs text-zinc-500 leading-relaxed">
            Server-authoritative timer with auto-submit. Real-time integrity monitor logs tab switches and paste events.
          </p>
        </div>
      </section>

      {/* Personalization & Selection Formula Banner */}
      <section className="rounded-3xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div className="space-y-1.5">
            <div className="flex items-center gap-2 text-xs font-mono text-[#A78BFA] uppercase tracking-wider">
              <Sparkles className="h-3.5 w-3.5" />
              Adaptive Question Selection Formula
            </div>
            <p className="text-xs font-mono text-[#C4B5FD]">
              score(q) = 0.35·Weakness + 0.30·(Freq · Conf) + 0.20·DiffMatch - 0.15·RecentlySeen
            </p>
            <p className="text-xs text-zinc-400">
              Questions are selected to target your weakest BKT mastery topics while reflecting {currentComp.name}&apos;s actual frequency.
            </p>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={startAssessment}
              disabled={loading}
              className="primary-btn py-3 px-6 text-sm whitespace-nowrap"
            >
              <span>{loading ? 'Initializing Environment...' : `Start ${currentComp.name} OA Simulation`}</span>
              <ArrowRight className="h-4 w-4" />
            </button>
          </div>
        </div>

        {error && (
          <div className="mt-4 rounded-2xl bg-rose-500/10 p-3.5 text-xs text-rose-300 border border-rose-500/20 flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}
      </section>
    </div>
  );
}
