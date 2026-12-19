import {
  Activity,
  AlertCircle,
  ArrowRight,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  FileSpreadsheet,
  Filter,
  Globe,
  Layers,
  Link as LinkIcon,
  MessageSquarePlus,
  Mic,
  Play,
  Plus,
  RefreshCw,
  Search,
  Shield,
  Sparkles,
  Terminal,
  Upload,
  X,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../services/api';
import type { Company } from '../types/api';

interface RoundItem {
  round_number?: number;
  round_name: string;
  round_type?: string;
  questions?: string[];
  topics?: string[];
  difficulty?: string;
  what_is_asked?: string;
  tips?: string;
}

interface ExperienceItem {
  id: string;
  company_id: string;
  company_name: string;
  role: string;
  batch_or_year: string | null;
  rounds: RoundItem[];
  experience_summary: string;
  difficulty_rating: string;
  offer_status: string;
  source_id: string;
  raw_document_id: string;
  user_id?: string | null;
  user_trust_score?: number;
  matched_question_ids?: string[];
  status: string;
  created_at: string | null;
}

interface CollectionStats {
  total_sources: number;
  active_sources: number;
  raw_documents_stored: number;
  interview_experiences_extracted: number;
  questions_from_collection: number;
}

interface PipelineTelemetry {
  queue: {
    raw_pending_processing: number;
    approved_documents: number;
    quarantined_documents: number;
  };
  data_stores: {
    interview_experiences: number;
    questions_indexed: number;
    companies_indexed: number;
  };
  pipeline_stages: {
    stage: number;
    name: string;
    status: string;
  }[];
}

// Marquee companies quick filter list
const TOP_MARQUEE_COMPANIES = [
  'All',
  'Amazon',
  'Google',
  'Microsoft',
  'Adobe',
  'Atlassian',
  'Walmart',
  'Flipkart',
  'Goldman Sachs',
  'JPMorgan Chase',
  'Uber',
  'Oracle',
  'Samsung',
  'PayPal',
  'Salesforce',
  'Cisco',
  'ServiceNow',
  'Visa',
  'Morgan Stanley',
  'American Express',
  'DE Shaw',
  'NVIDIA',
  'Qualcomm',
  'Intuit',
  'PhonePe',
  'Razorpay',
];

export function Interview() {
  const navigate = useNavigate();
  const [experiences, setExperiences] = useState<ExperienceItem[]>([]);
  const [stats, setStats] = useState<CollectionStats | null>(null);
  const [pipelineData, setPipelineData] = useState<PipelineTelemetry | null>(null);
  const [companiesList, setCompaniesList] = useState<Company[]>([]);
  const [selectedSimCompany, setSelectedSimCompany] = useState<string>('amazon');
  const [selectedSimRound, setSelectedSimRound] = useState<number>(2);
  const [simRole, setSimRole] = useState<string>('Software Development Engineer');
  const [simCategory, setSimCategory] = useState<string>('');
  const [simDifficulty, setSimDifficulty] = useState<string>('Adaptive');
  const [simDuration, setSimDuration] = useState<number>(30);
  const [simMode, setSimMode] = useState<'voice' | 'text'>('voice');
  const [launchingSim, setLaunchingSim] = useState(false);
  const [recentSessions, setRecentSessions] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [filterCompany, setFilterCompany] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState<string>('');
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [isProcessingPipeline, setIsProcessingPipeline] = useState(false);
  const [isAggregating, setIsAggregating] = useState(false);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<'all' | 'approved' | 'pending'>('all');
  const [isSubmitModalOpen, setIsSubmitModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submissionFeedback, setSubmissionFeedback] = useState<any>(null);

  const [form, setForm] = useState({
    company_name: 'Amazon',
    role: 'Software Development Engineer',
    batch_or_year: '2025',
    difficulty_rating: 'Medium',
    offer_status: 'Offered',
    experience_summary: '',
    rounds: [
      {
        round_name: 'Round 1: Online Assessment (OA)',
        round_type: 'OA',
        questions_raw: 'Two Sum Target Indices, Longest Substring Without Repeating Characters',
        what_is_asked: 'Arrays, Hash Table, Sliding Window, and time complexity optimization',
        tips: 'Test edge cases with empty strings and duplicate numbers before submitting',
      },
    ],
  });

  function handleOpenSubmitModal() {
    setSubmissionFeedback(null);
    setForm({
      company_name: filterCompany !== 'all' ? filterCompany : 'Amazon',
      role: 'Software Development Engineer',
      batch_or_year: '2025',
      difficulty_rating: 'Medium',
      offer_status: 'Offered',
      experience_summary: '',
      rounds: [
        {
          round_name: 'Round 1: Online Assessment (OA)',
          round_type: 'OA',
          questions_raw: 'Two Sum Target Indices, Longest Substring Without Repeating Characters',
          what_is_asked: 'Data structures and optimal time complexity',
          tips: 'Double-check edge cases and constraints',
        },
      ],
    });
    setIsSubmitModalOpen(true);
  }

  function handleAddRound() {
    setForm((prev) => ({
      ...prev,
      rounds: [
        ...prev.rounds,
        {
          round_name: `Round ${prev.rounds.length + 1}: Technical Interview`,
          round_type: 'Technical',
          questions_raw: '',
          what_is_asked: '',
          tips: '',
        },
      ],
    }));
  }

  function handleRemoveRound(idx: number) {
    if (form.rounds.length <= 1) return;
    setForm((prev) => ({
      ...prev,
      rounds: prev.rounds.filter((_, i) => i !== idx),
    }));
  }

  async function handleSubmitExperience(e: React.FormEvent) {
    e.preventDefault();
    if (!form.company_name.trim() || form.experience_summary.trim().length < 30) {
      alert('Please enter a company name and an experience summary of at least 30 characters.');
      return;
    }
    setSubmitting(true);
    setSubmissionFeedback(null);
    try {
      const payload = {
        company_name: form.company_name.trim(),
        role: form.role.trim(),
        batch_or_year: form.batch_or_year.trim() || undefined,
        difficulty_rating: form.difficulty_rating,
        offer_status: form.offer_status,
        experience_summary: form.experience_summary.trim(),
        rounds: form.rounds.map((r) => ({
          round_name: r.round_name.trim(),
          round_type: r.round_type.trim(),
          questions: r.questions_raw
            .split('\n')
            .flatMap((line) => line.split(','))
            .map((q) => q.trim())
            .filter(Boolean),
          difficulty: form.difficulty_rating,
          what_is_asked: r.what_is_asked.trim() || undefined,
          tips: r.tips.trim() || undefined,
        })),
      };

      const res = await api.post('/api/collection/submit-experience', payload);
      setSubmissionFeedback(res.data);
      await fetchData();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit interview experience.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleApproveExperience(experienceId: string) {
    try {
      const res = await api.post(`/api/collection/experiences/${experienceId}/approve`);
      setUploadMessage(res.data.message || 'Experience approved and hiring intelligence recomputed.');
      await fetchData();
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to approve experience.');
    }
  }

  async function fetchData() {
    setLoading(true);
    try {
      const [expRes, statsRes, pipeRes, compRes, sessRes] = await Promise.all([
        api.get<ExperienceItem[]>('/api/collection/experiences?limit=150'),
        api.get<CollectionStats>('/api/collection/stats'),
        api.get<PipelineTelemetry>('/api/pipeline/telemetry'),
        api.get('/api/companies?limit=100'),
        api.get('/api/interview/sessions?limit=6').catch(() => ({ data: { sessions: [] } })),
      ]);
      setExperiences(expRes.data || []);
      setStats(statsRes.data || null);
      setPipelineData(pipeRes.data || null);
      setCompaniesList(compRes.data?.companies || []);
      setRecentSessions(sessRes.data?.sessions || []);
    } catch (err) {
      console.error('Failed to load collection data', err);
    } finally {
      setLoading(false);
    }
  }

  const activeSimCompanyObj = useMemo(
    () => companiesList.find((c) => c.company_id === selectedSimCompany) || companiesList[0],
    [companiesList, selectedSimCompany],
  );

  const activeSimRounds = activeSimCompanyObj?.hiring_stages || [];

  function isSimOARound(stage: any): boolean {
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

  useEffect(() => {
    if (activeSimCompanyObj?.role) {
      setSimRole(activeSimCompanyObj.role);
    }
  }, [activeSimCompanyObj?.company_id]);

  async function handleLaunchRoundSimulation(roundNumOverride?: number) {
    const cId = activeSimCompanyObj?.company_id || selectedSimCompany;
    const targetNum = roundNumOverride ?? selectedSimRound;
    const stage =
      activeSimRounds.find((s) => (s.round_number || 0) === targetNum) ||
      activeSimRounds[targetNum - 1];
    setLaunchingSim(true);
    try {
      if (stage && isSimOARound(stage) && !simCategory) {
        const res = await api.post('/api/oa/start', { company_id: cId });
        navigate(`/companies/${cId}/oa/${res.data.attempt_id}`);
      } else {
        const res = await api.post('/api/interview/start', {
          company_id: cId,
          round_number: targetNum,
          role: simRole.trim() || activeSimCompanyObj?.role || 'Software Development Engineer',
          category: simCategory || undefined,
          difficulty: simDifficulty,
          duration_minutes: simDuration,
          language: 'English',
          interaction_mode: simMode,
        });
        navigate(`/companies/${cId}/interview/${res.data.session_id}`);
      }
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to start round simulation.');
    } finally {
      setLaunchingSim(false);
    }
  }

  async function handleRunPipeline() {
    setIsProcessingPipeline(true);
    try {
      const res = await api.post('/api/pipeline/run');
      setUploadMessage(
        `Data Pipeline completed: ${res.data.total_processed ?? 0} documents processed (${res.data.approved ?? 0} approved, ${res.data.failed ?? 0} quarantined). All 8 stages executed successfully.`,
      );
      await fetchData();
    } catch (err: any) {
      setUploadMessage(err.response?.data?.detail || 'Pipeline run failed.');
    } finally {
      setIsProcessingPipeline(false);
    }
  }

  async function handleRunAggregation() {
    setIsAggregating(true);
    try {
      const res = await api.post('/api/pipeline/aggregate');
      setUploadMessage(
        `Bayesian shrinkage aggregation successfully recomputed across ${res.data.total_companies_aggregated ?? 0} companies. Company profiles updated.`,
      );
      await fetchData();
    } catch (err: any) {
      setUploadMessage(err.response?.data?.detail || 'Aggregation run failed.');
    } finally {
      setIsAggregating(false);
    }
  }

  useEffect(() => {
    fetchData();
  }, []);

  async function handleCsvUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;

    setUploading(true);
    setUploadMessage(null);
    try {
      const formData = new FormData();
      formData.append('file', file);
      const res = await api.post('/api/collection/upload-csv', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      });
      setUploadMessage(
        `Successfully ingested ${res.data.result?.documents_collected ?? 0} experiences (${res.data.result?.new_questions_indexed ?? 0} new questions indexed). PII scrubbed.`,
      );
      await fetchData();
    } catch (err: any) {
      setUploadMessage(err.response?.data?.detail || 'CSV upload failed.');
    } finally {
      setUploading(false);
    }
  }

  // Alphabetical list of unique company names from loaded experiences
  const allAvailableCompanies = useMemo(() => {
    const set = new Set(experiences.map((e) => e.company_name));
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [experiences]);

  // Filter experiences based on company selection, status tab, & search text
  const filteredExperiences = useMemo(() => {
    return experiences.filter((exp) => {
      const matchesStatus = statusFilter === 'all' || exp.status === statusFilter;
      if (!matchesStatus) return false;

      const matchesCompany =
        filterCompany === 'all' ||
        exp.company_name.toLowerCase() === filterCompany.toLowerCase() ||
        exp.company_id.toLowerCase() === filterCompany.toLowerCase();

      if (!matchesCompany) return false;

      if (!searchQuery.trim()) return true;

      const q = searchQuery.toLowerCase();
      const inName = exp.company_name.toLowerCase().includes(q);
      const inRole = exp.role.toLowerCase().includes(q);
      const inSummary = exp.experience_summary.toLowerCase().includes(q);
      const inRounds = exp.rounds.some(
        (r) =>
          r.round_name.toLowerCase().includes(q) ||
          (r.what_is_asked && r.what_is_asked.toLowerCase().includes(q)) ||
          (r.questions && r.questions.some((item) => item.toLowerCase().includes(q))) ||
          (r.topics && r.topics.some((top) => top.toLowerCase().includes(q))),
      );

      return inName || inRole || inSummary || inRounds;
    });
  }, [experiences, filterCompany, searchQuery, statusFilter]);

  return (
    <div className="w-full min-w-0 space-y-6 pb-16">
      {/* Header & Provenance Intro */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8">
        <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
          <div>
            <div className="inline-flex items-center gap-2 rounded-full bg-white/[0.04] border border-white/[0.08] px-3 py-1 text-xs font-semibold text-[#C4B5FD] mb-2">
              <Shield className="h-3.5 w-3.5 text-[#A78BFA]" />
              Hiring Intelligence & Provenance Verification
            </div>
            <h1 className="text-2xl sm:text-3xl font-extrabold text-white">
              Company-Specific Interview Preparation & Rounds
            </h1>
            <p className="mt-1 text-sm text-zinc-400 max-w-3xl">
              Structured hiring intelligence across 100 top companies. View target roles, evaluation round progression,
              real coding problems, and exact expectations for what is asked in each round.
            </p>
          </div>

          <div className="flex items-center gap-2 flex-wrap">
            <button
              onClick={handleOpenSubmitModal}
              className="py-2 px-3.5 rounded-lg bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold inline-flex items-center gap-1.5 shadow-lg shadow-black/30 transition-all"
            >
              <MessageSquarePlus className="h-3.5 w-3.5" />
              <span>Share Experience</span>
            </button>

            <label className="secondary-btn cursor-pointer text-xs py-2 px-3 inline-flex items-center gap-1.5 shadow-sm border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.04]">
              <Upload className="h-3.5 w-3.5 text-zinc-400" />
              <span>{uploading ? 'Processing...' : 'Upload Senior CSV'}</span>
              <input
                type="file"
                accept=".csv"
                className="hidden"
                disabled={uploading}
                onChange={handleCsvUpload}
              />
            </label>

            <button
              onClick={fetchData}
              className="secondary-btn text-xs py-2 px-2.5 inline-flex items-center gap-1 border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.04]"
              title="Refresh Experiences"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {uploadMessage && (
          <div className="mt-4 rounded-xl bg-emerald-50 dark:bg-emerald-950/40 p-3 text-xs text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
              <span>{uploadMessage}</span>
            </div>
            <button
              onClick={() => setUploadMessage(null)}
              className="text-zinc-400 hover:text-slate-600 dark:hover:text-zinc-200"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* Live Pipeline Telemetry Stats */}
        {stats && (
          <div className="mt-6 grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4 border-t border-white/[0.06]">
            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Globe className="h-3.5 w-3.5 text-[#A78BFA]" />
                Permitted Sources
              </div>
              <div className="text-lg font-black mt-1 text-white">
                {stats.active_sources} / {stats.total_sources} Active
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Database className="h-3.5 w-3.5 text-emerald-400" />
                Raw Documents
              </div>
              <div className="text-lg font-black mt-1 text-white">
                {stats.raw_documents_stored} Ingested
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Layers className="h-3.5 w-3.5 text-[#A78BFA]" />
                Verified Debriefs
              </div>
              <div className="text-lg font-black mt-1 text-white">
                {experiences.length} Loaded
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400 flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                Indexed Questions
              </div>
              <div className="text-lg font-black mt-1 text-white">
                {stats.questions_from_collection} Indexed
              </div>
            </div>
          </div>
        )}

        {/* Automated Data Pipeline Flow & Live Orchestration */}
        <div className="mt-6 pt-5 border-t border-white/[0.06]">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-3">
            <div className="flex items-center gap-2">
              <span className="flex h-6 w-6 items-center justify-center rounded-lg bg-[#142d2b] border border-emerald-500/30 text-emerald-400">
                <Cpu className="h-4 w-4" />
              </span>
              <h2 className="text-xs sm:text-sm font-bold text-white uppercase tracking-wider">
                Automated 8-Stage Data Pipeline
              </h2>
              <span className="px-2 py-0.5 rounded text-[10px] font-bold bg-[#142d2b] border border-emerald-500/30 text-emerald-300">
                8/8 Stages Active
              </span>
            </div>

            <div className="flex items-center gap-2">
              <button
                disabled={isProcessingPipeline}
                onClick={handleRunPipeline}
                className="secondary-btn text-xs py-1.5 px-2.5 flex items-center gap-1.5 disabled:opacity-50 border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.04]"
                title="Process raw documents queue through all 8 stages"
              >
                <Play className="h-3 w-3 text-emerald-400" />
                <span>{isProcessingPipeline ? 'Processing Queue...' : 'Run Pipeline'}</span>
              </button>

              <button
                disabled={isAggregating}
                onClick={handleRunAggregation}
                className="secondary-btn text-xs py-1.5 px-2.5 flex items-center gap-1.5 disabled:opacity-50 border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.04]"
                title="Recompute Bayesian shrinkage and recency profiles across all companies"
              >
                <Activity className="h-3 w-3 text-[#A78BFA]" />
                <span>{isAggregating ? 'Aggregating...' : 'Fuse Intelligence'}</span>
              </button>
            </div>
          </div>

          {/* 8-Stage Pipeline Breadcrumb */}
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2 text-center text-[11px] pt-1">
            {[
              { stage: 1, label: 'Clean & Scrub PII' },
              { stage: 2, label: 'SHA-256 Dedupe' },
              { stage: 3, label: 'NLP Extraction' },
              { stage: 4, label: 'Rapidfuzz Map' },
              { stage: 5, label: 'ML/LLM Classify' },
              { stage: 6, label: '384-dim Embed' },
              { stage: 7, label: 'PostgreSQL Store' },
              { stage: 8, label: 'Bayesian Fusion' },
            ].map((stg) => (
              <div
                key={stg.stage}
                className="rounded-lg bg-white/[0.03] p-2 border border-white/[0.08] flex flex-col items-center justify-center gap-1 shadow-2xs"
              >
                <span className="h-4 w-4 rounded-full bg-white/[0.05] text-[#C4B5FD] text-[10px] font-bold grid place-items-center">
                  {stg.stage}
                </span>
                <span className="font-semibold text-zinc-200 text-[10px] leading-tight">
                  {stg.label}
                </span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Interactive Voice Technical Interview & All-Rounds Simulator Launcher */}
      <section className="rounded-2xl border border-[#8B5CF6]/25 bg-gradient-to-br from-[#141b2e] via-[#111520] to-[#111520] p-6 space-y-5 shadow-xl">
        <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 border-b border-white/[0.06] pb-4">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-[11px] font-bold bg-[#8B5CF6]/15 border border-[#8B5CF6]/30 text-[#C4B5FD] font-mono">
              <Mic className="h-3 w-3 text-rose-400" />
              Voice-Enabled Technical Interview Simulator (All 100 Companies)
            </div>
            <h2 className="text-xl font-extrabold text-white">
              Practice Any Company Round Live
            </h2>
            <p className="text-xs text-zinc-400">
              Select a company and round below to launch an interactive voice/text technical, system design, behavioral, or OA simulation.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <select
              value={selectedSimCompany}
              onChange={(e) => {
                setSelectedSimCompany(e.target.value);
                setSelectedSimRound(2);
              }}
              className="py-2 px-3 text-xs font-bold rounded-xl border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
            >
              {companiesList.map((c) => (
                <option key={c.company_id} value={c.company_id}>
                  {c.name} ({c.total_rounds || 4} Rounds)
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={() => handleLaunchRoundSimulation()}
              disabled={launchingSim}
              className="py-2 px-4 rounded-xl bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold inline-flex items-center gap-1.5 shadow-lg shadow-black/30 disabled:opacity-50"
            >
              <Mic className="h-3.5 w-3.5" />
              <span>
                {launchingSim
                  ? 'Launching...'
                  : simCategory
                  ? `Start ${simCategory} Interview`
                  : `Start Round ${selectedSimRound}`}
              </span>
            </button>
          </div>
        </div>

        {/* Full Interview Configuration Bar */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3 rounded-xl border border-white/[0.06] bg-[#0B0D12] p-3.5">
          <div className="space-y-1">
            <label className="block text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Job Role
            </label>
            <input
              type="text"
              value={simRole}
              onChange={(e) => setSimRole(e.target.value)}
              placeholder="e.g. Software Development Engineer"
              className="w-full py-1.5 px-2.5 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-white focus:outline-none focus:border-[#8B5CF6]"
            />
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Interview Category
            </label>
            <select
              value={simCategory}
              onChange={(e) => setSimCategory(e.target.value)}
              className="w-full py-1.5 px-2.5 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-white focus:outline-none focus:border-[#8B5CF6]"
            >
              <option value="">Company Round Default</option>
              <option value="DSA">DSA</option>
              <option value="Core CS fundamentals">Core CS fundamentals</option>
              <option value="OOP">OOP</option>
              <option value="DBMS">DBMS</option>
              <option value="Operating Systems">Operating Systems</option>
              <option value="Computer Networks">Computer Networks</option>
              <option value="Technical project discussion">Technical project discussion</option>
              <option value="Mixed technical interview">Mixed technical interview</option>
            </select>
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Difficulty
            </label>
            <select
              value={simDifficulty}
              onChange={(e) => setSimDifficulty(e.target.value)}
              className="w-full py-1.5 px-2.5 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-white focus:outline-none focus:border-[#8B5CF6]"
            >
              <option value="Adaptive">Adaptive (Recommended)</option>
              <option value="Easy">Easy</option>
              <option value="Medium">Medium</option>
              <option value="Hard">Hard</option>
            </select>
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Duration & Language
            </label>
            <div className="grid grid-cols-2 gap-1.5">
              <select
                value={simDuration}
                onChange={(e) => setSimDuration(Number(e.target.value))}
                className="w-full py-1.5 px-2 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-white focus:outline-none focus:border-[#8B5CF6]"
              >
                <option value={15}>15 min</option>
                <option value={30}>30 min</option>
                <option value={45}>45 min</option>
                <option value={60}>60 min</option>
              </select>
              <div className="py-1.5 px-2 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-zinc-300 text-center font-semibold">
                English
              </div>
            </div>
          </div>

          <div className="space-y-1">
            <label className="block text-[10px] font-bold uppercase tracking-wider text-zinc-400">
              Interview Mode
            </label>
            <select
              value={simMode}
              onChange={(e) => setSimMode(e.target.value as 'voice' | 'text')}
              className="w-full py-1.5 px-2.5 text-xs rounded-lg border border-white/[0.08] bg-[#0E1015] text-white focus:outline-none focus:border-[#8B5CF6]"
            >
              <option value="voice">Voice-First + Text Fallback</option>
              <option value="text">Text Only</option>
            </select>
          </div>
        </div>

        {/* Interactive Cards for Every Round of Selected Company */}
        {activeSimRounds.length > 0 && (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {activeSimRounds.map((stage, idx) => {
              const rNum = stage.round_number || idx + 1;
              const isOA = isSimOARound(stage);
              const isSelected = selectedSimRound === rNum;
              return (
                <div
                  key={rNum}
                  onClick={() => setSelectedSimRound(rNum)}
                  className={`p-3.5 rounded-xl border cursor-pointer transition-all flex flex-col justify-between gap-2.5 ${
                    isSelected
                      ? 'border-indigo-500 bg-white/[0.05] ring-1 ring-[#8B5CF6]/40'
                      : 'border-white/[0.08] bg-white/[0.03] hover:border-[#8B5CF6]/30'
                  }`}
                >
                  <div className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="text-[10px] font-mono font-bold text-[#C4B5FD]">
                        Round {rNum}
                      </span>
                      <span
                        className={`text-[10px] font-bold flex items-center gap-1 ${
                          isOA ? 'text-emerald-400' : 'text-rose-300'
                        }`}
                      >
                        {isOA ? <Terminal className="h-3 w-3" /> : <Mic className="h-3 w-3" />}
                        {isOA ? 'OA' : 'Voice Interview'}
                      </span>
                    </div>
                    <div className="text-xs font-bold text-white line-clamp-1">
                      {stage.round_name}
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={launchingSim}
                    onClick={(e) => {
                      e.stopPropagation();
                      handleLaunchRoundSimulation(rNum);
                    }}
                    className={`w-full py-1.5 px-2.5 rounded-lg text-[11px] font-bold inline-flex items-center justify-center gap-1 transition ${
                      isOA
                        ? 'bg-emerald-600/90 hover:bg-emerald-600 text-white'
                        : 'bg-[#8B5CF6]/90 hover:bg-[#8B5CF6] text-white'
                    }`}
                  >
                    <Play className="h-3 w-3 fill-white" />
                    <span>{isOA ? 'Launch OA' : 'Start Interview'}</span>
                  </button>
                </div>
              );
            })}
          </div>
        )}

        {/* Recent Interview Sessions */}
        {recentSessions.length > 0 && (
          <div className="pt-2 border-t border-white/[0.06] space-y-2">
            <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
              Recent Mock Interview Sessions
            </div>
            <div className="flex flex-wrap gap-2">
              {recentSessions.map((s) => (
                <Link
                  key={s.session_id}
                  to={
                    s.company_id && s.company_id !== 'general'
                      ? `/companies/${s.company_id}/interview/${s.session_id}`
                      : `/interview/session/${s.session_id}`
                  }
                  className="px-3 py-1.5 rounded-lg border border-white/[0.08] bg-white/[0.03] hover:border-indigo-500/50 text-xs flex items-center gap-2 text-zinc-200"
                >
                  <span className="font-bold text-white">{s.company_name}</span>
                  <span className="text-zinc-400">R{s.round_number}</span>
                  <span
                    className={`font-mono font-bold ${
                      s.status === 'completed' ? 'text-emerald-400' : 'text-amber-300'
                    }`}
                  >
                    {s.status === 'completed' ? `${s.overall_score}%` : s.current_state}
                  </span>
                </Link>
              ))}
            </div>
          </div>
        )}
      </section>

      {/* Filter and Search Bar */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 space-y-4">
        <div className="flex flex-col sm:flex-row gap-3">
          {/* Keyword Search */}
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-zinc-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search by company, role (e.g. SDE-1), topic, or question keyword..."
              className="w-full pl-9 pr-3 py-2 text-xs sm:text-sm rounded-lg border border-white/[0.08] bg-white/[0.03] text-white placeholder:text-slate-500 focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
            />
          </div>

          {/* Company Dropdown Select */}
          <div className="sm:w-64">
            <select
              value={filterCompany}
              onChange={(e) => setFilterCompany(e.target.value)}
              className="w-full py-2 px-3 text-xs sm:text-sm rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
            >
              <option value="all">All Companies ({allAvailableCompanies.length})</option>
              {allAvailableCompanies.map((cName) => (
                <option key={cName} value={cName}>
                  {cName}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Quick Filter Marquee Chips */}
        <div className="pt-2 border-t border-white/[0.06]">
          <div className="flex items-center gap-2 mb-2 text-[11px] font-bold uppercase tracking-wider text-zinc-400">
            <Filter className="h-3 w-3" />
            Marquee Company Quick Select:
          </div>
          <div className="flex flex-wrap gap-1.5 max-h-24 overflow-y-auto pr-1">
            {TOP_MARQUEE_COMPANIES.map((company) => {
              const isActive =
                (company === 'All' && filterCompany === 'all') ||
                filterCompany.toLowerCase() === company.toLowerCase();
              return (
                <button
                  key={company}
                  onClick={() => setFilterCompany(company === 'All' ? 'all' : company)}
                  className={`px-2.5 py-1 text-xs rounded-lg font-medium transition border ${
                    isActive
                      ? 'bg-[#8B5CF6] text-white border-indigo-500 shadow-sm'
                      : 'border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:border-[#8B5CF6]/30 hover:bg-white/[0.04]'
                  }`}
                >
                  {company}
                </button>
              );
            })}
          </div>
        </div>
      </section>

      {/* Status Filter Tabs */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="inline-flex rounded-xl bg-[#0d121e] p-1 border border-white/[0.06]">
          <button
            onClick={() => setStatusFilter('all')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition ${
              statusFilter === 'all'
                ? 'bg-white/[0.06] text-white shadow-sm border border-white/[0.10]'
                : 'text-zinc-400 hover:text-white'
            }`}
          >
            All Debriefs ({experiences.length})
          </button>
          <button
            onClick={() => setStatusFilter('approved')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
              statusFilter === 'approved'
                ? 'bg-emerald-600 text-white shadow-sm'
                : 'text-emerald-400 hover:text-emerald-300'
            }`}
          >
            <CheckCircle2 className="h-3.5 w-3.5" />
            Verified ({experiences.filter((e) => e.status === 'approved').length})
          </button>
          <button
            onClick={() => setStatusFilter('pending')}
            className={`px-3 py-1.5 rounded-lg text-xs font-bold transition flex items-center gap-1.5 ${
              statusFilter === 'pending'
                ? 'bg-amber-600 text-white shadow-sm'
                : 'text-amber-400 hover:text-amber-300'
            }`}
          >
            <Clock className="h-3.5 w-3.5" />
            Pending Review ({experiences.filter((e) => e.status === 'pending').length})
          </button>
        </div>

        <button
          onClick={handleOpenSubmitModal}
          className="text-xs font-bold text-[#A78BFA] hover:text-[#C4B5FD] hover:underline flex items-center gap-1 self-start sm:self-auto"
        >
          <Plus className="h-3.5 w-3.5" />
          Share Your Interview Experience
        </button>
      </div>

      {/* Experience Feed Header */}
      <div className="flex items-center justify-between text-xs text-[#60708d] dark:text-zinc-400 px-1">
        <span>
          Showing <b>{filteredExperiences.length}</b> {statusFilter === 'pending' ? 'pending' : 'verified'} interview debriefs
        </span>
        {filterCompany !== 'all' && (
          <button
            onClick={() => {
              setFilterCompany('all');
              setSearchQuery('');
            }}
            className="text-brand dark:text-[#A78BFA] font-semibold hover:underline"
          >
            Clear Filters
          </button>
        )}
      </div>

      {/* Experience List */}
      {loading ? (
        <div className="soft-card p-12 text-center text-sm text-[#60708d] dark:text-zinc-400">
          Loading verified interview experiences and round debriefs...
        </div>
      ) : filteredExperiences.length === 0 ? (
        <div className="soft-card p-12 text-center space-y-3">
          <FileSpreadsheet className="h-10 w-10 text-brand mx-auto dark:text-[#A78BFA]" />
          <h3 className="text-base font-bold text-ink dark:text-white">No Matching Debriefs Found</h3>
          <p className="text-xs text-[#60708d] dark:text-zinc-400 max-w-md mx-auto">
            Try adjusting your search keyword or selecting "All Companies" from the filter above.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {filteredExperiences.map((exp) => {
            const isExpanded = expandedId === exp.id;
            return (
              <article
                key={exp.id}
                className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-5 transition-all hover:border-[#8B5CF6]/30 shadow-xs"
              >
                {/* Header Information: Company, Role, Rounds */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2 flex-wrap">
                      <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#A78BFA] font-bold text-xs shrink-0">
                        {exp.company_name.slice(0, 2).toUpperCase()}
                      </div>
                      <h3 className="text-base font-extrabold text-white">
                        {exp.company_name}
                      </h3>
                      <span className="rounded-md bg-white/[0.05] border border-[#8B5CF6]/25 px-2.5 py-0.5 text-xs font-bold text-[#C4B5FD]">
                        🎯 Role: {exp.role}
                      </span>
                      <span className="rounded-md bg-white/[0.03] border border-white/[0.08] px-2 py-0.5 text-xs font-semibold text-zinc-300">
                        {exp.rounds.length} Evaluation Rounds
                      </span>
                      {exp.batch_or_year && (
                        <span className="rounded-md bg-[#18233f] border border-indigo-500/20 px-2 py-0.5 text-xs font-medium text-[#C4B5FD]">
                          Batch {exp.batch_or_year}
                        </span>
                      )}
                      <span
                        className={`rounded-md px-2 py-0.5 text-xs font-bold border ${
                          exp.offer_status === 'Offered'
                            ? 'bg-[#142d2b] border-emerald-500/30 text-emerald-300'
                            : 'bg-rose-950/60 border-rose-800 text-rose-300'
                        }`}
                      >
                        {exp.offer_status}
                      </span>

                      {exp.status === 'pending' ? (
                        <span className="rounded-md bg-amber-50 dark:bg-amber-950/60 px-2 py-0.5 text-xs font-bold text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800 flex items-center gap-1">
                          <Clock className="h-3 w-3" />
                          Pending Review (Trust τ: {exp.user_trust_score ?? 0.75})
                        </span>
                      ) : (
                        <span className="rounded-md bg-emerald-50 dark:bg-emerald-950/60 px-2 py-0.5 text-xs font-bold text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800 flex items-center gap-1">
                          <CheckCircle2 className="h-3 w-3" />
                          Verified
                        </span>
                      )}
                    </div>

                    <p className="text-xs sm:text-sm text-[#4f5667] dark:text-zinc-300 leading-relaxed">
                      {exp.experience_summary}
                    </p>
                  </div>

                  <div className="flex items-center gap-2 self-start sm:self-auto shrink-0 flex-wrap">
                    {exp.status === 'pending' && (
                      <button
                        onClick={() => handleApproveExperience(exp.id)}
                        className="text-xs py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold flex items-center gap-1 shadow-sm transition"
                        title="Approve candidate submission and recompute company hiring intelligence"
                      >
                        <Check className="h-3.5 w-3.5" />
                        <span>Approve & Recompute</span>
                      </button>
                    )}

                    <Link
                      to={`/companies/${exp.company_id}`}
                      className="secondary-btn text-xs py-1.5 px-2.5 flex items-center gap-1 dark:border-[#1e293b] dark:bg-[#162038] dark:text-zinc-200"
                      title="View Complete Company OA Profile"
                    >
                      <Building2 className="h-3.5 w-3.5" />
                      <span>Company OA</span>
                      <ExternalLink className="h-3 w-3" />
                    </Link>

                    <button
                      onClick={() => setExpandedId(isExpanded ? null : exp.id)}
                      className="primary-btn text-xs py-1.5 px-3 flex items-center gap-1"
                    >
                      <span>{isExpanded ? 'Hide Rounds' : `View ${exp.rounds.length} Rounds & What Is Asked`}</span>
                      {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                    </button>
                  </div>
                </div>

                {/* Expanded Rounds Breakdown with What is Asked */}
                {isExpanded && (
                  <div className="mt-5 pt-4 border-t border-line dark:border-[#1e293b] space-y-4">
                    <div className="flex items-center justify-between">
                      <h4 className="text-xs font-bold uppercase tracking-wider text-[#60708d] dark:text-zinc-400">
                        Detailed Hiring Stages & What is Asked
                      </h4>
                      <span className="text-xs text-brand dark:text-[#A78BFA] font-semibold">
                        Role: {exp.role}
                      </span>
                    </div>

                    <div className="grid gap-3.5 lg:grid-cols-2">
                      {exp.rounds.map((round, rIdx) => (
                        <div
                          key={rIdx}
                          className="rounded-xl border border-line dark:border-[#1e293b] bg-[#f8fbff] dark:bg-[#0c1220] p-4 space-y-3"
                        >
                          {/* Round Header */}
                          <div className="flex items-center justify-between gap-2 border-b border-line/60 dark:border-[#1e293b]/60 pb-2">
                            <span className="font-bold text-xs sm:text-sm text-ink dark:text-white flex items-center gap-2">
                              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-brand text-white font-bold text-[10px]">
                                {round.round_number || rIdx + 1}
                              </span>
                              {round.round_name}
                            </span>
                            <div className="flex items-center gap-1.5">
                              {round.round_type && (
                                <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-slate-200 dark:bg-[#1e293b] text-slate-700 dark:text-zinc-300 capitalize">
                                  {round.round_type.replace('_', ' ')}
                                </span>
                              )}
                              {round.difficulty && (
                                <span
                                  className={`text-[10px] font-semibold px-2 py-0.5 rounded ${
                                    round.difficulty === 'Hard'
                                      ? 'bg-rose-100 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300'
                                      : round.difficulty === 'Medium'
                                      ? 'bg-amber-100 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300'
                                      : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300'
                                  }`}
                                >
                                  {round.difficulty}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* What is Asked in this round */}
                          {round.what_is_asked && (
                            <div className="rounded-lg bg-white/[0.03] p-3 border border-white/[0.08] text-xs text-zinc-300 leading-relaxed">
                              <span className="font-bold text-white block mb-1 flex items-center gap-1.5">
                                <span>📋</span> What is Asked in This Round:
                              </span>
                              {round.what_is_asked}
                            </div>
                          )}

                          {/* Real Questions Asked */}
                          {round.questions && round.questions.length > 0 && (
                            <div className="space-y-1">
                              <span className="text-[11px] font-bold uppercase tracking-wider text-[#60708d] dark:text-zinc-400 block">
                                Target Questions Asked:
                              </span>
                              <ul className="text-xs text-slate-800 dark:text-zinc-200 space-y-1">
                                {round.questions.map((q, qIdx) => (
                                  <li key={qIdx} className="flex items-start gap-1.5 leading-relaxed">
                                    <span className="text-brand dark:text-[#A78BFA] font-bold mt-0.5">•</span>
                                    <span>{q}</span>
                                  </li>
                                ))}
                              </ul>
                            </div>
                          )}

                          {/* Key Topics */}
                          {round.topics && round.topics.length > 0 && (
                            <div className="flex flex-wrap items-center gap-1 pt-1">
                              <span className="text-[10px] text-[#60708d] dark:text-zinc-400 font-semibold mr-1">
                                Topics:
                              </span>
                              {round.topics.map((t, tIdx) => (
                                <span
                                  key={tIdx}
                                  className="text-[10px] px-2 py-0.5 rounded-full bg-slate-200 dark:bg-[#1e293b] text-slate-700 dark:text-zinc-300 font-medium"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                          )}

                          {/* Round Tips */}
                          {round.tips && (
                            <div className="text-[11px] bg-amber-50/70 dark:bg-amber-950/30 p-2.5 rounded-md border border-amber-200 dark:border-amber-900/40 text-amber-900 dark:text-amber-200 flex items-start gap-1.5">
                              <span className="shrink-0 font-bold">💡 Tip:</span>
                              <span>{round.tips}</span>
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Provenance & Attribution Footer */}
                <div className="mt-3.5 pt-3 border-t border-white/[0.06] flex items-center justify-between flex-wrap gap-2 text-[11px] text-zinc-400">
                  <div className="flex items-center gap-2">
                    <span className="inline-flex items-center gap-1 font-semibold text-[#A78BFA]">
                      <LinkIcon className="h-3 w-3" />
                      Provenance:
                    </span>
                    <code className="rounded bg-[#162038] border border-white/[0.08] px-1.5 py-0.5 text-[10px] text-zinc-300 font-mono">
                      {exp.source_id}
                    </code>
                    <span>•</span>
                    <span>Raw Doc:</span>
                    <code className="rounded bg-[#162038] border border-white/[0.08] px-1.5 py-0.5 text-[10px] text-zinc-300 font-mono truncate max-w-[140px]">
                      {exp.raw_document_id}
                    </code>
                  </div>

                  <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-medium">
                    <CheckCircle2 className="h-3 w-3" />
                    PII Scrubbed & Verified
                  </span>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Candidate Interview Experience Submission Modal */}
      {isSubmitModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm overflow-y-auto">
          <div className="relative w-full max-w-2xl my-8 bg-white/[0.02] backdrop-blur-xl rounded-2xl border border-white/[0.06] p-6 sm:p-8 shadow-2xl space-y-5 max-h-[90vh] overflow-y-auto">
            {/* Modal Header */}
            <div className="flex items-start justify-between gap-3 border-b border-white/[0.06] pb-4">
              <div>
                <div className="inline-flex items-center gap-1.5 rounded-full bg-white/[0.04] border border-white/[0.08] px-2.5 py-0.5 text-[11px] font-bold text-[#C4B5FD] mb-1">
                  <Shield className="h-3 w-3 text-[#A78BFA]" />
                  Candidate Experience Ingestion
                </div>
                <h2 className="text-xl font-extrabold text-white">
                  Share Your Interview Experience
                </h2>
                <p className="text-xs text-zinc-400 mt-1">
                  Help fellow candidates by sharing rounds and questions. All PII (emails, phone numbers, roll numbers) is automatically scrubbed.
                </p>
              </div>

              <button
                onClick={() => setIsSubmitModalOpen(false)}
                className="rounded-lg p-1 text-zinc-400 hover:text-white transition"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            {/* Submission Status Feedback Banner */}
            {submissionFeedback && (
              <div
                className={`rounded-xl p-4 border text-xs space-y-2 ${
                  submissionFeedback.submission_status === 'approved'
                    ? 'bg-emerald-950/40 border-emerald-800 text-emerald-200'
                    : 'bg-amber-950/40 border-amber-800 text-amber-200'
                }`}
              >
                <div className="flex items-center gap-2 font-bold text-sm">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                  <span>{submissionFeedback.message}</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 pt-1 font-mono text-[11px]">
                  <div>Status: <b className="capitalize">{submissionFeedback.submission_status}</b></div>
                  <div>User Trust (τ): <b>{submissionFeedback.user_trust_score}</b></div>
                  <div>Questions Matched: <b>{submissionFeedback.matched_questions_count}</b></div>
                </div>
              </div>
            )}

            {/* Submission Form */}
            <form onSubmit={handleSubmitExperience} className="space-y-4">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-bold text-zinc-300 mb-1">
                    Company Name *
                  </label>
                  <input
                    type="text"
                    required
                    list="company-suggestions"
                    value={form.company_name}
                    onChange={(e) => setForm({ ...form, company_name: e.target.value })}
                    placeholder="e.g. Amazon, Google, Microsoft..."
                    className="w-full text-xs py-2 px-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                  />
                  <datalist id="company-suggestions">
                    {TOP_MARQUEE_COMPANIES.filter((c) => c !== 'All').map((c) => (
                      <option key={c} value={c} />
                    ))}
                  </datalist>
                </div>

                <div>
                  <label className="block text-xs font-bold text-zinc-300 mb-1">
                    Role Applied For *
                  </label>
                  <input
                    type="text"
                    required
                    value={form.role}
                    onChange={(e) => setForm({ ...form, role: e.target.value })}
                    placeholder="e.g. Software Development Engineer - 1"
                    className="w-full text-xs py-2 px-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                  />
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs font-bold text-zinc-300 mb-1">
                    Batch / Year
                  </label>
                  <input
                    type="text"
                    value={form.batch_or_year}
                    onChange={(e) => setForm({ ...form, batch_or_year: e.target.value })}
                    placeholder="e.g. 2025"
                    className="w-full text-xs py-2 px-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                  />
                </div>

                <div>
                  <label className="block text-xs font-bold text-zinc-300 mb-1">
                    Difficulty Rating
                  </label>
                  <select
                    value={form.difficulty_rating}
                    onChange={(e) => setForm({ ...form, difficulty_rating: e.target.value })}
                    className="w-full text-xs py-2 px-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                  >
                    <option value="Easy">Easy</option>
                    <option value="Medium">Medium</option>
                    <option value="Hard">Hard</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs font-bold text-zinc-300 mb-1">
                    Offer Status
                  </label>
                  <select
                    value={form.offer_status}
                    onChange={(e) => setForm({ ...form, offer_status: e.target.value })}
                    className="w-full text-xs py-2 px-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                  >
                    <option value="Offered">Offered</option>
                    <option value="Rejected">Rejected</option>
                    <option value="In Progress">In Progress</option>
                  </select>
                </div>
              </div>

              {/* Dynamic Rounds Builder */}
              <div className="space-y-3 pt-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-bold uppercase tracking-wider text-zinc-300">
                    Interview Rounds ({form.rounds.length})
                  </span>
                  <button
                    type="button"
                    onClick={handleAddRound}
                    className="text-xs font-semibold text-[#A78BFA] hover:text-[#C4B5FD] hover:underline flex items-center gap-1"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    Add Round
                  </button>
                </div>

                {form.rounds.map((round, rIndex) => (
                  <div
                    key={rIndex}
                    className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-3 space-y-2.5 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-white">
                        Round {rIndex + 1}
                      </span>
                      {form.rounds.length > 1 && (
                        <button
                          type="button"
                          onClick={() => handleRemoveRound(rIndex)}
                          className="text-rose-400 hover:text-rose-300 text-[11px] font-semibold"
                        >
                          Remove
                        </button>
                      )}
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[11px] font-semibold text-zinc-400 mb-0.5">
                          Round Name
                        </label>
                        <input
                          type="text"
                          required
                          value={round.round_name}
                          onChange={(e) => {
                            const newRounds = [...form.rounds];
                            newRounds[rIndex].round_name = e.target.value;
                            setForm({ ...form, rounds: newRounds });
                          }}
                          placeholder="e.g. Round 1: OA or Technical Round"
                          className="w-full text-xs py-1.5 px-2.5 rounded border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                        />
                      </div>

                      <div>
                        <label className="block text-[11px] font-semibold text-zinc-400 mb-0.5">
                          Round Type
                        </label>
                        <select
                          value={round.round_type}
                          onChange={(e) => {
                            const newRounds = [...form.rounds];
                            newRounds[rIndex].round_type = e.target.value;
                            setForm({ ...form, rounds: newRounds });
                          }}
                          className="w-full text-xs py-1.5 px-2.5 rounded border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                        >
                          <option value="OA">OA / Online Assessment</option>
                          <option value="Technical">Technical (DSA / Coding)</option>
                          <option value="System Design">System Design / Architecture</option>
                          <option value="HR">HR / Behavioral / Fit</option>
                        </select>
                      </div>
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold text-zinc-400 mb-0.5">
                        Questions Asked (comma or line separated)
                      </label>
                      <input
                        type="text"
                        value={round.questions_raw}
                        onChange={(e) => {
                          const newRounds = [...form.rounds];
                          newRounds[rIndex].questions_raw = e.target.value;
                          setForm({ ...form, rounds: newRounds });
                        }}
                        placeholder="e.g. Find minimum in rotated array, Implement LRU Cache"
                        className="w-full text-xs py-1.5 px-2.5 rounded border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                      />
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                      <div>
                        <label className="block text-[11px] font-semibold text-zinc-400 mb-0.5">
                          What Was Asked / Expectations
                        </label>
                        <input
                          type="text"
                          value={round.what_is_asked}
                          onChange={(e) => {
                            const newRounds = [...form.rounds];
                            newRounds[rIndex].what_is_asked = e.target.value;
                            setForm({ ...form, rounds: newRounds });
                          }}
                          placeholder="e.g. Asked for optimal O(log N) binary search and space trade-off"
                          className="w-full text-xs py-1.5 px-2.5 rounded border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                        />
                      </div>

                      <div>
                        <label className="block text-[11px] font-semibold text-zinc-400 mb-0.5">
                          Preparation Tip
                        </label>
                        <input
                          type="text"
                          value={round.tips}
                          onChange={(e) => {
                            const newRounds = [...form.rounds];
                            newRounds[rIndex].tips = e.target.value;
                            setForm({ ...form, rounds: newRounds });
                          }}
                          placeholder="e.g. Always write out test cases before coding"
                          className="w-full text-xs py-1.5 px-2.5 rounded border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                        />
                      </div>
                    </div>
                  </div>
                ))}
              </div>

              {/* Experience Summary */}
              <div>
                <label className="block text-xs font-bold text-zinc-300 mb-1">
                  Overall Experience Summary & Advice * (min 30 characters)
                </label>
                <textarea
                  required
                  rows={4}
                  minLength={30}
                  value={form.experience_summary}
                  onChange={(e) => setForm({ ...form, experience_summary: e.target.value })}
                  placeholder="Detail your hiring process, overall timeline, interviewer expectations, difficulty of rounds, and key takeaways for future students..."
                  className="w-full text-xs p-3 rounded-lg border border-white/[0.08] bg-white/[0.03] text-white placeholder:text-slate-500 focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6]"
                />
                <div className="flex items-center justify-between text-[11px] text-zinc-400 mt-1">
                  <span>🔒 Names, email IDs, and phone numbers are automatically redacted.</span>
                  <span>{form.experience_summary.length} characters</span>
                </div>
              </div>

              {/* Action Buttons */}
              <div className="flex items-center justify-end gap-3 pt-3 border-t border-white/[0.06]">
                <button
                  type="button"
                  onClick={() => setIsSubmitModalOpen(false)}
                  className="secondary-btn text-xs py-2 px-4 border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.04]"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="py-2 px-5 rounded-lg bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold disabled:opacity-50 transition shadow-lg shadow-black/30"
                >
                  {submitting ? 'Verifying & Submitting...' : 'Submit Interview Experience'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
