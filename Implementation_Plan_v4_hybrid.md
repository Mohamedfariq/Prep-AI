# Personalized Placement Preparation and Realistic Interview Simulation System
## Module-wise Tech Stack and Implementation Guide (v4, hybrid)

**Global stack:** React + Vite + TypeScript + Tailwind + Monaco | FastAPI + SQLAlchemy + Alembic | PostgreSQL + pgvector | Redis + RQ | MLflow (experiment tracking) | Judge0 CE | Ollama (Qwen2.5-3B) + API fallback | bge-small embeddings + MiniLM cross-encoder | faster-whisper | Scrapy + Playwright (collection) | Docker Compose, Vercel, GitHub Actions.

Every module lists the **options considered**, the **pick**, and a table of **Requirement | Tech stack | Implementation**.

---

## Module 1: Candidate Profile

**Options:** Resume parsing: regex / spaCy NER / pdfplumber + LLM / commercial parser. Skill entry: free text / taxonomy selector.
**Pick:** pdfplumber + local LLM (JSON schema); taxonomy-linked selector; Postgres tables + JSONB.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Skills, languages, DSA, CS fundamentals | Postgres, React multi-select | `candidate_profiles` + `skill_profiles` keyed to a fixed topic taxonomy (`taxonomy.yaml`, about 40 topics). Self-rating seeds the prior. |
| Projects, resume info | pdfplumber, Qwen2.5-3B, Pydantic, private object storage | Optional PDF upload. pdfplumber extracts text; the LLM returns `{skills, projects, education}`; Pydantic validates; the user reviews and edits before saving. |
| Previous performance, prep history | SQL views | Read from `performance_history`, `oa_attempts`, `technical_interviews`. Nothing is stored twice. |
| Target companies | Postgres (many-to-many) | Link to `companies`; one marked primary. |
| Initial proficiency | Python, React quiz | A 15-question diagnostic sets the starting BKT prior `P(L0)` and proficiency `prof_t` per topic (blend with self-rating, 70/30). It is the cold-start prior until enough attempt logs exist. |
| Resume privacy | Signed URLs, FastAPI | Delete endpoint; PII stripped before any external API call. |

---

## Module 2: Company Hiring Intelligence

**Options:** Storage: JSONB profile / normalized tables. Aggregation: live queries / materialized views + nightly job.
**Pick:** Postgres materialized views + RQ nightly job; Bayesian shrinkage; admin review queue.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Hiring stages, OA structure, GD, interview patterns | Postgres JSONB, admin UI | `companies.hiring_stages`, hand-curated for 3 to 5 companies, edited by admin. |
| Frequent topics, CS fundamentals, project/behavioral patterns | SQL, pandas | Aggregate `questions` by topic: `freq(t) = (n_t + α·p0(t)) / (N + α)`, α about 10, `p0` = static prior. |
| Difficulty, round importance | SQL | Mean difficulty per round; round importance set manually, later tuned from outcomes. |
| Recent trends | SQL, NumPy | Recency-weighted counts `w = 2^(−age/h)`, h = 180 days. Trend = slope over the last 3 windows. |
| Static + dynamic combination | Python aggregation job | Static data = prior; experiences = weighted evidence (Module 3). Profile changes only via the aggregation job. |
| Unreliable data control | Python, RQ | Report weight `w_i = s_src · τ_user · 2^(−age/h) · q_i`; pending quarantine; shrinkage; review queue. |
| Explainability | React | Every insight shows report count, confidence and last-seen date. |

---

## Module 3: Real-Time Interview Experience Collection

**Options:** Extraction: rules only / LLM only / hybrid. Classifier: zero-shot / TF-IDF + LR / embedding + LightGBM.
**Pick:** Hybrid (rules + embedding match, then LLM fallback); embedding + logistic regression once about 300 labels exist; RQ workers.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Submission form | React, Pydantic, Redis rate limit | Company/role autocomplete, year, stage, rounds, difficulty, outcome, free text. Size limits and rate limit. |
| Cleaning and segmentation | Python, regex, langdetect | PII strip, spam filter, split into question segments. |
| Matching to known questions | bge-small, pgvector | Similarity ≥ 0.85 links to an existing question (no LLM). |
| Extraction of unmatched segments | Qwen2.5-3B, Pydantic | One LLM call returns `{topic, concept, difficulty, round, follow_ups}` from a closed topic list; validate, retry once. Example ("longest substring… sliding window") yields Strings / Sliding Window / Medium / Technical / follow-up "justify algorithm choice". |
| Dedupe | hashlib, pgvector | Exact hash, then embedding similarity ≥ 0.9 merges and raises the report count. |
| Trust | Postgres, Python | `τ_user` from account age, verified outcome and past flags. New reports stay `pending`. |
| Profile update | RQ | Approval triggers an incremental recompute for that company only. |

---

## Module 4: Realistic OA Simulation

**Options:** Execution: Judge0 CE / Piston / custom Docker / gVisor. Timer: client-only / server-authoritative. Aptitude: LLM-generated / templated / curated.
**Pick:** Self-hosted Judge0 CE; server-authoritative timer; templated and curated aptitude; Monaco; Recharts.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Dynamic assessment | FastAPI, Postgres | Blueprint from the company profile, e.g. `{coding: 2, aptitude: 15, CS_MCQ: 10, time: 90}`. |
| Question selection | Python scoring, MMR | `score(q) = α·weakness + β·freq·Conf + γ·difficultyMatch − δ·recentlySeen`; top-n per section with MMR. |
| Sections | Judge0, Python templates, curated bank | Coding (Judge0); aptitude/reasoning (templated with parametrized numbers, so answer keys are always correct); CS MCQ (curated); debugging (buggy code with hidden tests). |
| Timer | FastAPI, WebSocket/polling | Server stores `start_ts` and `deadline`; client displays; late submissions rejected. |
| Auto-evaluation, test cases, partial scoring | Judge0 batch API | Visible and hidden cases; `partial = Σ weight_i · pass_i`. |
| Metrics (time, attempts, accuracy, topic, difficulty) | SQL on `oa_question_results` | Computed in SQL, never by the LLM. |
| Report | Recharts, Qwen2.5-3B | Dashboard plus one LLM paragraph summarizing the metrics. |
| Integrity | JS event listeners | Log tab switches and paste events (log only, no auto-fail). |
| Downstream | Postgres | Results are written to `performance_history` and to `attempt_events` (item, verdict, time, error tags, hint level) for the recommender. |

---

## Module 5: Group Discussion Simulation

**Options:** STT: Whisper / faster-whisper / Vosk / cloud STT / Web Speech API. Evaluation: LLM-only / separate trained models / hybrid.
**Pick:** faster-whisper `small` int8 on CPU; hybrid deterministic metrics + rubric LLM; turn-based flow.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Topic generation | Curated topic bank, Qwen2.5-3B | Topics by category; the LLM only rephrases or varies. |
| Preparation time | FastAPI timer, React | 2 to 3 minutes with a notes box. |
| Multiple participants | Qwen2.5-3B (JSON output) | One call per round returns all 2 to 3 personas' turns as a JSON array (distinct stances, short turns). |
| Candidate response | MediaRecorder, faster-whisper | Record or type; transcribe with timestamps. |
| Filler words, pace, talk share, turn length | Python (regex, timestamps) | Deterministic from transcript and timing. |
| Repetition, relevance | bge-small embeddings | Similarity between the candidate's own turns and to the topic/previous turn. |
| Reasoning, evidence, counter-arguments, leadership, listening, clarity | Qwen2.5-3B (rubric prompt) | Scores 1 to 5 per dimension with an evidence quote. |
| Confidence | Python | Proxy from pace, hesitation and filler rate, labeled as a proxy in the UI. |

---

## Module 6: Technical Interview Simulation

**Options:** Orchestration: LangGraph / LangChain agents / custom state machine. Evaluation: LLM-only / embedding coverage / tiered. Interaction: text-only / turn-based STT + TTS / real-time voice streaming. Streaming: polling / SSE / WebSocket.
**Pick:** Custom state machine; tiered evaluator; turn-based voice (`MediaRecorder` + `faster-whisper small` int8 STT + Browser Web Speech API TTS, with text fallback); SSE.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Adaptive flow | Python enum + transition table | See Module 17; driven by evaluation score and missing concepts. |
| Voice input (STT) | React `MediaRecorder`, `faster-whisper` (`small`, int8, CPU) | Turn-based push-to-talk/record (or type fallback); transcribe audio via `stt_client` with word/segment timestamps before evaluation. |
| Interviewer voice (TTS) | Browser Web Speech API (`SpeechSynthesis`), React | Speak streamed interviewer questions and follow-ups aloud on the client (zero server CPU/cost), with live captions and mute toggle. |
| Delivery metrics | Python (regex, timestamps) | Deterministic WPM pace, pause/hesitation count, and filler rate from transcript/timestamps (labeled as delivery proxy, separate from technical score). |
| Evaluation, tier 1 | bge-small, NumPy | Each question stores `key_points[]`; embed transcribed answer sentences; cosine coverage per key point plus keyword checks. |
| Evaluation, tier 2 | Qwen2.5-3B via Ollama, Pydantic | Only when coverage is 0.4 to 0.7: input question + key points + answer; output `{covered, missing, incorrect_claims, score}`. |
| Follow-ups | Postgres JSONB follow-up trees | Keyed by the missing concept (BFS → why BFS for shortest path → weighted edges → Dijkstra). LLM only if no node matches. |
| Dynamic control | Python rules | Difficulty ±1 level, topic, depth cap 3, question count, time left. |
| Coding question | Judge0, Qwen2.5-3B | Judge0 for correctness + optional voice explanation of approach; one LLM call for complexity and style feedback. |
| Final report | SQL, API LLM | Aggregated topic + delivery metrics plus one feedback call. |

---

## Module 7: Low-Token Adaptive Interview Engine

**Pick:** Structured state instead of transcript, JSON-only prompts, small local model, Redis caching, retrieval before generation.

| Technique | Tech stack | Implementation |
|---|---|---|
| Avoid full history | Redis/Postgres session state | State JSON: asked questions, topic scores, missing concepts, depth, time left, one-line summary of the last exchange (about 200 to 400 tokens). |
| Structured prompts, JSON responses | Pydantic | Fixed schema, validation, one retry, short outputs. |
| Smaller and local models | Ollama, Qwen2.5-3B | Local model for most calls; API model only for the final report and disputed evaluations. |
| RAG and question banks | pgvector, SQL | Next question chosen by SQL + vector retrieval, no LLM. |
| Pre-generated follow-ups | Postgres JSONB | About 150 to 200 questions with trees, drafted offline by an LLM and human-reviewed. |
| Embeddings and similarity | bge-small | Tier 1 evaluation and duplicate-answer detection. |
| Rule-based transitions | Python | Thresholds on score (≥0.75, 0.4 to 0.75, <0.4). |
| Caching | Redis | Key `(question_id, hash(normalized_answer))`; prefix caching for the static system prompt. |
| Summarization and compression | Qwen2.5-1.5B | One-line rolling summary per turn; drop raw text after evaluation. |
| Measurement | Prometheus/logging or a `llm_calls` table | Log tokens and calls per interview; compare with an LLM-every-turn baseline. |

---

## Module 8: Personalized Performance Analysis (hybrid: BKT + feature-based ML)

**Options:** Rule-based / weighted score / decayed-statistics features / BKT / IRT / deep knowledge tracing (DKT, SAKT) / LightGBM success model / hybrid.
**Pick:** **Hybrid.** Custom BKT per topic (interpretable mastery, works from the first attempts) **plus** decayed-statistics features and a calibrated LightGBM `p_solve` model. BKT mastery is also fed to the ranker as a feature and kept as a baseline for ablations. Elo-style difficulty calibration; k-means mistake clusters.

**How the two layers work together:**
- Layer 1 (BKT): per-topic `P(L)` updated after every attempt. Gives immediate, explainable mastery with few data points.
- Layer 2 (ML): `p_solve` per (user, item) from features that BKT ignores (time, verdict mix, interview coverage, error clusters, trends).
- **Topic proficiency `prof_t`** (used by the planner, readiness score and dashboard): `prof_t = (1 − α_u) · BKT mastery + α_u · mean calibrated p_solve over a fixed reference set of company-relevant items`, where `α_u = min(1, n_attempts_topic / 20)`. New users rely on BKT; users with enough logs shift toward the ML estimate.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Event logging | Postgres, FastAPI | Every OA, interview and recommended-item action writes `attempt_events` (item, verdict, score, time, expected time, submissions, error tags, hint level, source). |
| BKT mastery | Custom Python BKT (about 60 lines) | Update `P(L)` per outcome: correct → `P(L)(1−slip) / [P(L)(1−slip) + (1−P(L))·guess]`; wrong → `P(L)·slip / [P(L)·slip + (1−P(L))(1−guess)]`; then add `(1−P(L\|obs))·P(T)`. Weight by partial score and difficulty. Parameters start at defaults and are tuned on logs. |
| Feature builder | Python, SQL | One function `build_features(user, item, as_of)` for training and serving. Uses only events before `as_of` (no leakage). Features: BKT mastery, decayed per-topic success (half-life 14 days), trend (last 5 vs previous 5), days since last attempt, time ratio, verdict mix, interview coverage and missing-concept counts, error-cluster counts. |
| `p_solve` model | LightGBM, isotonic/Platt calibration | Predicts whether the user solves the item within the time limit. Split by user and by time; report AUC, log-loss and a reliability curve. |
| Topic proficiency `prof_t` | Python | Blend defined above. Stored in `skill_profiles.proficiency` (BKT value also stored in `skill_profiles.bkt_mastery`). |
| Strong and weak topics | SQL | Weak if `prof_t` < 0.5 after at least 3 attempts. |
| Knowledge gaps | SQL on interview evaluations | Count concepts in `missing[]`. |
| Repeated mistakes | Judge0 verdicts, error tags, k-means | Cluster error feature vectors; flag clusters with at least 3 occurrences per user. |
| Time management | SQL | Compare time per question against expected time for the difficulty. |
| Communication weakness | GD/interview rubric scores | Tracked as separate dimensions. |
| Difficulty calibration | Python | Elo-style update of item difficulty from solve rates. |
| Validation | scikit-learn, pytest | Simulated-learner tests for BKT; compare BKT-only, ML-only and hybrid on next-attempt prediction (AUC, log-loss). |

---

## Module 9: Personalized Problem Recommendation (Hybrid Learning-Gain Ranker)

**Options:** Rule scoring / LightGBM ranker (LambdaRank) / two-head LightGBM (`p_solve`, `gain`) / matrix factorization / two-tower retrieval / deep sequence models / contextual bandit / LLM reranking.
**Pick:** Two-head LightGBM learning-gain ranker + MMR + time-budget fill + exploration slots, with **BKT mastery as an input feature and as the cold-start policy**. The BKT + linear score `P(q)` recommender is kept as a baseline. LambdaRank is a comparison model.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Candidate generation | SQL, pgvector | Filter: unsolved, company-relevant, difficulty within ±1 level (about 200 items). Add the top 50 by weakness-embedding similarity and items from the user's top 2 error clusters. |
| Weakness embedding | bge-small, NumPy | `w = normalize(Σ fail·e·decay − Σ solve·e·decay)` over recent attempts. |
| Success head | LightGBM classifier | Predicts `p_solve`, calibrated; BKT mastery is one of its features. |
| Gain head | LightGBM regressor | Predicts topic improvement after the item. Proxy label until enough data exists: next-attempt score in the topic minus the previous-5 mean. |
| Final score | Python | `score = W_company(topic) × max(gain, 0) × exp(−(p_solve − 0.65)² / (2 × 0.2²)) ÷ expected_minutes`. |
| **Cold-start policy (BKT)** | Python | While a user has fewer than 20 attempts in a topic, or the models are unavailable: `gain = 1 − BKT mastery`, `p_solve = sigmoid(a·(BKT mastery − difficulty))`; the same scoring, MMR and time-budget steps apply. Switch to the learned heads topic by topic as `α_u` grows (Module 8). |
| Baseline policy | Python | `P(q) = w1·Need + w2·CompanyRel + w3·Trend + w4·DiffFit + w5·Novelty − w6·Redundancy` with `Need = 1 − BKT mastery`. Used only for comparison. |
| Diversity | bge-small, MMR | MMR with λ = 0.7 on item embeddings. |
| Time budget | Python | Greedy fill by score per minute within the daily budget. |
| Exploration | Thompson sampling over topic Beta posteriors | About 10% of slots from uncertain topics. Log `is_exploration` and the propensity for every shown item. |
| Bias correction | LightGBM sample weights | Clipped inverse-propensity weights when training on logged recommendations. |
| Explanation | SHAP, Python templates | Top 2 to 3 features rendered through templates (for example "BKT mastery 35%", "3 recent wrong answers"), stored in `recommendations.reasons`. No LLM. |
| Training and registry | MLflow, Parquet snapshots | Version every model; each recommendation stores `model_version` and `policy` (`cold_start`, `ranker`, `baseline`). |
| Simulator | Python | Synthetic learners (true proficiency, learning rate with diminishing returns, forgetting, slip, guess). Compare random, weakest-topic-first, company-frequency-first, difficulty ladder, **BKT + linear score**, ranker without BKT feature, hybrid ranker. Label all results "simulation". |

---

## Module 10: Company-Specific Preparation Plan

**Options:** Fixed templates / proportional rules / optimization solver.
**Pick:** Proportional allocation with threshold rules; versioned plans.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Roadmap structure | Python, Postgres JSONB | Weeks: fundamentals, company OA prep, technical prep, mocks. Last week is always mocks (OA + GD + interview). |
| Time allocation | Python | Share per topic ∝ `W_{c,t} · (1 − prof_t)`, normalized to available hours. |
| Dynamic changes | Python rules | If proficiency stays below threshold after N attempts, multiply that topic's share by 1.3 and take the time proportionally from topics above 0.85. |
| Re-planning | RQ scheduled job | Weekly and after every mock. |
| Versioning | `preparation_plans.version` | UI shows a diff between versions. |
| Readiness score | SQL + Python | `Ready(c) = Σ_r I_r · Σ_t W_{c,t} · prof_t`. |
| UI | React, FullCalendar | Week view with a "why changed" note. |

---

## Module 11: Company-Wise Question Dataset

**Pick:** Postgres `questions` table with JSONB for follow-ups and key points; pgvector embedding column.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Schema | Postgres, SQLAlchemy | `company, role, round, text, type, topic, concept, difficulty, frequency, confidence, source, last_seen, tags, key_points, follow_up_tree, embedding`. |
| Sources | Importers (Module 19) | Public datasets, curated banks, user experiences, each tagged with `source` and a reliability prior `s_src`. |
| Confidence score | Python, SQL | `Conf(q) = (1 − e^(−λ Σ w_i)) · A(q)`, with `w_i = s_src · τ_user · 2^(−age/h)`; `A(q)` = share of reports agreeing on company, round and difficulty. |
| Recency | SQL | `last_seen` plus time-decayed frequency. |
| Ingestion | pandas, bge-small, Qwen2.5-3B | CSV/JSON importer, hash dedupe, embedding dedupe, LLM-assisted labelling with human spot checks. |

---

## Module 12: AI Architecture (hybrid)

| Layer | Responsibility | Tech stack | Implementation |
|---|---|---|---|
| Deterministic | Scoring, timers, test execution, metrics, filtering | Python, SQL, Judge0 | Plain functions with unit tests. |
| Retrieval | Questions, similar questions, experiences, follow-ups | pgvector, SQL, MiniLM cross-encoder | Filter, vector search, rerank. |
| ML | Success and gain prediction, ranking, mistake clustering, classification | Custom BKT, LightGBM (`p_solve`, `gain`), k-means (mistake clusters), scikit-learn | Trained offline, versioned in MLflow, served by nightly precompute plus on-demand rerank. |
| LLM | Dialogue, ambiguous evaluation, follow-ups, GD, feedback, extraction | Ollama Qwen2.5-3B, API fallback | A single `LLMGateway` class handling model choice, retries, JSON validation, caching, rate limiting and token logging. |

---

## Module 13: RAG Architecture

**Options:** Vector DB: FAISS / Chroma / Qdrant / pgvector. Framework: LangChain / LlamaIndex / hand-rolled.
**Pick:** pgvector (HNSW), bge-small-en-v1.5, MiniLM cross-encoder, hand-rolled pipeline.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Company and role detection | rapidfuzz, alias table, LLM fallback | Fuzzy match first. |
| Metadata filtering | SQL | `WHERE company_id, round, confidence > θ` before vector search. |
| Chunking | Python | One chunk per question or experience segment, prefixed `Company | Role | Round | Topic`. |
| Retrieval and reranking | pgvector, sentence-transformers cross-encoder | Top-20 by cosine, rerank, keep top 3 to 5. |
| Generation | Qwen2.5-3B | LLM sees only retrieved items and must cite `source_ids`. |
| Hallucination prevention | Pydantic validation | Closed-context prompt with an "insufficient data" option; verify cited IDs exist in the retrieved set; confidence threshold with fallback to static content. |

---

## Module 14: Database Design

**Pick:** PostgreSQL only (JSONB + pgvector). MongoDB rejected because the data is relational and analytics are join-heavy.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Tables | PostgreSQL, SQLAlchemy | users, candidate_profiles, companies, roles, topics, questions, question_topics, interview_experiences, oa_attempts, oa_question_results, coding_submissions, gd_sessions, technical_interviews, interview_messages, skill_profiles (stores `proficiency` and `bkt_mastery`), performance_history, recommendations (also stores `p_solve`, `gain_pred`, `propensity`, `is_exploration`, `reasons`, `model_version`), preparation_plans, `attempt_events`, `items`, `feature_snapshots`, `error_clusters`, `user_error_stats`, `model_registry`, plus `raw_documents` and `source_registry` (Module 19). |
| Indexes | Postgres, pgvector | `questions(company_id, round, topic_id)`, HNSW on `questions.embedding`, `performance_history(user_id, ts)`, `attempt_events(user_id, ts)`, `recommendations(user_id, ts)`. |
| Migrations and seeds | Alembic, Python scripts | Seed taxonomy and one demo user. |

---

## Module 15: Technology Stack Decisions (summary)

| Area | Options | Pick | Reason |
|---|---|---|---|
| Frontend | React, Next.js, Vue | React + Vite + Tailwind | No SSR need; static deploy |
| Backend | FastAPI, Node, Django | FastAPI | Same language as ML |
| DB | Postgres, MongoDB | Postgres + pgvector | Relational data; one store |
| Vector | FAISS, Chroma, Qdrant, pgvector | pgvector | SQL filter + vector together |
| ML | scikit-learn, XGBoost, PyTorch | scikit-learn + LightGBM + MLflow | Small tabular data; reproducible experiments |
| LLM | Qwen, Llama, Phi, Gemma, API | Qwen2.5-3B + API fallback | JSON quality at small size |
| STT | Whisper, faster-whisper, Vosk | faster-whisper small (int8) | CPU-friendly, used by GD & Interview |
| TTS | Browser Web Speech API, Piper, cloud TTS | Browser Web Speech API (`SpeechSynthesis`) | Zero server CPU/GPU cost, instant playback |
| Sandbox | Judge0, Piston, gVisor | Judge0 CE | Limits and batching built in |
| Scraping | requests + BeautifulSoup, Scrapy, Playwright, Selenium | Scrapy (+ Playwright for JS pages) | Throttling, retries and pipelines built in |
| Auth | JWT, Firebase, Auth0 | JWT + Google OAuth | No lock-in |
| Deploy | Vercel, Render, VM, cloud | Vercel + one Docker VM | Cheap, demo-reliable |

---

## Module 16: System Architecture and Data Flow

**Pick:** Modular monolith. Each "service" is a Python package with an interface class.

| Component | Tech stack | Implementation |
|---|---|---|
| Entry and auth | React, FastAPI, JWT | Browser calls FastAPI; middleware handles auth and rate limits. |
| Application services | Python packages | `CompanyIntelService`, `OAEngine`, `GDEngine`, `InterviewEngine`, `LearningGainRecommender`, `PerformanceAnalyzer` (features, error clusters), `RAGService`, `NotificationService`, `CollectionService`. Services communicate via function calls and the database. |
| Data stores | Postgres/pgvector, Redis | Postgres is the source of truth; Redis holds cache, queue and rate-limit counters. |
| External processes | Judge0, Ollama, faster-whisper | Called over HTTP or local sockets from the services. |
| Notifications | FastAPI, SMTP or web push | Daily practice reminders and plan-change alerts. |

---

## Module 17: Interview State Machine

**States:** START, INTRO, CONCEPT_Q, EVAL, FOLLOWUP, DEEPER_FOLLOWUP, CODING_Q, CODE_EVAL, PROJECT_Q, BEHAVIORAL_Q, FINAL.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Transition logic | Python enum + table | `(state, outcome) → next_state`, where `outcome` (strong, partial, weak, timeout) comes from the evaluator. |
| Guards | Python | Depth cap, question count, time left and the round blueprint from the company profile. |
| LLM-driven parts | Qwen2.5-3B | Only unscripted follow-up wording, ambiguous-answer evaluation and feedback. Transitions, topic choice, difficulty and stopping are deterministic. |
| Testing | pytest with scripted candidates | Strong, weak and vague candidates must produce distinct, reproducible paths. |

---

## Module 18: Personalization Engine

| Requirement | Tech stack | Implementation |
|---|---|---|
| Unified score | Python, NumPy | Combine candidate profile, company profile, performance, experiences, frequency, gaps and trends in the learning-gain score (Module 9). |
| Outputs | Python | `personalize(user, company)` returns `{questions, plan_weights, mock_blueprint, reasons}`. |
| Ablations | YAML config | Thresholds and weights live in a config file; ablation configs cover features, mistake clusters, the gain head and exploration. |

---

## Module 19: Data Collection and Web Scraping

## Purpose

Automatically collect company-wise hiring-process facts, interview experiences, rounds, questions, and follow-ups from permitted sources. The system should maintain provenance, remove duplicates, estimate source reliability, and refresh the collected data every **2 weeks**.

## Options

- **Web crawling:** Scrapy + Playwright
- **Reddit:** PRAW / official platform APIs
- **Datasets:** Kaggle / Hugging Face APIs
- **Storage:** PostgreSQL
- **Scheduling:** Redis + RQ Scheduler
- **Text extraction:** trafilatura + BeautifulSoup
- **LLM extraction:** Qwen2.5-3B + Pydantic validation

## Pick

**Scrapy + Playwright + PRAW/APIs + PostgreSQL + Redis/RQ Scheduler**

| Requirement | Tech Stack | Implementation |
|---|---|---|
| Source registry | PostgreSQL | Store source name, URL, access method, licence/terms, robots status, reliability score `s_src`, rate limit and enabled flag. |
| GitHub collection | GitHub API | Collect permitted company-wise question repositories and verify repository licence. |
| Reddit collection | PRAW / Reddit API | Collect permitted interview-experience posts and comments. Treat Reddit content as candidate-reported evidence. |
| Web collection | Scrapy + Playwright | Scrape permitted public pages. Use Playwright only for JavaScript-heavy pages. |
| Compliance | `robots.txt` + source terms | Check `robots.txt`, respect terms, use an identifiable User-Agent, and never bypass login, CAPTCHA or paywalls. |
| Polite crawling | Scrapy AutoThrottle | Use low concurrency, delays, caching and exponential backoff. |
| Content extraction | trafilatura + BeautifulSoup | Convert raw HTML into clean readable text before processing. |
| Experience extraction | Qwen2.5-3B + Pydantic | Extract company, role, round, questions, follow-ups, topics and hiring-process facts into structured JSON. |
| Raw storage | PostgreSQL | Store `url`, `source_id`, `fetched_at`, `content_hash`, `http_status`, raw text/HTML and licence notes. Keep raw records immutable. |
| Provenance | PostgreSQL | Every extracted question/experience stores `source_id` and `raw_document_id` for attribution. |
| Deduplication | SHA-256 + pgvector | Use content hashes for exact duplicates and embedding similarity for near-duplicate experiences/questions. |
| Reliability | PostgreSQL | Maintain source reliability prior `s_src` and use it when calculating confidence. |
| Biweekly update | Redis + RQ Scheduler | Automatically run the collection pipeline every **14 days** for all enabled sources. |
| Change detection | Content hash | Compare the new content hash with the previous version and reprocess only changed content. |
| Incremental update | PostgreSQL + RQ | Preserve existing records and insert/update only new or modified experiences, rounds and questions. |
| Privacy | Regex PII scrubber | Remove names, email addresses, phone numbers and other unnecessary personal information before processing/storage. |
| Quality control | Pydantic + pytest | Validate required fields, language, minimum length, spam/anomaly checks and quarantine unusual source spikes. |
| Monitoring | Logging + Admin UI | Track source status, last update, next update, errors, records added/rejected and collection statistics. |

---

## Data Collection Pipeline

```text
Every 14 days
      ↓
Check enabled sources
      ↓
Check robots.txt / terms
      ↓
Detect content changes
      ↓
Collect new/modified content
      ↓
Store raw documents
      ↓
Extract interview experience
      ↓
Validate structured data
      ↓
Remove duplicates
      ↓
Apply quality/reliability checks
      ↓
Approve records
      ↓
Update PostgreSQL
      ↓
Send to Module 20

```

## Module 20: Data Pipeline

`Collect → Clean → Dedupe → NLP extraction → Topic/difficulty classification → Company mapping → Embedding → Store → Aggregate → Recommendation/RAG`.

| Requirement | Tech stack | Implementation |
|---|---|---|
| Stage orchestration | RQ, Redis | One job per stage, idempotent, with a `status` column (`raw`, `extracted`, `pending`, `approved`). |
| Collection input | Module 19 collectors | Raw documents enter the pipeline from `raw_documents`. |
| Classification | scikit-learn / LightGBM, Qwen2.5-3B fallback | Classifier first; LLM only for low-confidence cases. |
| Company mapping | rapidfuzz, alias table | Normalizes names ("Amazon", "AMZN", "Amazon India"). |
| Embeddings | sentence-transformers (bge-small) | Batch job after approval. |
| Aggregation | SQL, nightly RQ job | Recompute confidence, frequencies and trends; incremental update per company when new experiences are approved. |

---

## Module 21: Dashboard

**Pick:** React + shadcn/ui + Recharts + TanStack Query.

| Section | Tech stack | Implementation |
|---|---|---|
| Overview | React, `/dashboard/summary` | Readiness score, overall skill score, target company, plan week. |
| Performance | Recharts | Line charts per round type; topic radar or heatmap from `skill_profiles`. |
| Recommendations | React | Today's list with SHAP-based reason tooltips, weak-topic chips, suggested mock. |
| Company intelligence | Recharts | Stage timeline, topic frequency bars, trend arrows, difficulty gauge, confidence and source badges. |
| Progress | Recharts, SQL | Weekly proficiency delta, problems solved, mocks completed, skill progression from `performance_history`. |

---

## Module 22: Novelty, Non-Functional Requirements and Security

**Novelty (defensible):** (1) reliability-weighted fusion of static datasets and crowd/collected experiences with shrinkage and trust; (2) cost-aware tiered interview evaluation with measured token savings; (3) one shared event log and skill estimate (BKT + learned proficiency) across OA, GD and interview feeding a single recommender; (4) explainable, versioned, performance-driven planning; (5) a hybrid learning-gain ranker (BKT cold start + learned models) with exploration slots and counterfactual (IPS) evaluation, benchmarked against a BKT-only baseline. Standard: LLM mock interviews, RAG, code judging, a dashboard.

| Concern | Tech stack | Implementation |
|---|---|---|
| Auth and sessions | Argon2, JWT, httpOnly cookies | Short-lived access token, rotating refresh token. |
| Resume and interview privacy | Private storage, signed URLs | Delete endpoint, PII stripping. |
| Secure code execution | Judge0 containers | No network, CPU/memory/time/process limits. |
| API keys | Env secrets | Server-side only. |
| Prompt injection | Pydantic, delimited prompts | User and scraped text confined to data fields; JSON schema validation; no tool or DB access for the LLM. Scraped content is untrusted input. |
| Rate limiting | Redis token bucket | Stricter on LLM endpoints. |
| Database | Postgres roles, ORM, TLS | Least-privilege role, parameterized queries, backups. |
| Performance | Streaming (SSE), Redis cache | p95 under 300 ms (non-LLM), under 3 s per interview turn. |
| Explainability and data quality | Stored reasons, review queue | Confidence scores and source attribution on every insight. |

---

## Deployment

| Component | Tech stack | Implementation |
|---|---|---|
| Frontend | Vercel | Static build from GitHub. |
| Backend stack | Docker Compose on one VM | Services: api, worker, scheduler, postgres, redis, judge0, ollama. |
| CI/CD | GitHub Actions | Lint (ruff, tsc), tests (pytest), build, deploy on merge. |
| Demo reliability | Ollama pre-warm, seeded demo account | Keep a recorded fallback video and an API-LLM switch. |

---

## Evaluation Plan

| Metric | Tech stack | Implementation |
|---|---|---|
| Extraction F1 | scikit-learn metrics | 200 to 300 hand-labelled experiences. |
| Evaluation agreement | SciPy (Spearman), scikit-learn (κ) | Two human raters on 100 interview answers vs. tiers 1, 1+2 and full-LLM. |
| Token and call savings | `llm_calls` table | Compare with an LLM-every-turn baseline. |
| `p_solve` quality | scikit-learn | AUC, log-loss and calibration curve on held-out users (split by user and time). |
| Ranking quality | Python | nDCG@k against the gain label; compare with a LambdaRank model. |
| Counterfactual value | Python | IPS and doubly robust estimates from the exploration slots. |
| Policy comparison (simulation) | Simulator | Gain per hour versus the baselines; simulator config fixed before running. |
| BKT vs. hybrid | Python, scikit-learn | Next-attempt AUC and log-loss for BKT-only, ML-only (no BKT feature) and hybrid; recommendation gain per hour (simulation) for the same three. |
| Ablations | Python | Remove the BKT feature, mistake clusters, the gain head, exploration, embeddings or decay. |
| Recommendation usefulness | Python, Likert survey | User study (usefulness rating, problems solved per hour). |
| RAG quality | Python | hit@k and grounding rate. |
| Collection quality | SQL, manual audit | Acceptance rate, duplicate rate, label accuracy on a 100-row audit per source. |
| Learning outcome | Spreadsheet/Python | Pre/post mock scores for 15 to 20 students. |

---

## Build Order (about 24 weeks)

Foundation (1 to 3) → question bank, source registry and first collectors (3 to 6) → company profile (4 to 6) → OA (5 to 9) → logging and BKT (8 to 9) → feature builder, simulator and `p_solve` (9 to 11) → hybrid ranker, exploration and UI (11 to 14) → interview engine (13 to 18) → experience pipeline and RAG (17 to 21) → GD (20 to 22) → planner (21 to 23) → evaluation and paper (22 to 24). Freeze the MVP at week 14. Cut GD voice or fall back to text-only interview input if time runs short. Run the terms and robots.txt review for every source before its collector is enabled.

---

## Changelog (v2 → v3, then v3 → v4)

| Module | Removed | Replaced with |
|---|---|---|
| Header, global stack | v2 label | v3; MLflow added |
| 1 | `P(L0)` initial mastery | Initial proficiency `prof_t` from the diagnostic |
| 4 | "feed the skill model" | Writes `attempt_events` for the recommender |
| 8 | BKT, weighted-score pick, mastery thresholds | Decayed features, calibrated LightGBM `p_solve`, `prof_t`, k-means mistake clusters |
| 9 | Linear score `P(q)`, knapsack-only selection | Two-head learning-gain ranker, MMR, exploration slots, SHAP reasons, simulator |
| 10 | `mastery_t` | `prof_t` (rules and 0.85/1.3 thresholds unchanged) |
| 12, 15, 16 | Custom BKT in ML layer | LightGBM + k-means + MLflow; `LearningGainRecommender` |
| 14 | - | New tables (`attempt_events`, `items`, `feature_snapshots`, `error_clusters`, `user_error_stats`, `model_registry`) and indexes |
| 18, 21, 22 | `P(q)`, "mastery delta", shared skill model | Learning-gain score, "proficiency delta", shared feature store, novelty item (5) |
| Evaluation, build order | Skill-model AUC row, "skill model (8 to 11)" | `p_solve` calibration, ranking, IPS, simulation rows; new build order |
| 19 | Table row merged with `---` | Formatting fix only |

### v3 → v4 (hybrid)

| Module | Change |
|---|---|
| Header | v4 (hybrid) |
| 1 | Diagnostic also sets the BKT prior `P(L0)` |
| 8 | BKT restored as layer 1; ML `p_solve` as layer 2; `prof_t` defined as a blend weighted by attempts per topic (`α_u = min(1, n/20)`) |
| 9 | BKT mastery is a ranker feature and drives the cold-start policy; BKT + linear `P(q)` kept as a baseline; policy tag stored per recommendation |
| 12, 14 | ML row lists custom BKT; `skill_profiles` also stores `bkt_mastery` |
| 22 | Novelty items 3 and 5 reworded for the hybrid |
| Evaluation, build order | New "BKT vs. hybrid" row; ablation includes the BKT feature; BKT built first |

