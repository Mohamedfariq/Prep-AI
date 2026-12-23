"""
Canonical Topic Alignment & Real Skill-Evidence Gating (Checkpoint 1).

Ensures:
1. Question-bank topic aliases (`Array`, `Hash Table`, `Dynamic Programming`, etc.)
   map accurately onto canonical `taxonomy.yaml` topic IDs (`arrays`, `hashing`, `dynamic-programming`, ...),
   so differing candidate skill profiles produce genuinely distinct recommendations and plans.
2. Unassessed users (no diagnostic submitted, no OA/Interview/Practice attempts) receive
   `requires_diagnostic: True` instead of synthetic/identical personalized recommendations.
"""

from __future__ import annotations

from typing import Any
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.candidate import SkillProfile
from app.models.hybrid import AttemptEvent
from app.models.interview import TechnicalInterview
from app.models.oa import OAAttempt, PerformanceHistory
from app.models.skill_intelligence import CandidateAttempt

TOPIC_ALIAS_TO_TAXONOMY: dict[str, str] = {
    "array": "arrays",
    "arrays": "arrays",
    "string": "strings",
    "strings": "strings",
    "linked list": "linked-lists",
    "linked lists": "linked-lists",
    "stack": "stacks-queues",
    "queue": "stacks-queues",
    "stacks": "stacks-queues",
    "queues": "stacks-queues",
    "stacks & queues": "stacks-queues",
    "monotonic stack": "stacks-queues",
    "tree": "trees",
    "trees": "trees",
    "binary tree": "trees",
    "binary trees": "trees",
    "binary search tree": "binary-search-trees",
    "binary search trees": "binary-search-trees",
    "bst": "binary-search-trees",
    "graph": "graphs",
    "graphs": "graphs",
    "bfs": "graphs",
    "dfs": "graphs",
    "breadth-first search": "graphs",
    "depth-first search": "graphs",
    "topological sort": "graphs",
    "shortest path": "graphs",
    "dp": "dynamic-programming",
    "dynamic programming": "dynamic-programming",
    "memoization": "dynamic-programming",
    "greedy": "greedy",
    "greedy algorithms": "greedy",
    "binary search": "binary-search",
    "sliding window": "sliding-window",
    "two pointers": "two-pointers",
    "heap": "heaps",
    "heaps": "heaps",
    "priority queue": "heaps",
    "heaps & priority queues": "heaps",
    "backtracking": "backtracking",
    "trie": "trie",
    "trie (prefix tree)": "trie",
    "bit manipulation": "bit-manipulation",
    "recursion": "recursion",
    "divide and conquer": "recursion",
    "sorting": "recursion",
    "hash table": "hashing",
    "hash map": "hashing",
    "hashing": "hashing",
    "hashing & hash tables": "hashing",
    "operating system": "operating-systems",
    "operating systems": "operating-systems",
    "rtos": "operating-systems",
    "os": "operating-systems",
    "concurrency": "concurrency-sync",
    "concurrency & deadlocks": "concurrency-sync",
    "multithreading": "concurrency-sync",
    "threads": "concurrency-sync",
    "dbms": "dbms-core",
    "dbms & sql": "dbms-core",
    "database design": "dbms-core",
    "database": "sql-queries",
    "sql queries": "sql-queries",
    "sql": "sql-queries",
    "transactions": "transactions-indexing",
    "indexing": "transactions-indexing",
    "acid": "transactions-indexing",
    "computer networks": "computer-networks",
    "networking": "computer-networks",
    "tcp/ip": "computer-networks",
    "http": "application-protocols",
    "rest apis": "application-protocols",
    "application protocols": "application-protocols",
    "oop": "oop-design",
    "oop concepts": "oop-design",
    "object oriented design": "oop-design",
    "object-oriented design": "oop-design",
    "low level design": "oop-design",
    "design patterns": "design-patterns",
    "system design": "system-design-hld",
    "system architecture": "system-design-hld",
    "distributed systems": "system-design-hld",
    "microservices": "system-design-hld",
    "caching": "system-design-hld",
    "python": "python-lang",
    "java": "java-lang",
    "java collections": "java-lang",
    "spring boot": "java-lang",
    "c++": "cpp-lang",
    "c++20": "cpp-lang",
    "c/c++": "cpp-lang",
    "cpp": "cpp-lang",
    "javascript": "javascript-lang",
    "typescript": "javascript-lang",
}


def canonical_topic_id(raw_topic: str | None) -> str:
    """Normalizes free-form question/attempt topic labels onto canonical taxonomy.yaml topic IDs."""
    raw = str(raw_topic or "general").strip().lower()
    if raw.startswith("top-"):
        raw = raw[4:]
    cleaned = raw.replace("_", " ").replace("-", " ").strip()
    if cleaned in TOPIC_ALIAS_TO_TAXONOMY:
        return TOPIC_ALIAS_TO_TAXONOMY[cleaned]
    if raw in TOPIC_ALIAS_TO_TAXONOMY:
        return TOPIC_ALIAS_TO_TAXONOMY[raw]
    # Substring fallback matching known aliases longest-first
    for alias, tid in sorted(TOPIC_ALIAS_TO_TAXONOMY.items(), key=lambda x: -len(x[0])):
        if alias in cleaned:
            return tid
    return raw.replace("_", "-").replace(" ", "-")


async def has_user_skill_evidence(db: AsyncSession, user_id: str) -> bool:
    """
    Returns True ONLY if the user has genuine assessment evidence:
      - Diagnostic completed (`SkillProfile.diagnostic_score > 0` or `SkillProfile.attempts > 0`)
      - Any `AttemptEvent` or `CandidateAttempt` or `PerformanceHistory` row
      - Any submitted/timed-out `OAAttempt` or completed/answered `TechnicalInterview`
    Brand-new unassessed accounts return False.
    """
    diag_or_att = (
        await db.execute(
            select(func.count(SkillProfile.id)).where(
                SkillProfile.user_id == user_id,
                (SkillProfile.diagnostic_score > 0.0) | (SkillProfile.attempts > 0),
            )
        )
    ).scalar() or 0
    if diag_or_att > 0:
        return True

    ev_cnt = (
        await db.execute(select(func.count(AttemptEvent.id)).where(AttemptEvent.user_id == user_id))
    ).scalar() or 0
    if ev_cnt > 0:
        return True

    ca_cnt = (
        await db.execute(select(func.count(CandidateAttempt.id)).where(CandidateAttempt.user_id == user_id))
    ).scalar() or 0
    if ca_cnt > 0:
        return True

    oa_cnt = (
        await db.execute(
            select(func.count(OAAttempt.id)).where(
                OAAttempt.user_id == user_id,
                OAAttempt.status.in_(["submitted", "timed_out"]),
            )
        )
    ).scalar() or 0
    if oa_cnt > 0:
        return True

    iv_cnt = (
        await db.execute(
            select(func.count(TechnicalInterview.id)).where(
                TechnicalInterview.user_id == user_id,
                TechnicalInterview.question_count > 0,
            )
        )
    ).scalar() or 0
    if iv_cnt > 0:
        return True

    ph_cnt = (
        await db.execute(select(func.count(PerformanceHistory.id)).where(PerformanceHistory.user_id == user_id))
    ).scalar() or 0
    return ph_cnt > 0
