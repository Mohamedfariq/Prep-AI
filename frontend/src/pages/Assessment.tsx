import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  Brain,
  Building2,
  Check,
  CheckCircle2,
  Clock,
  Code2,
  Cpu,
  Eye,
  FileCode,
  HelpCircle,
  Layers,
  ListOrdered,
  Play,
  RotateCcw,
  Send,
  Shield,
  ShieldAlert,
  Sparkles,
  Terminal,
  X,
  XCircle,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { LoadingState } from '../components/State';
import { api } from '../services/api';

interface VisibleTestCase {
  input: string;
  expected_output: string;
}

interface CodingQuestionItem {
  id: string;
  section: 'coding';
  title: string;
  difficulty: string;
  topics: string[];
  description: string;
  constraints: string[];
  starter_code: { [lang: string]: string };
  visible_test_cases: VisibleTestCase[];
}

interface MCQQuestionItem {
  id: string;
  section: 'aptitude' | 'cs_mcq';
  topic: string;
  subtopic?: string;
  difficulty: string;
  question: string;
  options: string[];
}

interface RunTestResult {
  status: string;
  test_cases_passed: number;
  total_test_cases: number;
  execution_time_ms: number;
  details: {
    test_case_index: number;
    passed: boolean;
    time_ms: number;
    input: string;
    expected: string;
    actual: string;
    status: string;
  }[];
}

interface QuestionResultReview {
  id: string;
  question_id: string;
  section: string;
  title: string;
  topic: string;
  difficulty: string;
  user_answer: string;
  is_correct: boolean;
  partial_score: number;
  score_awarded: number;
  max_score: number;
  time_spent_seconds: number;
  test_cases_passed: number;
  total_test_cases: number;
  verdict: string;
}

interface AssessmentReport {
  attempt_id: string;
  company_id: string;
  company_name: string;
  status: string;
  score: number;
  total_possible: number;
  accuracy: number;
  time_spent_seconds: number;
  metrics: any;
  llm_summary?: string;
  integrity_events_count: number;
  question_results: QuestionResultReview[];
}

export function Assessment() {
  const { assessmentId, companyId } = useParams<{ assessmentId: string; companyId?: string }>();
  const navigate = useNavigate();

  // Loading & session state
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [attemptData, setAttemptData] = useState<any>(null);

  // Assessment Questions
  const [codingQuestions, setCodingQuestions] = useState<CodingQuestionItem[]>([]);
  const [aptitudeQuestions, setAptitudeQuestions] = useState<MCQQuestionItem[]>([]);
  const [csQuestions, setCsQuestions] = useState<MCQQuestionItem[]>([]);

  // Navigation state
  const [activeSection, setActiveSection] = useState<'coding' | 'aptitude' | 'cs_mcq'>('coding');
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState(0);
  const [sidebarFilter, setSidebarFilter] = useState<'all' | 'coding' | 'aptitude' | 'cs_mcq'>('all');

  // Candidate Answers
  // question_id -> code string (for coding) or selected option index string (for MCQ)
  const [answers, setAnswers] = useState<{ [qId: string]: string }>({});
  const [codingLanguages, setCodingLanguages] = useState<{ [qId: string]: string }>({});

  // Code Execution Runner State
  const [runningCode, setRunningCode] = useState(false);
  const [runResult, setRunResult] = useState<RunTestResult | null>(null);

  // Server Timer
  const [secondsRemaining, setSecondsRemaining] = useState<number>(3600);
  const timerRef = useRef<any>(null);

  // Integrity Monitoring
  const [integrityIncidents, setIntegrityIncidents] = useState<number>(0);
  const [integrityAlert, setIntegrityAlert] = useState<string | null>(null);

  // Submission State
  const [submitting, setSubmitting] = useState(false);
  const [isConfirmModalOpen, setIsConfirmModalOpen] = useState(false);
  const [completedReport, setCompletedReport] = useState<AssessmentReport | null>(null);

  // Fetch assessment payload
  useEffect(() => {
    async function loadAssessment() {
      try {
        setLoading(true);
        const res = await api.get(`/api/oa/${assessmentId}`);
        const data = res.data;
        setAttemptData(data);

        // Check if already completed
        if (data.status === 'submitted' || data.status === 'timed_out') {
          const resultsRes = await api.get(`/api/oa/${assessmentId}/results`);
          setCompletedReport(resultsRes.data);
          setLoading(false);
          return;
        }

        const sec = data.sections || {};
        const cod = sec.coding || [];
        const apt = sec.aptitude || [];
        const cs = sec.cs_mcq || [];

        setCodingQuestions(cod);
        setAptitudeQuestions(apt);
        setCsQuestions(cs);

        // Do NOT initialize starter code - code starts empty per HackerRank style
        const initialAnswers: { [qId: string]: string } = {};
        const initialLangs: { [qId: string]: string } = {};
        cod.forEach((p: CodingQuestionItem) => {
          initialAnswers[p.id] = '';
          initialLangs[p.id] = 'python';
        });
        setAnswers(initialAnswers);
        setCodingLanguages(initialLangs);

        // Set remaining time from server
        setSecondsRemaining(data.time_remaining_seconds || 3600);

        if (cod.length > 0) setActiveSection('coding');
        else if (apt.length > 0) setActiveSection('aptitude');
        else setActiveSection('cs_mcq');
      } catch (err: any) {
        console.error('Failed to load assessment', err);
        setError(err.response?.data?.detail || 'Failed to load assessment session.');
      } finally {
        setLoading(false);
      }
    }

    if (assessmentId) {
      loadAssessment();
    }
  }, [assessmentId]);

  // Countdown timer countdown effect
  useEffect(() => {
    if (completedReport || loading) return;

    timerRef.current = setInterval(() => {
      setSecondsRemaining((prev) => {
        if (prev <= 1) {
          clearInterval(timerRef.current);
          handleAutoSubmit('Time Expired');
          return 0;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(timerRef.current);
  }, [completedReport, loading]);

  // Anti-cheat Event Listeners (Tab Switches & Paste Events)
  useEffect(() => {
    if (completedReport) return;

    function handleVisibilityChange() {
      if (document.hidden) {
        setIntegrityIncidents((prev) => prev + 1);
        setIntegrityAlert('Integrity Notice: Tab switch detected and recorded.');
        api.post(`/api/oa/${assessmentId}/log-integrity`, {
          event_type: 'tab_switch',
          details: 'Candidate navigated away from the assessment tab.',
        });
        setTimeout(() => setIntegrityAlert(null), 5000);
      }
    }

    function handleWindowBlur() {
      api.post(`/api/oa/${assessmentId}/log-integrity`, {
        event_type: 'window_blur',
        details: 'Candidate lost focus on assessment window.',
      });
    }

    document.addEventListener('visibilitychange', handleVisibilityChange);
    window.addEventListener('blur', handleWindowBlur);

    return () => {
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('blur', handleWindowBlur);
    };
  }, [assessmentId, completedReport]);

  // Helper to format remaining timer
  const formattedTimer = useMemo(() => {
    const mins = Math.floor(secondsRemaining / 60);
    const secs = secondsRemaining % 60;
    return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
  }, [secondsRemaining]);

  // Active question list based on selected section
  const currentSectionQuestions = useMemo(() => {
    if (activeSection === 'coding') return codingQuestions;
    if (activeSection === 'aptitude') return aptitudeQuestions;
    return csQuestions;
  }, [activeSection, codingQuestions, aptitudeQuestions, csQuestions]);

  const currentQuestion = currentSectionQuestions[currentQuestionIndex];

  // Unified Questions for HackerRank-style problem sidebar
  const allQuestions = useMemo(() => {
    const list: {
      id: string;
      globalIndex: number;
      sectionIndex: number;
      section: 'coding' | 'aptitude' | 'cs_mcq';
      sectionLabel: string;
      title: string;
      topic: string;
      difficulty: string;
    }[] = [];
    let gIdx = 0;
    codingQuestions.forEach((q, sIdx) => {
      list.push({
        id: q.id,
        globalIndex: gIdx++,
        sectionIndex: sIdx,
        section: 'coding',
        sectionLabel: 'Coding',
        title: q.title || `Coding Problem ${sIdx + 1}`,
        topic: q.topics?.[0] || 'Algorithms',
        difficulty: q.difficulty || 'Medium',
      });
    });
    aptitudeQuestions.forEach((q, sIdx) => {
      list.push({
        id: q.id,
        globalIndex: gIdx++,
        sectionIndex: sIdx,
        section: 'aptitude',
        sectionLabel: 'Aptitude',
        title: q.topic ? `${q.topic} - Q${sIdx + 1}` : `Aptitude Q${sIdx + 1}`,
        topic: q.topic || 'Quantitative',
        difficulty: q.difficulty || 'Medium',
      });
    });
    csQuestions.forEach((q, sIdx) => {
      list.push({
        id: q.id,
        globalIndex: gIdx++,
        sectionIndex: sIdx,
        section: 'cs_mcq',
        sectionLabel: 'CS MCQ',
        title: q.topic ? `${q.topic} - Q${sIdx + 1}` : `CS MCQ Q${sIdx + 1}`,
        topic: q.topic || 'Core CS',
        difficulty: q.difficulty || 'Medium',
      });
    });
    return list;
  }, [codingQuestions, aptitudeQuestions, csQuestions]);

  const currentUnifiedIndex = allQuestions.findIndex(
    (uq) => uq.section === activeSection && uq.sectionIndex === currentQuestionIndex,
  );

  function selectQuestion(q: { section: 'coding' | 'aptitude' | 'cs_mcq'; sectionIndex: number }) {
    setActiveSection(q.section);
    setCurrentQuestionIndex(q.sectionIndex);
    setRunResult(null);
  }

  function handleNextQuestion() {
    if (currentUnifiedIndex >= 0 && currentUnifiedIndex < allQuestions.length - 1) {
      selectQuestion(allQuestions[currentUnifiedIndex + 1]);
    }
  }

  function handlePrevQuestion() {
    if (currentUnifiedIndex > 0) {
      selectQuestion(allQuestions[currentUnifiedIndex - 1]);
    }
  }

  // Filtered questions in HackerRank sidebar
  const visibleSidebarQuestions = useMemo(() => {
    if (sidebarFilter === 'all') return allQuestions;
    return allQuestions.filter((q) => q.section === sidebarFilter);
  }, [allQuestions, sidebarFilter]);

  // Stats calculation
  const totalQuestionsCount = allQuestions.length;

  const answeredQuestionsCount = Object.keys(answers).filter(
    (k) => answers[k] !== undefined && answers[k].trim() !== '',
  ).length;

  // Handle Tab, Shift+Tab, and Enter indentation in the code editor
  const handleEditorKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (!currentQuestion) return;

    if (e.key === 'Tab') {
      e.preventDefault();
      const textarea = e.currentTarget;
      const { selectionStart, selectionEnd, value } = textarea;
      const tabString = '    '; // Standard 4-space tab

      if (e.shiftKey) {
        // Shift + Tab: Dedent selected lines or current line
        const lineStartIndex =
          selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
        const selectedBlock = value.substring(lineStartIndex, selectionEnd);
        const lines = selectedBlock.split('\n');

        let dedentedCharsFirstLine = 0;
        let totalDedented = 0;

        const dedentedLines = lines.map((line, idx) => {
          const match = line.match(/^ {1,4}/);
          if (match) {
            const spacesToRemove = match[0].length;
            totalDedented += spacesToRemove;
            if (idx === 0) dedentedCharsFirstLine = spacesToRemove;
            return line.slice(spacesToRemove);
          }
          return line;
        });

        const newText =
          value.substring(0, lineStartIndex) +
          dedentedLines.join('\n') +
          value.substring(selectionEnd);

        setAnswers({ ...answers, [currentQuestion.id]: newText });

        requestAnimationFrame(() => {
          const newStart = Math.max(lineStartIndex, selectionStart - dedentedCharsFirstLine);
          const newEnd = Math.max(newStart, selectionEnd - totalDedented);
          textarea.setSelectionRange(newStart, newEnd);
        });
      } else {
        if (selectionStart === selectionEnd) {
          // Single cursor: Insert 4 spaces at cursor position
          const newText =
            value.substring(0, selectionStart) +
            tabString +
            value.substring(selectionEnd);

          setAnswers({ ...answers, [currentQuestion.id]: newText });

          requestAnimationFrame(() => {
            textarea.setSelectionRange(
              selectionStart + tabString.length,
              selectionStart + tabString.length
            );
          });
        } else {
          // Multi-line indent: Prefix all selected lines with 4 spaces
          const lineStartIndex =
            selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
          const selectedBlock = value.substring(lineStartIndex, selectionEnd);
          const lines = selectedBlock.split('\n');

          const indentedLines = lines.map((line) => tabString + line);
          const newText =
            value.substring(0, lineStartIndex) +
            indentedLines.join('\n') +
            value.substring(selectionEnd);

          const addedTotal = tabString.length * lines.length;

          setAnswers({ ...answers, [currentQuestion.id]: newText });

          requestAnimationFrame(() => {
            textarea.setSelectionRange(
              selectionStart + tabString.length,
              selectionEnd + addedTotal
            );
          });
        }
      }
    } else if (e.key === 'Enter') {
      const textarea = e.currentTarget;
      const { selectionStart, selectionEnd, value } = textarea;

      // Smart auto-indent on Enter to preserve current line's leading indentation
      const lineStartIndex =
        selectionStart === 0 ? 0 : value.lastIndexOf('\n', selectionStart - 1) + 1;
      const currentLine = value.substring(lineStartIndex, selectionStart);
      const match = currentLine.match(/^(\s*)/);
      const indent = match ? match[1] : '';
      const trimmedRight = currentLine.trimEnd();
      const opensBlock = trimmedRight.endsWith(':') || trimmedRight.endsWith('{');

      if (indent || opensBlock) {
        e.preventDefault();
        const extraIndent = opensBlock ? '    ' : '';
        const insertion = '\n' + indent + extraIndent;
        const newText =
          value.substring(0, selectionStart) +
          insertion +
          value.substring(selectionEnd);

        setAnswers({ ...answers, [currentQuestion.id]: newText });

        requestAnimationFrame(() => {
          textarea.setSelectionRange(
            selectionStart + insertion.length,
            selectionStart + insertion.length
          );
        });
      }
    }
  };

  // Run Code against visible test cases
  async function handleRunCode() {
    if (!currentQuestion || currentQuestion.section !== 'coding') return;
    setRunningCode(true);
    setRunResult(null);

    const code = answers[currentQuestion.id] || '';
    const lang = codingLanguages[currentQuestion.id] || 'python';

    try {
      const res = await api.post(`/api/oa/${assessmentId}/run-code`, {
        question_id: currentQuestion.id,
        code,
        language: lang,
      });
      setRunResult(res.data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Execution error in test runner.');
    } finally {
      setRunningCode(false);
    }
  }

  // Handle final submission
  async function handleSubmitAssessment() {
    setSubmitting(true);
    setIsConfirmModalOpen(false);
    try {
      const answersPayload = Object.entries(answers).map(([qId, val]) => {
        let sec = 'coding';
        if (qId.startsWith('apt-')) sec = 'aptitude';
        else if (qId.startsWith('cs-')) sec = 'cs_mcq';

        return {
          question_id: qId,
          section: sec,
          answer_or_code: val,
          language: codingLanguages[qId] || 'python',
          time_spent_seconds: 120, // default time estimate
        };
      });

      const res = await api.post(`/api/oa/${assessmentId}/submit`, {
        answers: answersPayload,
        integrity_events: [],
      });

      // Load full results
      const resultsRes = await api.get(`/api/oa/${assessmentId}/results`);
      setCompletedReport(resultsRes.data);
    } catch (err: any) {
      alert(err.response?.data?.detail || 'Failed to submit assessment.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleAutoSubmit(reason: string) {
    if (completedReport) return;
    try {
      const answersPayload = Object.entries(answers).map(([qId, val]) => {
        let sec = 'coding';
        if (qId.startsWith('apt-')) sec = 'aptitude';
        else if (qId.startsWith('cs-')) sec = 'cs_mcq';

        return {
          question_id: qId,
          section: sec,
          answer_or_code: val,
          language: codingLanguages[qId] || 'python',
          time_spent_seconds: 60,
        };
      });

      await api.post(`/api/oa/${assessmentId}/submit`, {
        answers: answersPayload,
        integrity_events: [{ event_type: 'auto_submit', details: reason }],
      });

      const resultsRes = await api.get(`/api/oa/${assessmentId}/results`);
      setCompletedReport(resultsRes.data);
    } catch (err) {
      console.error('Auto-submit failed', err);
    }
  }

  const targetCompanyId = companyId || attemptData?.company_id;
  const companyReturnUrl = targetCompanyId ? `/companies/${targetCompanyId}` : '/personalized-oa';
  const companyReturnLabel = targetCompanyId
    ? `Back to ${attemptData?.company_name || 'Company'} Preparation`
    : 'Return to Assessments';

  if (loading) return <LoadingState />;

  if (error) {
    return (
      <div className="card p-8 text-center space-y-4 max-w-lg mx-auto my-12">
        <AlertTriangle className="h-10 w-10 text-rose-500 mx-auto" />
        <h2 className="text-xl font-bold text-ink dark:text-white">Assessment Error</h2>
        <p className="text-xs text-[#60708d] dark:text-zinc-400">{error}</p>
        <Link to={companyReturnUrl} className="primary-btn inline-flex items-center gap-2">
          <ArrowLeft className="h-4 w-4" />
          <span>{companyReturnLabel}</span>
        </Link>
      </div>
    );
  }

  // -------------------------------------------------------------
  // POST-SUBMISSION RESULTS VIEW (MODULE 4 SCORECARD & TELEMETRY)
  // -------------------------------------------------------------
  if (completedReport) {
    const metrics = completedReport.metrics || {};
    const sectionStats = metrics.sections || {};

    const sectionChartData = [
      {
        name: 'Coding',
        Earned: sectionStats.coding?.score_earned || 0,
        Max: sectionStats.coding?.max_score || 60,
      },
      {
        name: 'Aptitude',
        Earned: sectionStats.aptitude?.score_earned || 0,
        Max: sectionStats.aptitude?.max_score || 20,
      },
      {
        name: 'CS Fundamentals',
        Earned: sectionStats.cs_mcq?.score_earned || 0,
        Max: sectionStats.cs_mcq?.max_score || 20,
      },
    ];

    const topicPerf = metrics.topic_performance || {};
    const topicChartData = Object.entries(topicPerf).map(([topic, stats]: [string, any]) => ({
      subject: topic,
      score: Math.round(((stats.score || 0) / (stats.attempted || 1)) * 100),
    }));

    return (
      <div className="w-full min-w-0 space-y-6 pb-16">
        {/* Results Header Card */}
        <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-1.5 rounded-full bg-[#142d2b] border border-emerald-500/30 px-3 py-1 text-xs font-bold text-emerald-400 mb-2">
                <CheckCircle2 className="h-3.5 w-3.5" />
                Assessment Completed • {completedReport.company_name} Blueprint
              </div>
              <h1 className="text-2xl sm:text-3xl font-black text-white">
                Online Assessment Scorecard
              </h1>
              <p className="text-xs sm:text-sm text-zinc-400 mt-1">
                Deterministic metrics computed in SQL. BKT mastery updated for tested topics.
              </p>
            </div>

            <div className="flex items-center gap-3">
              <Link
                to={companyReturnUrl}
                className="secondary-btn text-xs py-2 px-3 inline-flex items-center gap-1.5 border-white/[0.08] bg-white/[0.03] text-zinc-200 hover:bg-white/[0.04]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                <span>{companyReturnLabel}</span>
              </Link>
              <Link
                to="/dashboard"
                className="py-2 px-4 rounded-lg bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold inline-flex items-center gap-1.5 shadow-lg shadow-black/30"
              >
                <span>View Dashboard</span>
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            </div>
          </div>

          {/* Metric Tiles */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-4 border-t border-white/[0.06]">
            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                Total Score
              </div>
              <div className="text-2xl font-black text-[#A78BFA] mt-1">
                {completedReport.score} / {completedReport.total_possible}
              </div>
              <div className="text-[10px] text-zinc-400 mt-0.5">
                {Math.round((completedReport.score / completedReport.total_possible) * 100)}% Overall
              </div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                Accuracy
              </div>
              <div className="text-2xl font-black text-emerald-400 mt-1">
                {completedReport.accuracy}%
              </div>
              <div className="text-[10px] text-zinc-400 mt-0.5">Correct Answers</div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                Time Spent
              </div>
              <div className="text-2xl font-black text-white mt-1">
                {Math.floor(completedReport.time_spent_seconds / 60)}m {completedReport.time_spent_seconds % 60}s
              </div>
              <div className="text-[10px] text-zinc-400 mt-0.5">Total Assessment Duration</div>
            </div>

            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
              <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                Integrity Incidents
              </div>
              <div className="text-2xl font-black text-zinc-200 mt-1">
                {completedReport.integrity_events_count}
              </div>
              <div className="text-[10px] text-zinc-400 mt-0.5">Tab Switch / Blur Events</div>
            </div>
          </div>
        </section>

        {/* LLM Feedback Paragraph */}
        {completedReport.llm_summary && (
          <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 border-l-4 border-l-indigo-500 space-y-2">
            <div className="flex items-center gap-2 text-xs font-bold text-[#A78BFA] uppercase tracking-wider">
              <Sparkles className="h-4 w-4" />
              <span>AI Performance Synthesis & Feedback</span>
            </div>
            <p className="text-xs sm:text-sm text-zinc-200 leading-relaxed">
              {completedReport.llm_summary}
            </p>
          </section>
        )}

        {/* Visual Charts: Section Breakdown & Topic Mastery */}
        <div className="grid gap-6 md:grid-cols-2">
          {/* Section Breakdown Bar Chart */}
          <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 space-y-4">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <BarChart className="h-4 w-4 text-[#A78BFA]" />
              Score by Assessment Section
            </h3>
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={sectionChartData} margin={{ top: 10, right: 10, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" opacity={0.15} stroke="#334155" />
                  <XAxis dataKey="name" tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <YAxis tick={{ fontSize: 11, fill: '#94a3b8' }} />
                  <Tooltip contentStyle={{ backgroundColor: '#111520', borderColor: '#232d45', color: '#f8fafc', borderRadius: '0.75rem' }} />
                  <Legend wrapperStyle={{ fontSize: 11 }} />
                  <Bar dataKey="Earned" fill="#6366f1" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Max" fill="#334155" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* Topic Performance Radar Chart */}
          <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 space-y-4">
            <h3 className="text-sm font-bold text-white flex items-center gap-2">
              <Brain className="h-4 w-4 text-violet-400" />
              Topic Mastery Performance (%)
            </h3>
            <div className="h-64 w-full">
              {topicChartData.length > 2 ? (
                <ResponsiveContainer width="100%" height="100%">
                  <RadarChart data={topicChartData}>
                    <PolarGrid stroke="#232d45" opacity={0.6} />
                    <PolarAngleAxis dataKey="subject" tick={{ fontSize: 10, fill: '#94a3b8' }} />
                    <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fontSize: 9, fill: '#64748b' }} />
                    <Radar
                      name="Score %"
                      dataKey="score"
                      stroke="#818cf8"
                      fill="#818cf8"
                      fillOpacity={0.4}
                    />
                  </RadarChart>
                </ResponsiveContainer>
              ) : (
                <div className="h-full flex items-center justify-center text-xs text-zinc-400">
                  Topic radar requires at least 3 distinct topics. Check breakdown below.
                </div>
              )}
            </div>
          </section>
        </div>

        {/* Question-by-Question Solution Review */}
        <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm sm:text-base font-bold text-white flex items-center gap-2">
              <ListOrdered className="h-4 w-4 text-[#A78BFA]" />
              Detailed Solutions & Test Case Review
            </h3>
            <span className="text-xs text-zinc-400">
              {completedReport.question_results.length} Questions Evaluated
            </span>
          </div>

          <div className="space-y-3">
            {completedReport.question_results.map((qr, idx) => (
              <div
                key={qr.id}
                className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4 space-y-2.5 text-xs"
              >
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="flex items-center gap-2">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full bg-white/[0.05] text-[#C4B5FD] font-bold text-[11px]">
                      {idx + 1}
                    </span>
                    <span className="font-extrabold text-white text-sm">{qr.title}</span>
                    <span className="px-2 py-0.5 rounded text-[10px] font-semibold bg-white/[0.05] text-[#C4B5FD] uppercase">
                      {qr.section}
                    </span>
                  </div>

                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-0.5 rounded-full font-bold text-[11px] ${
                        qr.is_correct
                          ? 'bg-emerald-950/60 text-emerald-300 border border-emerald-800'
                          : 'bg-rose-950/60 text-rose-300 border border-rose-800'
                      }`}
                    >
                      {qr.verdict} ({qr.score_awarded} / {qr.max_score} pts)
                    </span>
                  </div>
                </div>

                {qr.section === 'coding' && (
                  <div className="space-y-2 pt-1 font-mono text-[11px]">
                    <div className="text-zinc-400">
                      Test Cases Passed: <b>{qr.test_cases_passed} / {qr.total_test_cases}</b>
                    </div>
                    {qr.user_answer && (
                      <pre className="p-3 rounded-lg bg-[#0b101f] border border-white/[0.08] text-zinc-200 overflow-x-auto text-[11px]">
                        <code>{qr.user_answer}</code>
                      </pre>
                    )}
                  </div>
                )}

                {qr.section !== 'coding' && (
                  <div className="text-zinc-400 text-xs">
                    Your Selection: <b className="text-white font-mono">{qr.user_answer || 'None'}</b>
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>
    );
  }

  // -------------------------------------------------------------
  // ACTIVE EXAMINATION WORKSPACE
  // -------------------------------------------------------------
  return (
    <div className="w-full min-w-0 space-y-4 pb-16">
      {/* Assessment Header Bar */}
      <section className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 shadow-xs">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#A78BFA] font-black text-sm">
            {attemptData?.company_name?.slice(0, 2).toUpperCase() || 'OA'}
          </div>
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <Link
                to={companyReturnUrl}
                className="text-xs font-semibold text-[#A78BFA] hover:text-[#C4B5FD] hover:underline flex items-center gap-1"
                title="Return to preparation"
              >
                <ArrowLeft className="h-3 w-3" />
                {targetCompanyId ? (attemptData?.company_name || 'Company') : 'Assessments'}
              </Link>
              <span className="text-slate-500">/</span>
              <h1 className="font-extrabold text-base sm:text-lg text-white">
                {attemptData?.company_name || 'Technical'} Online Assessment
              </h1>
              <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-white/[0.05] text-[#C4B5FD] border border-[#8B5CF6]/25">
                {targetCompanyId ? 'Company OA' : 'Realistic OA'}
              </span>
            </div>
            <p className="text-xs text-zinc-400">
              {answeredQuestionsCount} of {totalQuestionsCount} questions answered
            </p>
          </div>
        </div>

        {/* Right Header: Countdown Timer & Integrity & Submit */}
        <div className="flex items-center gap-3 self-end sm:self-auto flex-wrap">
          {/* Integrity status badge */}
          <div
            className={`inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold border ${
              integrityIncidents > 0
                ? 'bg-amber-950/40 text-amber-300 border-amber-800'
                : 'bg-white/[0.03] text-zinc-300 border-white/[0.08]'
            }`}
            title="Tab switches and focus loss are logged per proctoring policy"
          >
            <Shield className="h-3.5 w-3.5" />
            <span>Anti-Cheat Active ({integrityIncidents})</span>
          </div>

          {/* Countdown Clock */}
          <div
            className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg font-mono text-xs sm:text-sm font-black border ${
              secondsRemaining < 300
                ? 'bg-rose-950/60 text-rose-400 border-rose-800 animate-pulse'
                : 'bg-[#8B5CF6]/15 text-[#C4B5FD] border-[#8B5CF6]/25'
            }`}
          >
            <Clock className="h-4 w-4" />
            <span>{formattedTimer}</span>
          </div>

          {/* Submit Action */}
          <button
            onClick={() => setIsConfirmModalOpen(true)}
            disabled={submitting}
            className="text-xs py-2 px-4 rounded-lg shadow-sm font-bold bg-emerald-600 hover:bg-emerald-500 text-white inline-flex items-center gap-1.5 transition-all"
          >
            <Send className="h-3.5 w-3.5" />
            <span>Submit Assessment</span>
          </button>
        </div>
      </section>

      {/* Subtle Integrity Alert Banner */}
      {integrityAlert && (
        <div className="rounded-xl bg-amber-950/40 p-3 text-xs text-amber-200 border border-amber-800 flex items-center justify-between gap-2 shadow-xs">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 shrink-0 text-amber-400" />
            <span>{integrityAlert}</span>
          </div>
          <button onClick={() => setIntegrityAlert(null)}>
            <X className="h-3.5 w-3.5 text-amber-400" />
          </button>
        </div>
      )}

      {/* HackerRank-style Main Examination Workspace: Left Question Sidebar + Right Workspace */}
      <div className="grid grid-cols-1 lg:grid-cols-[290px_1fr] gap-4 items-start w-full min-w-0">
        {/* LEFT SIDEBAR: HackerRank Question Selection */}
        <aside className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-4 space-y-3 sticky top-3 max-h-[calc(100vh-2rem)] flex flex-col shadow-xs">
          {/* Sidebar Header */}
          <div className="space-y-2 border-b border-white/[0.06] pb-3 shrink-0">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[#8B5CF6]/15 border border-[#8B5CF6]/25 text-[#A78BFA]">
                  <ListOrdered className="h-4 w-4" />
                </div>
                <h2 className="text-sm font-black text-white uppercase tracking-wider">
                  Questions
                </h2>
              </div>
              <span className="text-[11px] font-bold text-emerald-400 font-mono">
                {answeredQuestionsCount} / {totalQuestionsCount} Solved
              </span>
            </div>

            {/* Completion Progress Bar */}
            <div className="w-full bg-[#0d121e] h-2 rounded-full overflow-hidden border border-white/[0.06]">
              <div
                className="bg-gradient-to-r from-indigo-500 to-emerald-400 h-full rounded-full transition-all duration-300"
                style={{
                  width: `${totalQuestionsCount > 0 ? (answeredQuestionsCount / totalQuestionsCount) * 100 : 0}%`,
                }}
              />
            </div>

            {/* Filter Pills */}
            <div className="grid grid-cols-4 gap-1 pt-1">
              <button
                type="button"
                onClick={() => setSidebarFilter('all')}
                className={`py-1 text-[10px] font-bold rounded-md transition text-center ${
                  sidebarFilter === 'all'
                    ? 'bg-[#8B5CF6] text-white shadow-xs'
                    : 'bg-white/[0.03] text-zinc-400 hover:text-white'
                }`}
              >
                All ({totalQuestionsCount})
              </button>
              <button
                type="button"
                onClick={() => setSidebarFilter('coding')}
                className={`py-1 text-[10px] font-bold rounded-md transition text-center ${
                  sidebarFilter === 'coding'
                    ? 'bg-[#8B5CF6] text-white shadow-xs'
                    : 'bg-white/[0.03] text-zinc-400 hover:text-white'
                }`}
              >
                Code ({codingQuestions.length})
              </button>
              <button
                type="button"
                onClick={() => setSidebarFilter('aptitude')}
                className={`py-1 text-[10px] font-bold rounded-md transition text-center ${
                  sidebarFilter === 'aptitude'
                    ? 'bg-[#8B5CF6] text-white shadow-xs'
                    : 'bg-white/[0.03] text-zinc-400 hover:text-white'
                }`}
              >
                Apt ({aptitudeQuestions.length})
              </button>
              <button
                type="button"
                onClick={() => setSidebarFilter('cs_mcq')}
                className={`py-1 text-[10px] font-bold rounded-md transition text-center ${
                  sidebarFilter === 'cs_mcq'
                    ? 'bg-[#8B5CF6] text-white shadow-xs'
                    : 'bg-white/[0.03] text-zinc-400 hover:text-white'
                }`}
              >
                CS ({csQuestions.length})
              </button>
            </div>
          </div>

          {/* Question List Items */}
          <div className="space-y-1.5 overflow-y-auto pr-1 flex-1 min-h-[300px] max-h-[520px]">
            {visibleSidebarQuestions.map((q) => {
              const isCurrent =
                q.section === activeSection && q.sectionIndex === currentQuestionIndex;
              const isAnswered =
                answers[q.id] !== undefined && answers[q.id].trim() !== '';

              return (
                <button
                  key={q.id}
                  type="button"
                  onClick={() => selectQuestion(q)}
                  className={`w-full text-left p-2.5 rounded-xl border transition-all flex items-center justify-between gap-2.5 ${
                    isCurrent
                      ? 'border-indigo-500 bg-white/[0.06] text-white shadow-md ring-1 ring-[#8B5CF6]/50'
                      : isAnswered
                      ? 'border-emerald-500/30 bg-[#122220] hover:bg-[#142826] text-zinc-200'
                      : 'border-white/[0.08] bg-white/[0.03] hover:bg-[#192237] hover:border-slate-500 text-zinc-300'
                  }`}
                >
                  <div className="flex items-center gap-2.5 min-w-0 flex-1">
                    {/* Status Badge */}
                    <div className="shrink-0">
                      {isAnswered ? (
                        <div className="h-6 w-6 rounded-full bg-emerald-500/20 border border-emerald-500/40 text-emerald-400 flex items-center justify-center">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                        </div>
                      ) : isCurrent ? (
                        <div className="h-6 w-6 rounded-full bg-[#8B5CF6] text-white flex items-center justify-center text-xs font-black ring-2 ring-indigo-400/50">
                          {q.globalIndex + 1}
                        </div>
                      ) : (
                        <div className="h-6 w-6 rounded-full bg-[#0d121e] border border-white/[0.08] text-zinc-400 flex items-center justify-center text-[11px] font-bold">
                          {q.globalIndex + 1}
                        </div>
                      )}
                    </div>

                    {/* Question summary */}
                    <div className="min-w-0 flex-1">
                      <div className="truncate text-xs font-bold leading-tight text-white">
                        {q.title}
                      </div>
                      <div className="flex items-center gap-1.5 mt-0.5">
                        <span className="text-[10px] text-zinc-400 truncate">
                          {q.sectionLabel} • {q.topic}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Difficulty Tag */}
                  <span
                    className={`text-[9px] font-bold px-1.5 py-0.5 rounded uppercase tracking-wider shrink-0 border ${
                      q.difficulty === 'Hard'
                        ? 'bg-rose-950/60 text-rose-300 border-rose-800'
                        : q.difficulty === 'Medium'
                        ? 'bg-amber-950/60 text-amber-300 border-amber-800'
                        : 'bg-emerald-950/60 text-emerald-300 border-emerald-800'
                    }`}
                  >
                    {q.difficulty}
                  </span>
                </button>
              );
            })}
          </div>

          {/* Status Legend */}
          <div className="pt-2 border-t border-white/[0.06] flex items-center justify-between text-[10px] text-zinc-400 shrink-0">
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-emerald-400" /> Solved
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-[#8B5CF6]" /> Current
            </span>
            <span className="flex items-center gap-1">
              <span className="h-2 w-2 rounded-full bg-slate-500" /> Unattempted
            </span>
          </div>
        </aside>

        {/* RIGHT COLUMN: Active Problem Workspace */}
        <div className="w-full min-w-0 space-y-4">
          {currentQuestion && (
        <section className="space-y-4">
          {/* SECTION 1: CODING WORKSPACE */}
          {currentQuestion.section === 'coding' && (
            <div className="space-y-4">
              <div className="grid gap-5 xl:grid-cols-[1fr_1.1fr]">
              {/* Problem Description Pane */}
              <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 space-y-4 max-h-[680px] overflow-y-auto">
                <div className="flex items-center justify-between gap-2 border-b border-white/[0.06] pb-3">
                  <div className="space-y-1">
                    <span className="text-[11px] font-bold text-[#A78BFA] uppercase tracking-wider">
                      Coding Problem {currentQuestionIndex + 1}
                    </span>
                    <h2 className="text-xl font-black text-white">
                      {currentQuestion.title}
                    </h2>
                  </div>
                  <span
                    className={`px-2.5 py-1 rounded-md text-xs font-bold border ${
                      currentQuestion.difficulty === 'Hard'
                        ? 'bg-rose-950/60 text-rose-300 border-rose-800'
                        : currentQuestion.difficulty === 'Medium'
                        ? 'bg-amber-950/60 text-amber-300 border-amber-800'
                        : 'bg-emerald-950/60 text-emerald-300 border-emerald-800'
                    }`}
                  >
                    {currentQuestion.difficulty}
                  </span>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {(currentQuestion as CodingQuestionItem).topics?.map((t, ti) => (
                    <span
                      key={ti}
                      className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-white/[0.05] text-[#C4B5FD] border border-indigo-500/20"
                    >
                      {t}
                    </span>
                  ))}
                </div>

                <div className="text-xs leading-relaxed text-zinc-200 whitespace-pre-line">
                  {(currentQuestion as CodingQuestionItem).description}
                </div>

                {/* Constraints */}
                {(currentQuestion as CodingQuestionItem).constraints?.length > 0 && (
                  <div className="space-y-1.5 pt-2">
                    <h3 className="text-xs font-bold text-white uppercase tracking-wider">
                      Constraints
                    </h3>
                    <ul className="text-xs font-mono space-y-1 text-zinc-400">
                      {(currentQuestion as CodingQuestionItem).constraints.map((c, ci) => (
                        <li key={ci} className="flex items-start gap-1.5">
                          <span className="text-[#A78BFA]">•</span>
                          <span>{c}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Sample Visible Test Cases */}
                <div className="space-y-2 pt-2">
                  <h3 className="text-xs font-bold text-white uppercase tracking-wider">
                    Visible Sample Test Cases
                  </h3>
                  {(currentQuestion as CodingQuestionItem).visible_test_cases?.map((tc, tci) => (
                    <div
                      key={tci}
                      className="rounded-lg bg-white/[0.03] p-3 text-xs font-mono border border-white/[0.08] space-y-1"
                    >
                      <div className="text-slate-500 text-[10px] font-bold">Sample Case {tci + 1}</div>
                      <div>
                        <span className="text-zinc-400">Input:</span>{' '}
                        <span className="text-[#C4B5FD]">{tc.input}</span>
                      </div>
                      <div>
                        <span className="text-zinc-400">Expected:</span>{' '}
                        <span className="text-emerald-400">{tc.expected_output}</span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Code Editor & Test Runner Pane */}
              <div className="space-y-4">
                <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-4 space-y-3">
                  {/* Editor Header: Language selector & Actions */}
                  <div className="flex items-center justify-between border-b border-white/[0.06] pb-2">
                    <div className="flex items-center gap-2">
                      <FileCode className="h-4 w-4 text-[#A78BFA]" />
                      <select
                        value={codingLanguages[currentQuestion.id] || 'python'}
                        onChange={(e) => {
                          const newLang = e.target.value;
                          setCodingLanguages({ ...codingLanguages, [currentQuestion.id]: newLang });
                        }}
                        className="py-1 px-2.5 text-xs font-bold rounded-lg border border-white/[0.08] bg-white/[0.03] text-white focus:outline-none focus:border-[#8B5CF6]"
                      >
                        <option value="python" className="bg-[#0E1015]">Python 3</option>
                        <option value="javascript" className="bg-[#0E1015]">JavaScript (Node.js)</option>
                        <option value="java" className="bg-[#0E1015]">Java (OpenJDK)</option>
                        <option value="cpp" className="bg-[#0E1015]">C++ (GCC 17)</option>
                        <option value="c" className="bg-[#0E1015]">C (GCC)</option>
                      </select>
                    </div>

                    <button
                      onClick={() => {
                        setAnswers({ ...answers, [currentQuestion.id]: '' });
                      }}
                      className="text-xs text-zinc-400 hover:text-white flex items-center gap-1 transition"
                      title="Clear editor code"
                    >
                      <RotateCcw className="h-3 w-3" />
                      <span>Clear Code</span>
                    </button>
                  </div>

                  {/* Monaco / Code Textarea */}
                  <div className="relative">
                    <textarea
                      rows={17}
                      value={answers[currentQuestion.id] || ''}
                      onChange={(e) =>
                        setAnswers({ ...answers, [currentQuestion.id]: e.target.value })
                      }
                      onKeyDown={handleEditorKeyDown}
                      placeholder="# Write your solution here...&#10;# Read input from stdin and print results to stdout"
                      spellCheck={false}
                      className="w-full rounded-xl border border-white/[0.08] bg-[#0b0e15] text-slate-100 p-4 font-mono text-xs leading-relaxed focus:outline-none focus:border-[#8B5CF6] focus:ring-1 focus:ring-[#8B5CF6] resize-y shadow-inner"
                    />
                  </div>

                  {/* Editor Footer Action Bar */}
                  <div className="flex items-center justify-between pt-1">
                    <div className="text-[11px] text-zinc-400">
                      Standard Input (stdin) is fed directly to your solution.
                    </div>

                    <button
                      onClick={handleRunCode}
                      disabled={runningCode}
                      className="text-xs py-2 px-4 rounded-lg shadow-sm font-bold bg-zinc-100 hover:bg-white text-[#08090C] inline-flex items-center gap-1.5 disabled:opacity-50 transition"
                    >
                      <Play className="h-3.5 w-3.5" />
                      <span>{runningCode ? 'Executing Sandbox...' : 'Run Code'}</span>
                    </button>
                  </div>
                </div>

                {/* Test Runner Results Console */}
                {runResult && (
                  <div className="rounded-xl border border-white/[0.08] bg-[#0a0f1d] p-4 space-y-3 text-white">
                    <div className="flex items-center justify-between border-b border-slate-800 pb-2">
                      <div className="flex items-center gap-2">
                        <Terminal className="h-4 w-4 text-emerald-400" />
                        <span className="text-xs font-bold uppercase tracking-wider text-zinc-300">
                          Sandbox Test Results
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <span
                          className={`text-xs font-bold px-2.5 py-0.5 rounded-full ${
                            runResult.status === 'Accepted'
                              ? 'bg-emerald-950 text-emerald-300 border border-emerald-800'
                              : 'bg-rose-950 text-rose-300 border border-rose-800'
                          }`}
                        >
                          {runResult.status} ({runResult.test_cases_passed} / {runResult.total_test_cases} Passed)
                        </span>
                        <span className="text-[11px] font-mono text-zinc-400">
                          ⏱ {runResult.execution_time_ms}ms
                        </span>
                      </div>
                    </div>

                    <div className="space-y-2">
                      {runResult.details?.map((tc) => (
                        <div
                          key={tc.test_case_index}
                          className={`rounded-lg p-2.5 text-xs font-mono border ${
                            tc.passed
                              ? 'bg-emerald-950/20 border-emerald-800/40 text-emerald-200'
                              : 'bg-rose-950/20 border-rose-800/40 text-rose-200'
                          }`}
                        >
                          <div className="flex items-center justify-between mb-1">
                            <span className="font-bold">Test Case {tc.test_case_index}</span>
                            <span>{tc.passed ? '✓ Passed' : '✗ Failed'} ({tc.time_ms}ms)</span>
                          </div>
                          <div>Input: <span className="text-zinc-300">{tc.input}</span></div>
                          <div>Expected: <span className="text-emerald-400">{tc.expected}</span></div>
                          <div>Actual: <span className={tc.passed ? 'text-emerald-400' : 'text-rose-400'}>{tc.actual}</span></div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>

            {/* Bottom Question Navigation for Coding */}
            <div className="flex items-center justify-between p-4 rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl">
              <button
                type="button"
                disabled={currentUnifiedIndex <= 0}
                onClick={handlePrevQuestion}
                className="secondary-btn text-xs py-2 px-4 border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.04] disabled:opacity-40"
              >
                ← Previous Question
              </button>
              <div className="text-xs text-zinc-400 font-semibold">
                Question {currentUnifiedIndex + 1} of {totalQuestionsCount}
              </div>
              <button
                type="button"
                disabled={currentUnifiedIndex >= allQuestions.length - 1}
                onClick={handleNextQuestion}
                className="py-2 px-5 rounded-lg bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold disabled:opacity-40 transition"
              >
                Next Question →
              </button>
            </div>
          </div>
          )}

          {/* SECTION 2 & 3: APTITUDE & CS MCQ CARDS */}
          {currentQuestion.section !== 'coding' && (
            <div className="rounded-2xl border border-white/[0.06] bg-white/[0.02] backdrop-blur-xl p-6 sm:p-8 space-y-6 w-full min-w-0">
              <div className="flex items-center justify-between border-b border-white/[0.06] pb-3">
                <div className="space-y-1">
                  <span className="text-[11px] font-bold text-[#A78BFA] uppercase tracking-wider">
                    {activeSection === 'aptitude' ? 'Section 2: Quantitative & Reasoning' : 'Section 3: Core CS Fundamentals'}
                  </span>
                  <h2 className="text-sm font-semibold text-zinc-400">
                    Topic: {(currentQuestion as MCQQuestionItem).topic}
                  </h2>
                </div>
                <span className="px-2.5 py-0.5 rounded text-xs font-bold bg-white/[0.05] text-[#C4B5FD] border border-indigo-500/20">
                  {currentQuestion.difficulty}
                </span>
              </div>

              {/* Question Text */}
              <div className="text-sm sm:text-base font-bold text-white leading-relaxed whitespace-pre-line">
                {(currentQuestion as MCQQuestionItem).question}
              </div>

              {/* Radio Options */}
              <div className="space-y-3 pt-2">
                {(currentQuestion as MCQQuestionItem).options?.map((opt, optIdx) => {
                  const isSelected = answers[currentQuestion.id] === String(optIdx);
                  const optionLetters = ['A', 'B', 'C', 'D', 'E'];

                  return (
                    <button
                      key={optIdx}
                      type="button"
                      onClick={() =>
                        setAnswers({ ...answers, [currentQuestion.id]: String(optIdx) })
                      }
                      className={`w-full text-left p-4 rounded-xl border transition-all flex items-start gap-3.5 ${
                        isSelected
                          ? 'border-indigo-500 bg-white/[0.06] text-white shadow-sm ring-1 ring-[#8B5CF6]/40'
                          : 'border-white/[0.08] bg-white/[0.03] hover:border-[#8B5CF6]/30 hover:bg-white/[0.04] text-zinc-300'
                      }`}
                    >
                      <span
                        className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-xs font-bold ${
                          isSelected
                            ? 'bg-[#8B5CF6] text-white'
                            : 'bg-white/[0.05] text-[#C4B5FD] border border-indigo-500/20'
                        }`}
                      >
                        {optionLetters[optIdx] || optIdx + 1}
                      </span>
                      <span className="text-xs sm:text-sm text-zinc-200 leading-relaxed">
                        {opt}
                      </span>
                    </button>
                  );
                })}
              </div>

              {/* Navigation Between Questions */}
              <div className="flex items-center justify-between pt-4 border-t border-white/[0.06]">
                <button
                  type="button"
                  disabled={currentUnifiedIndex <= 0}
                  onClick={handlePrevQuestion}
                  className="secondary-btn text-xs py-2 px-4 border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.04] disabled:opacity-40"
                >
                  ← Previous Question
                </button>

                <div className="text-xs text-zinc-400 font-semibold">
                  Question {currentUnifiedIndex + 1} of {totalQuestionsCount}
                </div>

                <button
                  type="button"
                  disabled={currentUnifiedIndex >= allQuestions.length - 1}
                  onClick={handleNextQuestion}
                  className="py-2 px-5 rounded-lg bg-zinc-100 hover:bg-white text-[#08090C] text-xs font-bold disabled:opacity-40 transition"
                >
                  Next Question →
                </button>
              </div>
            </div>
          )}
        </section>
      )}
    </div>
  </div>

      {/* Submit Confirmation Modal */}
      {isConfirmModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/70 backdrop-blur-sm">
          <div className="w-full max-w-md bg-white/[0.02] backdrop-blur-xl rounded-2xl border border-white/[0.06] p-6 shadow-2xl space-y-4">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2">
                <AlertCircle className="h-5 w-5 text-[#A78BFA]" />
                <h3 className="font-extrabold text-base text-white">
                  Confirm Assessment Submission
                </h3>
              </div>
              <button onClick={() => setIsConfirmModalOpen(false)}>
                <X className="h-4 w-4 text-zinc-400 hover:text-white" />
              </button>
            </div>

            <p className="text-xs text-zinc-400 leading-relaxed">
              You are about to submit your assessment. Once submitted, your solutions will be evaluated
              against Judge0 hidden test cases and deterministic aptitude answer keys.
            </p>

            <div className="rounded-xl bg-white/[0.03] border border-white/[0.08] p-3 text-xs space-y-1 font-mono text-zinc-300">
              <div>Total Questions: <b>{totalQuestionsCount}</b></div>
              <div>Answered: <b className="text-emerald-400">{answeredQuestionsCount}</b></div>
              <div>Unanswered: <b className="text-amber-400">{totalQuestionsCount - answeredQuestionsCount}</b></div>
              <div>Time Left: <b>{formattedTimer}</b></div>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setIsConfirmModalOpen(false)}
                className="secondary-btn text-xs py-2 px-4 border-white/[0.08] bg-white/[0.03] text-zinc-300 hover:bg-white/[0.04]"
              >
                Continue Assessment
              </button>
              <button
                type="button"
                onClick={handleSubmitAssessment}
                disabled={submitting}
                className="text-xs py-2 px-4 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-bold transition shadow-md shadow-emerald-600/20"
              >
                {submitting ? 'Evaluating Test Cases...' : 'Submit Now'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
