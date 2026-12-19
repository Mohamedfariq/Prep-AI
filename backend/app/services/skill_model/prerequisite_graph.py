"""
Module 8 (C2): Prerequisite-Graph Mastery Propagation & Capping.
Validates the directed prerequisite graph is acyclic (DAG), persists/reads edges
in `topic_prerequisites`, and computes prerequisite-adjusted mastery without overwriting raw BKT.
"""

from collections import defaultdict, deque
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.skill_intelligence import TopicPrerequisite

# Canonical DAG relationships aligned with app/config/taxonomy.yaml topic IDs:
# (prerequisite_topic_id, dependent_topic_id, weight)
DEFAULT_PREREQUISITE_EDGES: list[tuple[str, str, float]] = [
    ("arrays", "binary-search", 1.0),
    ("arrays", "sliding-window", 1.0),
    ("hashing", "sliding-window", 0.9),
    ("arrays", "two-pointers", 1.0),
    ("arrays", "stacks-queues", 0.9),
    ("recursion", "trees", 1.0),
    ("recursion", "backtracking", 1.0),
    ("recursion", "dynamic-programming", 1.0),
    ("trees", "binary-search-trees", 1.0),
    ("trees", "graphs", 1.0),
    ("trees", "trie", 0.9),
    ("strings", "trie", 0.9),
    ("binary-search-trees", "heaps", 0.9),
    ("dbms-core", "transactions-indexing", 1.0),
    ("dbms-core", "sql-queries", 1.0),
    ("operating-systems", "concurrency-sync", 1.0),
    ("computer-networks", "application-protocols", 1.0),
    ("oop-design", "design-patterns", 1.0),
    ("oop-design", "system-design-hld", 0.9),
    ("transactions-indexing", "system-design-hld", 0.9),
]


def validate_dag(edges: list[tuple[str, str, float]] | list[tuple[str, str]]) -> list[str]:
    """
    Validates that prerequisite edges form a Directed Acyclic Graph (no self-loops or cycles).
    Returns topological node order; raises `ValueError` if a cycle exists.
    """
    adj: dict[str, list[str]] = defaultdict(list)
    indegree: dict[str, int] = defaultdict(int)
    nodes: set[str] = set()

    for edge in edges:
        pre, dep = edge[0], edge[1]
        if pre == dep:
            raise ValueError(f"Self-loop prerequisite detected: {pre} -> {dep}")
        nodes.add(pre)
        nodes.add(dep)
        adj[pre].append(dep)
        indegree[dep] += 1
        indegree.setdefault(pre, indegree.get(pre, 0))

    q = deque(sorted([n for n in nodes if indegree[n] == 0]))
    topo_order: list[str] = []
    while q:
        curr = q.popleft()
        topo_order.append(curr)
        for nxt in sorted(adj.get(curr, [])):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                q.append(nxt)

    if len(topo_order) != len(nodes):
        remaining = sorted(nodes - set(topo_order))
        raise ValueError(f"Cycle detected in topic prerequisite graph involving: {remaining}")
    return topo_order


async def ensure_default_prerequisites(db: AsyncSession) -> list[TopicPrerequisite]:
    """Idempotently seeds default canonical prerequisite DAG edges into `topic_prerequisites`."""
    validate_dag(DEFAULT_PREREQUISITE_EDGES)
    existing = (await db.execute(select(TopicPrerequisite))).scalars().all()
    if existing:
        return list(existing)

    created: list[TopicPrerequisite] = []
    for pre, dep, w in DEFAULT_PREREQUISITE_EDGES:
        edge = TopicPrerequisite(
            prerequisite_topic_id=pre,
            dependent_topic_id=dep,
            cap_strategy="soft_min_margin",
            weight=w,
            metadata_json={"margin": 0.15},
        )
        db.add(edge)
        created.append(edge)
    await db.flush()
    return created


def apply_prerequisite_capping(
    effective_masteries: dict[str, float],
    edges: list[tuple[str, str, float]] | None = None,
    strategy: str = "soft_min_margin",
    margin: float = 0.15,
) -> tuple[dict[str, float], dict[str, dict[str, Any]]]:
    """
    Propagates prerequisite caps across the DAG in topological order:
        adjusted(topic) = min(effective_mastery(topic), prerequisite_cap(topic))
    Strategies:
    - `strict_min`: cap = min(adjusted[p] for p in prereqs)
    - `soft_min_margin` (default): cap = min(0.99, min(adjusted[p] for p in prereqs) + margin)
    - `weighted_mean`: weighted average of prerequisite adjusted mastery + margin
    Returns `(adjusted_masteries, cap_details_per_topic)`.
    """
    active_edges = list(edges) if edges is not None else list(DEFAULT_PREREQUISITE_EDGES)
    topo_order = validate_dag(active_edges)

    prereqs_of: dict[str, list[tuple[str, float]]] = defaultdict(list)
    for edge in active_edges:
        pre, dep = edge[0], edge[1]
        w = float(edge[2]) if len(edge) > 2 else 1.0
        prereqs_of[dep].append((pre, w))

    adjusted: dict[str, float] = {k: max(0.01, min(0.99, float(v))) for k, v in effective_masteries.items()}
    details: dict[str, dict[str, Any]] = {}

    # Traverse prerequisites before dependents so multi-hop bottlenecks propagate accurately
    ordered_topics = topo_order + [t for t in adjusted if t not in topo_order]
    for topic_id in ordered_topics:
        base_val = adjusted.get(topic_id, 0.35)
        prereqs = prereqs_of.get(topic_id, [])
        if not prereqs:
            if topic_id in effective_masteries:
                details[topic_id] = {
                    "capped": False,
                    "cap_value": None,
                    "prerequisites": [],
                    "strategy": strategy,
                }
            continue

        # Only enforce cap on prerequisites present in candidate map (or default unknown prereq to 0.35)
        prereq_vals = [(p, adjusted.get(p, 0.35), w) for p, w in prereqs]
        if strategy == "strict_min":
            cap = min(v for _, v, _ in prereq_vals)
        elif strategy == "weighted_mean":
            tot_w = sum(w for _, _, w in prereq_vals) or 1.0
            cap = min(0.99, (sum(v * w for _, v, w in prereq_vals) / tot_w) + margin)
        else:  # soft_min_margin
            cap = min(0.99, min(v for _, v, _ in prereq_vals) + margin)

        cap = round(max(0.01, cap), 4)
        final_val = round(min(base_val, cap), 4)
        adjusted[topic_id] = final_val

        limiting_prereq = min(prereq_vals, key=lambda x: x[1])[0]
        details[topic_id] = {
            "capped": final_val < round(base_val, 4),
            "cap_value": cap,
            "limiting_prerequisite": limiting_prereq,
            "prerequisites": [{"topic_id": p, "effective_mastery": round(v, 4)} for p, v, _ in prereq_vals],
            "strategy": strategy,
        }

    return adjusted, details
