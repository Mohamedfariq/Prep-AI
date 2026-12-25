"""
Module 17: Deterministic Interview State Machine.
Adheres to AGENTS.md §5.3 & Implementation_Plan.md Module 17:
- Explicit states: START, INTRO, CONCEPT_Q, EVAL, FOLLOWUP, DEEPER_FOLLOWUP,
  CODING_Q, CODE_EVAL, PROJECT_Q, BEHAVIORAL_Q, FINAL
- Always starts with `INTRO` (self-introduction) before transitioning to round questions.
- Transition table `(state, outcome) -> next_state`
- Deterministic guards: depth cap (3), max question count, time left, round blueprint.
"""

from enum import Enum


class InterviewState(str, Enum):
    START = "START"
    INTRO = "INTRO"
    CONCEPT_Q = "CONCEPT_Q"
    EVAL = "EVAL"
    FOLLOWUP = "FOLLOWUP"
    DEEPER_FOLLOWUP = "DEEPER_FOLLOWUP"
    CODING_Q = "CODING_Q"
    CODE_EVAL = "CODE_EVAL"
    PROJECT_Q = "PROJECT_Q"
    BEHAVIORAL_Q = "BEHAVIORAL_Q"
    FINAL = "FINAL"


class InterviewOutcome(str, Enum):
    STRONG = "strong"
    PARTIAL = "partial"
    WEAK = "weak"
    TIMEOUT = "timeout"


DIFFICULTY_LADDER = ["Easy", "Medium", "Hard"]
MAX_FOLLOWUP_DEPTH = 3


def adjust_difficulty(current_difficulty: str, outcome: InterviewOutcome) -> str:
    """Deterministic +/-1 difficulty adaptation based on evaluation outcome."""
    try:
        idx = DIFFICULTY_LADDER.index(current_difficulty)
    except ValueError:
        idx = 1  # Medium

    if outcome == InterviewOutcome.STRONG:
        idx = min(len(DIFFICULTY_LADDER) - 1, idx + 1)
    elif outcome == InterviewOutcome.WEAK:
        idx = max(0, idx - 1)
    return DIFFICULTY_LADDER[idx]


# Core Module 17 transition table: (current_question_state, outcome) -> candidate next_state
TRANSITION_TABLE: dict[tuple[InterviewState, InterviewOutcome], InterviewState] = {
    # Opening -> First Question
    (InterviewState.START, InterviewOutcome.STRONG): InterviewState.INTRO,
    (InterviewState.INTRO, InterviewOutcome.STRONG): InterviewState.CONCEPT_Q,
    (InterviewState.INTRO, InterviewOutcome.PARTIAL): InterviewState.CONCEPT_Q,
    (InterviewState.INTRO, InterviewOutcome.WEAK): InterviewState.CONCEPT_Q,

    # Concept Question outcomes
    (InterviewState.CONCEPT_Q, InterviewOutcome.STRONG): InterviewState.CONCEPT_Q,
    (InterviewState.CONCEPT_Q, InterviewOutcome.PARTIAL): InterviewState.FOLLOWUP,
    (InterviewState.CONCEPT_Q, InterviewOutcome.WEAK): InterviewState.FOLLOWUP,

    # First Follow-up outcomes
    (InterviewState.FOLLOWUP, InterviewOutcome.STRONG): InterviewState.CONCEPT_Q,
    (InterviewState.FOLLOWUP, InterviewOutcome.PARTIAL): InterviewState.DEEPER_FOLLOWUP,
    (InterviewState.FOLLOWUP, InterviewOutcome.WEAK): InterviewState.DEEPER_FOLLOWUP,

    # Deeper Follow-up outcomes (always advance after deeper probe)
    (InterviewState.DEEPER_FOLLOWUP, InterviewOutcome.STRONG): InterviewState.CONCEPT_Q,
    (InterviewState.DEEPER_FOLLOWUP, InterviewOutcome.PARTIAL): InterviewState.CONCEPT_Q,
    (InterviewState.DEEPER_FOLLOWUP, InterviewOutcome.WEAK): InterviewState.CONCEPT_Q,

    # Coding Question outcomes
    (InterviewState.CODING_Q, InterviewOutcome.STRONG): InterviewState.PROJECT_Q,
    (InterviewState.CODING_Q, InterviewOutcome.PARTIAL): InterviewState.FOLLOWUP,
    (InterviewState.CODING_Q, InterviewOutcome.WEAK): InterviewState.FOLLOWUP,

    # Project Question outcomes
    (InterviewState.PROJECT_Q, InterviewOutcome.STRONG): InterviewState.BEHAVIORAL_Q,
    (InterviewState.PROJECT_Q, InterviewOutcome.PARTIAL): InterviewState.FOLLOWUP,
    (InterviewState.PROJECT_Q, InterviewOutcome.WEAK): InterviewState.FOLLOWUP,

    # Behavioral Question outcomes
    (InterviewState.BEHAVIORAL_Q, InterviewOutcome.STRONG): InterviewState.BEHAVIORAL_Q,
    (InterviewState.BEHAVIORAL_Q, InterviewOutcome.PARTIAL): InterviewState.FOLLOWUP,
    (InterviewState.BEHAVIORAL_Q, InterviewOutcome.WEAK): InterviewState.FOLLOWUP,
}


def compute_next_state(
    current_state: InterviewState,
    outcome: InterviewOutcome,
    round_type: str,
    depth: int,
    question_count: int,
    max_questions: int,
    time_remaining_sec: int,
    coding_completed: bool = False,
    parent_question_state: InterviewState | None = None,
    llm_next_action: str | None = None,
) -> tuple[InterviewState, int]:
    """
    Applies Module 17 transition table + deterministic guards.
    Returns `(next_state, new_depth)`.
    """
    if outcome == InterviewOutcome.TIMEOUT or time_remaining_sec <= 15:
        return InterviewState.FINAL, 0

    if current_state == InterviewState.FINAL:
        return InterviewState.FINAL, 0

    # From Self-Introduction (INTRO), ALWAYS transition to the round's first real question
    if current_state == InterviewState.INTRO:
        rt = (round_type or "").lower()
        if rt == "behavioral":
            return InterviewState.BEHAVIORAL_Q, 0
        if rt == "project":
            return InterviewState.PROJECT_Q, 0
        return InterviewState.CONCEPT_Q, 0

    is_followup_outcome = outcome in (InterviewOutcome.PARTIAL, InterviewOutcome.WEAK)
    wants_llm_followup = str(llm_next_action or "").upper() in (
        "ASK_FOLLOWUP",
        "CLARIFY_MISCONCEPTION",
        "STEP_DOWN_HINT",
    )

    # Guard: depth cap (3) or resolved follow-up -> move on to next main stage/question
    if current_state in (InterviewState.FOLLOWUP, InterviewState.DEEPER_FOLLOWUP):
        if depth >= MAX_FOLLOWUP_DEPTH or (outcome == InterviewOutcome.STRONG and not wants_llm_followup) or current_state == InterviewState.DEEPER_FOLLOWUP:
            if question_count >= max_questions:
                return InterviewState.FINAL, 0
            return _next_main_stage(
                round_type=round_type,
                question_count=question_count,
                max_questions=max_questions,
                coding_completed=coding_completed,
                last_main_state=parent_question_state or current_state,
            ), 0

    if wants_llm_followup and current_state in (
        InterviewState.CONCEPT_Q,
        InterviewState.PROJECT_Q,
        InterviewState.BEHAVIORAL_Q,
    ) and depth < 2:
        target = InterviewState.FOLLOWUP if depth == 0 else InterviewState.DEEPER_FOLLOWUP
        return target, depth + 1

    next_state = TRANSITION_TABLE.get((current_state, outcome), InterviewState.CONCEPT_Q)

    # Enter follow-up / deeper follow-up within depth cap
    if next_state in (InterviewState.FOLLOWUP, InterviewState.DEEPER_FOLLOWUP) and (is_followup_outcome or wants_llm_followup):
        if depth < MAX_FOLLOWUP_DEPTH:
            target = InterviewState.FOLLOWUP if depth == 0 else InterviewState.DEEPER_FOLLOWUP
            return target, depth + 1

    # Moving to a new main question -> check budget and round stage progression
    if question_count >= max_questions:
        return InterviewState.FINAL, 0

    if next_state in (
        InterviewState.CONCEPT_Q,
        InterviewState.CODING_Q,
        InterviewState.PROJECT_Q,
        InterviewState.BEHAVIORAL_Q,
    ):
        return _next_main_stage(
            round_type=round_type,
            question_count=question_count,
            max_questions=max_questions,
            coding_completed=coding_completed,
            last_main_state=current_state,
        ), 0

    return next_state, 0


def _next_main_stage(
    round_type: str,
    question_count: int,
    max_questions: int,
    coding_completed: bool,
    last_main_state: InterviewState,
) -> InterviewState:
    """
    Deterministically schedules a realistic human interview progression:
    - Coding/Technical round: INTRO (0) -> CONCEPT_Q (1) -> CODING_Q (2) -> PROJECT_Q (3) -> BEHAVIORAL_Q (4) -> FINAL
    - System Design round:    INTRO (0) -> CONCEPT_Q (1) -> CONCEPT_Q (2) -> PROJECT_Q (3) -> BEHAVIORAL_Q (4) -> FINAL
    - Behavioral round:       INTRO (0) -> BEHAVIORAL_Q (1) -> BEHAVIORAL_Q (2) -> PROJECT_Q (3) -> BEHAVIORAL_Q (4) -> FINAL
    """
    if question_count >= max_questions:
        return InterviewState.FINAL

    rt = (round_type or "coding").lower()
    if rt == "behavioral":
        if question_count == 2 and last_main_state != InterviewState.PROJECT_Q:
            return InterviewState.PROJECT_Q
        return InterviewState.BEHAVIORAL_Q

    if rt == "project":
        if question_count >= 3:
            return InterviewState.BEHAVIORAL_Q
        return InterviewState.PROJECT_Q

    if rt == "system_design":
        if question_count == 2 and last_main_state != InterviewState.PROJECT_Q:
            return InterviewState.PROJECT_Q
        if question_count >= 3:
            return InterviewState.BEHAVIORAL_Q
        return InterviewState.CONCEPT_Q

    if rt == "mixed":
        if question_count == 1:
            return InterviewState.CONCEPT_Q
        if not coding_completed and question_count >= 2:
            return InterviewState.CODING_Q
        if coding_completed and last_main_state == InterviewState.CODING_Q:
            return InterviewState.PROJECT_Q
        if last_main_state == InterviewState.PROJECT_Q:
            return InterviewState.BEHAVIORAL_Q
        return InterviewState.CONCEPT_Q

    # Technical / Coding round:
    # Q1 already completed (question_count == 1) -> transition directly to live CODING_Q
    if not coding_completed and question_count >= 1:
        return InterviewState.CODING_Q
    if coding_completed and last_main_state == InterviewState.CODING_Q:
        return InterviewState.PROJECT_Q
    if last_main_state == InterviewState.PROJECT_Q:
        return InterviewState.BEHAVIORAL_Q
    return InterviewState.CONCEPT_Q
