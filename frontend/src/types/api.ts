export interface User {
  id: string;
  name: string;
  email: string;
  graduation_year: number;
  branch: string;
}

export interface CandidateProfile {
  target_company?: string | null;
  overall_mastery: number;
  accuracy: number;
  average_time: number;
  questions_attempted: number;
  questions_solved: number;
  current_streak: number;
  resume_filename?: string | null;
  resume_signed_url?: string | null;
  parsed_skills?: string[];
  parsed_projects?: any[];
  parsed_education?: any[];
}

export interface SkillRow {
  topic: string;
  topic_id?: string;
  mastery_probability: number;
  raw_mastery_probability?: number;
  bkt_mastery?: number;
  proficiency?: number;
  alpha_u?: number;
  effective_mastery?: number;
  prerequisite_adjusted_mastery?: number;
  elapsed_days_since_update?: number;
  attempts: number;
  correct?: number;
  incorrect?: number;
}

export interface HiringRound {
  round_number?: number;
  round_name: string;
  round_type?: string;
  difficulty?: string;
  topics?: string[];
  what_is_asked?: string;
  questions?: string[];
  tips?: string;
}

export interface Company {
  id?: string;
  company_id: string;
  name: string;
  logo: string;
  description: string;
  tier?: string;
  role?: string;
  total_rounds?: number;
  hiring_stages?: HiringRound[];
  total_questions?: number;
  unique_questions?: number;
}

export interface Question {
  id?: string;
  question_id: string;
  question_key: string;
  title: string;
  leetcode_url: string;
  difficulty: string;
  topics: string[];
  frequency_percent: number;
  acceptance_rate_percent: number;
  companies: string[];
  status?: string;
}

export interface Recommendation {
  _id: string;
  id?: string;
  question_id: string;
  question_key?: string;
  title: string;
  leetcode_url?: string | null;
  topic: string;
  topic_id?: string;
  difficulty: string;
  company: string;
  companies?: string[];
  company_relevance: number;
  score: number;
  score_breakdown?: {
    company_relevance?: number;
    skill_gap?: number;
    difficulty_suitability?: number;
    frequency?: number;
    recency?: number;
    novelty?: number;
  };
  estimated_minutes?: number;
  ablation_mode?: string;
  p_solve?: number | null;
  gain_pred?: number | null;
  propensity?: number | null;
  is_exploration?: boolean;
  model_version?: string | null;
  policy?: string;
  reason: string;
  reasons?: string[];
  status: string;
}

export interface PersonalizationSummary {
  count: number;
  requires_diagnostic?: boolean;
  policy?: string;
  model_version?: string | null;
  exploration_count?: number;
  fallback?: string | null;
  target_company: string;
  total_estimated_minutes: number;
  daily_budget_minutes: number;
  budget_utilization_percent: number;
  is_cold_start: boolean;
  elo_rating: number;
  recommended_difficulty: string;
  diversity_score: number;
  unique_topics_count: number;
  company_topic_coverage_percent: number;
  weak_topics: Array<{
    topic_id: string;
    topic: string;
    prerequisite_adjusted_mastery: number;
    raw_mastery_probability: number;
  }>;
  forgotten_topics: Array<{
    topic_id: string;
    topic: string;
    raw_mastery_probability: number;
    effective_mastery: number;
    elapsed_days: number;
  }>;
  company_topic_weights: Record<string, number>;
}

export interface TopicSuggestionQuestion {
  question_id: string;
  question_key?: string;
  title: string;
  topic: string;
  topic_id?: string;
  category?: string;
  difficulty: string;
  company: string;
  question_type?: 'coding' | 'mcq' | string;
  has_executable_tests?: boolean;
  leetcode_url?: string | null;
  estimated_minutes?: number;
  score: number;
  reasons?: string[];
  reason: string;
}

export interface TopicSuggestionGroup {
  topic_id: string;
  topic_name: string;
  category: 'DSA' | 'CS Fundamentals' | 'Languages' | string;
  proficiency: number;
  raw_mastery: number;
  attempts: number;
  mistake_count: number;
  company_weight: number;
  priority_score: number;
  status_label: string;
  questions: TopicSuggestionQuestion[];
}

export interface PersonalizationBundle {
  requires_diagnostic?: boolean;
  questions: Recommendation[];
  topic_wise_suggestions?: TopicSuggestionGroup[];
  plan_weights: Record<string, number>;
  mock_blueprint: Record<string, any>;
  reasons: string[];
  summary: PersonalizationSummary;
  ablation: {
    mode: string;
    description: string;
    mmr_enabled: boolean;
  };
}

export interface TopicContribution {
  topic: string;
  topic_id: string;
  weight: number;
  mastery: number;
  contribution_points: number;
  status: 'strong' | 'weak' | 'stalled' | 'developing' | string;
}

export interface TopicAllocation extends TopicContribution {
  allocated_hours: number;
  allocated_minutes: number;
  borrowed_delta_hours: number;
  allocation_share_percent: number;
  stalled_boosted: boolean;
}

export interface RoadmapItem {
  item_id: string;
  type: 'coding_problem' | 'mcq_quiz' | 'mock_oa' | 'mock_interview' | string;
  question_id?: string;
  title: string;
  topic: string;
  difficulty?: string;
  estimated_minutes: number;
  has_executable_tests?: boolean;
  mcq_ids?: string[];
  aptitude_count?: number;
  company_id?: string;
  round_number?: number;
  completed: boolean;
  score_pct?: number;
  last_verdict?: string;
}

export interface RoadmapDay {
  task_id: string;
  day: string;
  stage: string;
  topic: string;
  activity: string;
  estimated_minutes: number;
  items?: RoadmapItem[];
  completed: boolean;
}

export interface RoadmapWeek {
  week_number: number;
  theme: string;
  primary_stage: string;
  total_minutes: number;
  stage_minutes: Record<string, number>;
  days: RoadmapDay[];
}

export interface PreparationPlan {
  requires_diagnostic?: boolean;
  message?: string;
  id: string;
  company_id: string;
  company_name: string;
  version: number;
  is_current: boolean;
  previous_version_id?: string | null;
  trigger_reason: string;
  weekly_study_hours: number;
  plan_weeks: number;
  readiness_score: number;
  readiness_breakdown: {
    readiness_score: number;
    contributions: TopicContribution[];
    strong_topics: string[];
    weak_topics: string[];
    stalled_topics: string[];
    disclaimer: string;
  };
  topic_allocations: TopicAllocation[];
  weekly_roadmap: RoadmapWeek[];
  completed_tasks: string[];
  change_reasons: Array<{
    category: string;
    topic?: string | null;
    delta: number;
    summary: string;
  }>;
  diff_summary: {
    previous_version?: number | null;
    readiness_delta?: number;
    budget_delta_hours?: number;
    allocation_deltas?: Array<{
      topic: string;
      previous_hours: number;
      current_hours: number;
      delta_hours: number;
      status: string;
    }>;
    new_weaknesses?: string[];
    resolved_weaknesses?: string[];
  };
  created_at: string;
}
