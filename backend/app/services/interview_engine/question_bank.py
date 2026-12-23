"""
Module 6: Structured Technical Interview Question Bank.
Each question stores:
- `key_points[]`: atomic testable concepts for Tier-1 embedding/keyword evaluation
- `keywords[]`: concept tokens for deterministic matching
- `follow_up_tree`: JSONB-compatible dict keyed by missing concept -> follow-up prompt
- `coding_problem_id`: optional link to CodingBank for Judge0 live coding turns
Also synthesizes company-round-specific questions dynamically from any company's
`hiring_stages` so every round of all 100+ companies has tailored interview prompts.
"""

import hashlib
import re
from typing import Any

from app.services.oa_engine.coding_bank import CodingBank

CURATED_INTERVIEW_QUESTIONS: list[dict[str, Any]] = [
    # ---- DSA / CODING CONCEPTS ----
    {
        "id": "iv-dsa-bfs-shortest",
        "round_type": "coding",
        "topics": ["Graphs", "Breadth-First Search", "Shortest Path"],
        "difficulty": "Medium",
        "prompt": (
            "Suppose you need to find the shortest path between two nodes in a graph. "
            "When would you use Breadth-First Search (BFS), why does it guarantee optimality there, "
            "and what changes if edges have positive weights?"
        ),
        "key_points": [
            "BFS explores nodes level by level so it finds the shortest path in unweighted graphs",
            "Use a queue and a visited set to avoid cycles and achieve O(V + E) time",
            "Weighted edges break BFS optimality because fewer hops may cost more than more hops",
            "For positive edge weights use Dijkstra's algorithm with a min-heap / priority queue",
        ],
        "follow_up_tree": {
            "unweighted": "Why does level-by-level traversal break as soon as edges have different positive weights?",
            "visited": "What happens in a cyclic graph if you omit the visited set, and when should a node be marked visited?",
            "dijkstra": "How does Dijkstra's priority queue handle negative edge weights, and what algorithm would you switch to instead?",
            "default": "Walk through the exact time and space complexity of your chosen traversal in terms of vertices V and edges E.",
            "deeper": "If the graph is massive and sparse with one known source and target, how could bidirectional search improve latency?",
        },
    },
    {
        "id": "iv-dsa-sliding-window",
        "round_type": "coding",
        "topics": ["Sliding Window", "Hash Map", "Strings"],
        "difficulty": "Medium",
        "prompt": (
            "How do you optimize finding the longest substring without repeating characters from O(N^2) to O(N)? "
            "Explain the window invariant and what state you maintain."
        ),
        "key_points": [
            "Maintain two pointers left and right representing a valid window with unique characters",
            "Track character last-seen indices or frequencies in a hash map or fixed array",
            "Advance left pointer past the duplicate index using max(left, last_seen[c] + 1) so left never moves backward",
            "Achieves O(N) time complexity and O(min(N, charset)) space complexity",
        ],
        "follow_up_tree": {
            "left": "Why must you take max(left, last_seen[c] + 1) instead of unconditionally setting left = last_seen[c] + 1?",
            "hash map": "Can you reduce hash-map overhead if the input is guaranteed to be ASCII characters?",
            "complexity": "Prove why the inner pointer adjustment does not turn the algorithm back into O(N^2).",
            "default": "How would your window condition change if the problem allowed at most K distinct characters instead of all unique?",
            "deeper": "What edge cases happen on an empty string or a string where every character is identical?",
        },
    },
    {
        "id": "iv-dsa-bst-lca",
        "round_type": "coding",
        "topics": ["Trees", "Binary Search Trees", "Recursion"],
        "difficulty": "Medium",
        "prompt": (
            "Explain how to find the Lowest Common Ancestor (LCA) in a general Binary Tree versus "
            "a Binary Search Tree (BST), and compare their time and space complexities."
        ),
        "key_points": [
            "In a general binary tree, use post-order DFS returning non-null when p or q is found; split node is LCA",
            "General binary tree takes O(N) time and O(H) recursion stack space",
            "In a BST, use ordering property: if both values are smaller go left, if both larger go right, else current is LCA",
            "BST iterative traversal achieves O(H) time and O(1) auxiliary space",
        ],
        "follow_up_tree": {
            "bst": "How do you avoid recursion stack overflow in a skewed BST with 100,000 nodes?",
            "post-order": "What happens in general binary tree LCA if one of the target nodes p or q is not actually present in the tree?",
            "space": "What is the worst-case space complexity if the tree is completely unbalanced?",
            "default": "How would the solution change if every tree node also stored a parent pointer?",
            "deeper": "Can you optimize multiple LCA queries on a static tree using Euler tour or binary lifting?",
        },
    },
    {
        "id": "iv-dsa-monotonic-stack",
        "round_type": "coding",
        "topics": ["Monotonic Stack", "Arrays"],
        "difficulty": "Hard",
        "prompt": (
            "Where is a monotonic stack useful, and how does it help compute next greater elements "
            "or subarray range sums in linear time?"
        ),
        "key_points": [
            "Maintains indices in strictly increasing or decreasing value order",
            "Popping an element resolves its nearest boundary (next greater or smaller element)",
            "Each index is pushed and popped at most once giving O(N) amortized time",
            "Handle duplicate elements carefully using strict inequality on one side and non-strict on the other",
        ],
        "follow_up_tree": {
            "duplicate": "Why could duplicate values cause double-counting in subarray contribution problems if both boundaries use strict < or >?",
            "amortized": "Even with a while loop inside a for loop, justify why total runtime is O(N) and not O(N^2).",
            "default": "How would you modify the monotonic stack for a circular array?",
            "deeper": "Could you solve Largest Rectangle in Histogram with the exact same invariant?",
        },
    },
    {
        "id": "iv-dsa-dp-memo-tab",
        "round_type": "coding",
        "topics": ["Dynamic Programming", "Arrays", "Optimization"],
        "difficulty": "Medium",
        "prompt": (
            "Compare top-down memoization vs bottom-up tabulation in Dynamic Programming, "
            "and explain how you optimize space when transitions only depend on the previous row."
        ),
        "key_points": [
            "Top-down uses recursion + cache (memoization) and only computes reachable subproblems",
            "Bottom-up iterates iteratively in topological state order avoiding recursion stack overflow",
            "Rolling 1D array or two variables reduces O(N*M) space to O(M) or O(1) when dependency is local",
            "Identify overlapping subproblems and optimal substructure before choosing DP over greedy",
        ],
        "follow_up_tree": {
            "rolling": "When overwriting a 1D DP array in place, why does iteration direction (left-to-right vs right-to-left) matter in 0/1 knapsack vs unbounded knapsack?",
            "greedy": "Give an example where a greedy choice fails and forces you to formulate a DP state instead.",
            "default": "How do you reconstruct the actual optimal path rather than just the numeric optimal value?",
            "deeper": "What risks arise with Python recursion limits in deep top-down DP?",
        },
    },

    # ---- SYSTEM DESIGN & CS FUNDAMENTALS ----
    {
        "id": "iv-sd-rate-limiter",
        "round_type": "system_design",
        "topics": ["System Design", "Caching", "Redis", "Concurrency"],
        "difficulty": "Hard",
        "prompt": (
            "Design a distributed API Rate Limiter for a multi-region backend. "
            "Which algorithm would you pick, where do counters live, and how do you handle race conditions?"
        ),
        "key_points": [
            "Choose Token Bucket or Sliding Window Log/Counter depending on burst tolerance vs strict accuracy",
            "Store low-latency shared counters in Redis keyed by user ID, API key, or IP",
            "Use Redis Lua scripts or atomic INCR + EXPIRE transactions to prevent check-then-act race conditions",
            "Return HTTP 429 Too Many Requests with Retry-After / X-RateLimit headers and fail-open fallback",
        ],
        "follow_up_tree": {
            "race": "Why isn't a plain Redis GET followed by SET safe under concurrent requests, and how does a Lua script fix it?",
            "token bucket": "Compare Token Bucket against Fixed Window Counter at minute boundaries (burst spike problem).",
            "redis": "What should happen to API availability if the Redis cluster temporarily becomes unreachable (fail-open vs fail-closed)?",
            "default": "How do you sync rate-limit state across multiple geographic regions without adding cross-region latency to every request?",
            "deeper": "How would you implement tiered limits (e.g., 10 req/sec AND 1000 req/day) cleanly?",
        },
    },
    {
        "id": "iv-sd-kv-cache",
        "round_type": "system_design",
        "topics": ["Object-Oriented Design", "Caching", "Concurrency", "Design Patterns"],
        "difficulty": "Medium",
        "prompt": (
            "How would you design a thread-safe In-Memory Key-Value Cache supporting TTL expiration and LRU eviction?"
        ),
        "key_points": [
            "Combine a Hash Map for O(1) key lookup with a Doubly Linked List for O(1) recency promotion and eviction",
            "Store expiration timestamps per entry and combine lazy deletion on read with background active expiration",
            "Protect concurrent mutations with fine-grained locking (striped locks / ReadWriteLock) rather than one global lock",
            "Separate storage, eviction policy (Strategy pattern: LRU/LFU), and expiration interfaces cleanly",
        ],
        "follow_up_tree": {
            "doubly linked": "Why do we need a doubly linked list instead of a singly linked list for O(1) eviction?",
            "lock": "If reads make up 95% of traffic, how do you avoid lock contention on every cache hit?",
            "ttl": "What memory leak occurs if you only evict expired keys lazily on get(), and how do you fix it?",
            "default": "How would you swap LRU for LFU without rewriting the public cache API?",
            "deeper": "What happens if the cache scales beyond one machine's RAM (consistent hashing)?",
        },
    },
    {
        "id": "iv-sd-dbms-acid",
        "round_type": "system_design",
        "topics": ["DBMS", "SQL", "Indexing", "Transactions"],
        "difficulty": "Medium",
        "prompt": (
            "Explain ACID properties in relational databases, how B-Tree indexes speed up queries "
            "while slowing writes, and how isolation levels prevent dirty or phantom reads."
        ),
        "key_points": [
            "ACID stands for Atomicity, Consistency, Isolation, and Durability (implemented via WAL/redo/undo logs)",
            "B-Tree / B+Tree indexes reduce lookup from O(N) full scan to O(log N) disk/page reads, while inserts/updates must rebalance index pages",
            "Isolation levels (Read Committed, Repeatable Read, Serializable) trade concurrency for anomaly protection",
            "MVCC (Multi-Version Concurrency Control) lets readers see consistent snapshots without blocking writers",
        ],
        "follow_up_tree": {
            "b-tree": "Why do relational databases favor B+Trees over binary search trees or hash indexes for range queries?",
            "isolation": "What is the difference between a non-repeatable read and a phantom read, and how does MVCC or gap locking solve them?",
            "wal": "How does Write-Ahead Logging (WAL) guarantee Durability without flushing random data pages on every commit?",
            "default": "When can adding a composite index (A, B) still leave a query on column B doing a full table scan?",
            "deeper": "How do you diagnose and resolve a deadlock between two concurrent SQL transactions?",
        },
    },
    {
        "id": "iv-sd-os-deadlock",
        "round_type": "system_design",
        "topics": ["Operating Systems", "Concurrency", "Threads"],
        "difficulty": "Easy",
        "prompt": (
            "What are the four Coffman conditions for deadlock in multi-threaded systems, "
            "and how do production services prevent deadlocks in practice?"
        ),
        "key_points": [
            "Four conditions: Mutual Exclusion, Hold and Wait, No Preemption, Circular Wait",
            "Breaking Circular Wait via global lock ordering is the cleanest prevention strategy",
            "Use timed tryLock / lock timeouts with backoff or atomic lock-free primitives",
            "Contrast processes vs threads (shared address space vs isolated virtual memory)",
        ],
        "follow_up_tree": {
            "circular": "Show how strict lock acquisition ordering prevents deadlock when transferring money between two accounts A and B.",
            "livelock": "How does livelock differ from deadlock when threads retry after lock timeouts?",
            "virtual memory": "Why is a context switch between processes more expensive than between threads in the same process?",
            "default": "Compare Mutexes vs Semaphores vs Condition Variables for producer-consumer synchronization.",
            "deeper": "How does priority inversion occur and how does priority inheritance mitigate it?",
        },
    },

    # ---- CORE CS FUNDAMENTALS: DBMS, OOP, OS, COMPUTER NETWORKS ----
    {
        "id": "iv-dbms-normalization",
        "round_type": "system_design",
        "category": "DBMS",
        "topics": ["DBMS", "Normalization", "Schema Design"],
        "difficulty": "Medium",
        "prompt": (
            "Explain database normalization in relational DBMS. How do 1NF, 2NF, 3NF, and BCNF differ "
            "in terms of keys and functional dependencies, and when would you intentionally denormalize?"
        ),
        "key_points": [
            "1NF eliminates repeating groups and ensures atomic column values",
            "2NF eliminates partial dependencies where non-prime attributes depend on only part of a composite candidate key",
            "3NF eliminates transitive dependencies where non-prime attributes depend on other non-prime attributes",
            "BCNF requires every determinant to be a superkey; denormalization trades extra storage/write complexity for fewer joins on read-heavy workloads",
        ],
        "follow_up_tree": {
            "2nf": "In 2NF, why does a partial dependency only arise when a table has a composite primary key?",
            "transitive": "Give a concrete table example with a transitive dependency that satisfies 2NF but violates 3NF.",
            "bcnf": "Where can a table satisfy 3NF yet fail BCNF, and what update anomaly remains?",
            "default": "If your analytics dashboard joins 6 normalized tables on every page load, how would you denormalize safely without silent data drift?",
            "deeper": "Compare read-time materialized views against write-time denormalized summary tables.",
        },
    },
    {
        "id": "iv-os-process-thread-vm",
        "round_type": "system_design",
        "category": "Operating Systems",
        "topics": ["Operating Systems", "Threads", "Virtual Memory"],
        "difficulty": "Medium",
        "prompt": (
            "What is the fundamental difference between a process and a thread? Which OS resources are shared "
            "between threads vs private to each thread, and why are process context switches costlier?"
        ),
        "key_points": [
            "Threads within a process share heap memory, code segment, global/static data, and open file descriptors",
            "Each thread keeps its own private stack, program counter (PC), CPU registers, and thread-local state",
            "Process context switch requires flushing/switching page tables and invalidating TLB entries, unlike intra-process thread switch",
            "Shared address space enables fast IPC via memory but introduces race conditions requiring mutexes or atomics",
        ],
        "follow_up_tree": {
            "shared": "Why must each thread have its own call stack even though it shares the heap?",
            "tlb": "What happens to the Translation Lookaside Buffer (TLB) during a context switch across two different processes?",
            "race": "If two threads increment the same counter without a lock, trace at the CPU instruction level how an update gets lost.",
            "default": "Explain how virtual memory page tables and page faults allow a process to use more address space than physical RAM.",
            "deeper": "Under heavy memory pressure, what causes thrashing and how does working-set scheduling prevent it?",
        },
    },
    {
        "id": "iv-cn-tcp-congestion-tls",
        "round_type": "system_design",
        "category": "Computer Networks",
        "topics": ["Computer Networks", "TCP/IP", "HTTPS & TLS"],
        "difficulty": "Medium",
        "prompt": (
            "Walk through what happens at the network and transport layers when a browser calls an HTTPS API: "
            "cover DNS, the TCP 3-way handshake vs UDP, TLS, and how TCP congestion control avoids overwhelming the network."
        ),
        "key_points": [
            "DNS resolves domain name to IP via recursive resolver and hierarchy/caches; TCP runs SYN, SYN-ACK, ACK 3-way handshake",
            "TCP guarantees ordered, reliable byte streams using sequence numbers and ACKs; UDP offers connectionless low-overhead datagrams",
            "TLS handshake verifies server certificate chain and negotiates shared symmetric session keys for encryption",
            "TCP congestion control uses slow start, congestion avoidance (AIMD), cwnd windowing, and fast retransmit on duplicate ACKs",
        ],
        "follow_up_tree": {
            "congestion": "Distinguish TCP flow control (rwnd) from congestion control (cwnd) — what limits sending rate at any moment?",
            "tls": "Why does TLS use asymmetric cryptography during the handshake and symmetric encryption (AES/ChaCha20) for payload traffic?",
            "udp": "Why do real-time voice/video calls or DNS queries prefer UDP over TCP?",
            "default": "What causes head-of-line blocking in TCP/HTTP1.1, and how do HTTP/2 or QUIC (HTTP/3) improve it?",
            "deeper": "If a server receives a SYN flood, what kernel mechanism (SYN cookies) prevents connection table exhaustion?",
        },
    },
    {
        "id": "iv-oop-principles-dispatch",
        "round_type": "system_design",
        "category": "OOP",
        "topics": ["OOP", "Design Patterns", "SOLID"],
        "difficulty": "Medium",
        "prompt": (
            "Explain runtime polymorphism and dynamic dispatch under the hood, compare composition vs inheritance "
            "with a concrete example, and describe how SOLID principles help keep backend services maintainable."
        ),
        "key_points": [
            "Runtime polymorphism dispatches overridden methods via dynamic vtable/type lookup rather than static compile-time binding",
            "Composition delegates behavior through interfaces avoiding fragile base class coupling and diamond ambiguity",
            "SOLID principles: Single Responsibility, Open/Closed, Liskov Substitution, Interface Segregation, Dependency Inversion",
            "Dependency Inversion injects abstractions instead of concrete implementations for testability and swapping providers",
        ],
        "follow_up_tree": {
            "liskov": "Give a real example (like Square extending Rectangle) that compiles cleanly yet violates Liskov Substitution Principle.",
            "composition": "When is inheritance genuinely preferable to composition, and when does inheritance become brittle?",
            "vtable": "How does a virtual method table (vtable) work in memory when calling a method through a base-class reference?",
            "default": "How do Strategy and Factory patterns apply Open/Closed and Dependency Inversion in a payment or notification system?",
            "deeper": "Compare interface abstraction vs abstract base class with shared state in large codebases.",
        },
    },

    # ---- PROJECT DEEP-DIVE ----
    {
        "id": "iv-proj-architecture",
        "round_type": "project",
        "topics": ["Architecture", "Debugging", "Performance"],
        "difficulty": "Medium",
        "prompt": (
            "Pick a core technical project you built. Walk through its architecture, one non-obvious bottleneck "
            "or bug you hit in development/production, and the trade-offs behind your chosen design."
        ),
        "key_points": [
            "Clearly defines problem scope, components, data flow, and tech stack choices",
            "Identifies a concrete bottleneck, failure mode, or bug with root cause analysis",
            "Explains trade-offs (latency vs consistency, caching vs freshness, cost vs accuracy)",
            "Quantifies measurable impact or what they would redesign at 10x scale",
        ],
        "follow_up_tree": {
            "bottleneck": "How did you measure or reproduce that bottleneck, and what alternatives did you reject?",
            "trade-off": "If traffic grew 10x tomorrow, which single component in that architecture would break first?",
            "default": "What metrics or logging did you put in place to verify your fix actually improved reliability?",
            "deeper": "How would you write an automated integration test to prevent that regression?",
        },
    },

    # ---- BEHAVIORAL / LEADERSHIP / HR ----
    {
        "id": "iv-beh-conflict",
        "round_type": "behavioral",
        "topics": ["Ownership", "Collaboration", "Conflict Resolution"],
        "difficulty": "Medium",
        "prompt": (
            "Tell me about a time you disagreed with a teammate or mentor on a technical approach or deadline. "
            "Walk through it using Situation, Task, Action, and Result."
        ),
        "key_points": [
            "Sets concrete Situation and personal Task/responsibility without blaming others",
            "Describes objective Actions taken (data, prototype, benchmark, active listening)",
            "Explains how alignment was reached respectfully (disagree and commit or compromise)",
            "States measurable Result and what was learned for future teamwork",
        ],
        "follow_up_tree": {
            "result": "What was the concrete measurable outcome, and what would you do differently next time?",
            "data": "What objective evidence or trade-off analysis did you bring to resolve the disagreement?",
            "default": "What if your proposed approach had been overruled — how would you have ensured execution succeeded?",
            "deeper": "How did that experience change how you communicate design decisions early?",
        },
    },
    {
        "id": "iv-beh-ownership",
        "round_type": "behavioral",
        "topics": ["Ownership", "Bias for Action", "Deliver Results"],
        "difficulty": "Easy",
        "prompt": (
            "Describe a time you had to take ownership of an ambiguous problem or tight deadline with incomplete requirements. "
            "How did you unblock yourself and deliver?"
        ),
        "key_points": [
            "Identifies ambiguity or gap outside immediate comfort zone",
            "Takes proactive steps (clarifying assumptions, scoping MVP, mitigating risks early)",
            "Communicates status/risks transparently to stakeholders",
            "Delivers a verifiable result and reflects on lessons learned",
        ],
        "follow_up_tree": {
            "ambiguous": "Which specific assumptions did you validate first before building the full solution?",
            "result": "How did you measure whether the final delivery actually solved the user's or team's need?",
            "default": "What risk did you deliberately choose to accept to hit the deadline?",
            "deeper": "How did you pay down any shortcuts taken after shipping?",
        },
    },
]


class InterviewQuestionBank:
    """Provides structured interview questions with key_points and follow-up trees for any company & round."""

    @classmethod
    def normalize_round_type(cls, raw_round_type: str | None, round_name: str | None, category: str | None = None) -> str:
        cat = (category or "").lower().strip()
        if cat:
            if cat in ("dsa", "coding", "algorithms"):
                return "coding"
            if cat in ("technical project discussion", "project"):
                return "project"
            if cat in ("oop", "dbms", "operating systems", "computer networks", "core cs fundamentals", "system design"):
                return "system_design"
            if cat in ("mixed technical interview", "mixed"):
                return "mixed"
        name = (round_name or "").lower()
        rt = (raw_round_type or "").lower()
        if any(k in name for k in ["behavioral", "bar raiser", "hr", "cultural", "values", "leadership", "manager", "aa (", "as appropriate"]):
            return "behavioral"
        if rt == "behavioral":
            return "behavioral"
        if any(k in name for k in ["system design", "lld", "hld", "architecture", "object-oriented", "cs fundamentals", "distributed", "dbms", "operating systems"]):
            return "system_design"
        if rt == "system_design":
            return "system_design"
        return "coding"

    @classmethod
    def get_curated_by_id(cls, q_id: str) -> dict[str, Any] | None:
        for q in CURATED_INTERVIEW_QUESTIONS:
            if q["id"] == q_id:
                return q
        return None

    @classmethod
    def build_company_round_pool(
        cls,
        company_id: str | None,
        company_name: str,
        round_info: dict[str, Any] | None,
        category: str | None = None,
        company_intel: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """
        Builds a rich pool of questions grounded in the company's specific round (`hiring_stages`)
        plus retrieved Company Intelligence (`topic_profile`, `approved_experiences`),
        enriched with testable `key_points[]`, `follow_up_tree`, and Judge0 `coding_problem_id`s.
        Supports category-focused interviews (DSA, OOP, DBMS, OS, CN, Core CS, Project, Mixed).
        """
        round_type = cls.normalize_round_type(
            (round_info or {}).get("round_type"),
            (round_info or {}).get("round_name"),
            category=category,
        )
        cat_lower = (category or "").lower().strip()
        round_difficulty = (round_info or {}).get("difficulty", "Medium")
        intel_topics = list((company_intel or {}).get("top_topics") or [])
        round_topics = list((round_info or {}).get("topics") or intel_topics or ["Algorithms", "Problem Solving"])
        raw_questions = (round_info or {}).get("questions") or []
        what_is_asked = (round_info or {}).get("what_is_asked") or ""

        pool: list[dict[str, Any]] = []

        # 1. Convert the company's curated round questions into structured interactive interview items
        for idx, q_text in enumerate(raw_questions[:3]):
            clean_title = re.sub(rf"^{re.escape(company_name)}:\s*", "", str(q_text)).strip()
            q_slug = hashlib.md5(f"{company_id}:{round_type}:{clean_title}".encode()).hexdigest()[:10]
            topic_str = ", ".join(round_topics[:3])

            if round_type == "behavioral":
                pool.append({
                    "id": f"comp-{q_slug}",
                    "round_type": "behavioral",
                    "topics": round_topics[:3],
                    "difficulty": round_difficulty,
                    "criteria_tags": ["Situation & Task", "Individual Action", "Quantified Result", "Reflection"],
                    "prompt": (
                        f"Tell me about a real situation you faced around \"{clean_title}\". "
                        f"Walk me through the context, what actions you personally took, and what resulted."
                    ),
                    "key_points": [
                        f"Clearly sets context (Situation & personal Task) aligned with {topic_str}",
                        "Explains specific individual Actions ('I' rather than vague 'we') and decision trade-offs",
                        "Demonstrates ownership, engineering judgment, or teamwork",
                        "Concludes with quantifiable Result and reflection/learning",
                    ],
                    "follow_up_tree": {
                        "action": "What specific alternative did you consider before taking that action, and why did you choose your path?",
                        "result": "How did you measure the impact quantitatively, and what feedback did you get?",
                        "ownership": "Where did you step up beyond your defined responsibilities in that situation?",
                        "default": "Looking back, what would you handle differently if a similar situation came up today?",
                        "deeper": "How did that experience change how you collaborate with teammates going forward?",
                    },
                })
            elif round_type == "system_design":
                pool.append({
                    "id": f"comp-{q_slug}",
                    "round_type": "system_design",
                    "topics": round_topics[:3],
                    "difficulty": round_difficulty,
                    "criteria_tags": ["API & Contracts", "Data Model", "Concurrency", "Scalability & Trade-offs"],
                    "prompt": (
                        f"Let's design a system for: {clean_title}. "
                        f"Start by clarifying core requirements, your API or class interfaces, data model, and key scalability or concurrency trade-offs."
                    ),
                    "key_points": [
                        "Defines functional & non-functional requirements, core entities, or clean API/class contracts",
                        f"Applies relevant {topic_str} principles (modular abstractions, caching, or indexing)",
                        "Addresses bottlenecks, concurrency/race conditions, or failure recovery",
                        "Justifies storage/eviction/consistency trade-offs clearly",
                    ],
                    "follow_up_tree": {
                        "api": "Which core entities, interfaces, or database schema tables would you define first?",
                        "concurrency": "How do you prevent race conditions or duplicate writes under heavy concurrent load?",
                        "bottleneck": "Where is the single biggest read/write bottleneck at 10x traffic, and how do caching or partitioning help?",
                        "default": "How does your design handle node failures or stale cache state without losing consistency?",
                        "deeper": "What monitoring metrics or SLAs would you track once this component goes live?",
                    },
                })
            else:
                # Technical / DSA Interview (detailed prompt grounded in role + round focus, no company name leaks)
                pool.append({
                    "id": f"comp-{q_slug}",
                    "round_type": "coding",
                    "topics": round_topics[:3],
                    "difficulty": round_difficulty,
                    "criteria_tags": ["Optimal Approach", "Time Complexity", "Space Complexity", "Edge Cases"],
                    "prompt": (
                        f"Let's tackle a detailed problem: \"{clean_title}\".\n\n"
                        f"Walk through how you would model the inputs and outputs, start from a working baseline if needed, "
                        f"and then optimize it using {topic_str}. Make sure to cover boundary conditions (empty inputs, duplicates, large scale) "
                        f"and justify both worst-case time complexity and auxiliary space complexity."
                    ),
                    "key_points": [
                        "Clarifies input constraints and boundary/edge cases (empty input, duplicates, skewed data)",
                        f"Identifies an optimal strategy using {topic_str} instead of brute force",
                        "Explains correctness invariant step by step",
                        "States accurate Big-O time complexity and auxiliary space complexity",
                    ],
                    "follow_up_tree": {
                        "edge": "Which boundary cases (empty input, single element, negative/duplicate values) could break a naive solution?",
                        "optimal": "Can you reduce the brute-force time complexity further using sorting, hashing, or a stack/tree structure?",
                        "complexity": "Justify both the worst-case time complexity and extra space (including recursion stack).",
                        "default": "How would your approach adapt if the input streamed in dynamically or didn't fit in memory?",
                        "deeper": "Walk through a dry run on a small custom input to verify your logic.",
                    },
                })

        # 2. Add matching curated depth questions filtered by configured category when specified
        if cat_lower in ("oop", "dbms", "operating systems", "computer networks"):
            for q in CURATED_INTERVIEW_QUESTIONS:
                q_cat = (q.get("category") or "").lower()
                q_topics = {t.lower() for t in (q.get("topics") or [])}
                if cat_lower == q_cat or cat_lower in q_topics or (cat_lower == "oop" and "object-oriented design" in q_topics):
                    pool.append(q)
            for q in CURATED_INTERVIEW_QUESTIONS:
                if q not in pool and q["round_type"] in ("system_design", "project"):
                    pool.append(q)
        elif cat_lower == "core cs fundamentals":
            for q in CURATED_INTERVIEW_QUESTIONS:
                if q.get("category") in ("DBMS", "Operating Systems", "Computer Networks", "OOP") or q["round_type"] == "system_design":
                    pool.append(q)
        elif cat_lower in ("technical project discussion", "project"):
            for q in CURATED_INTERVIEW_QUESTIONS:
                if q["round_type"] in ("project", "system_design"):
                    pool.append(q)
        elif round_type == "mixed":
            pool.extend(CURATED_INTERVIEW_QUESTIONS)
        else:
            for q in CURATED_INTERVIEW_QUESTIONS:
                if q["round_type"] == round_type or (round_type == "coding" and q["round_type"] in ("coding", "project")):
                    pool.append(q)
                elif round_type == "system_design" and q["round_type"] == "project":
                    pool.append(q)
                elif round_type == "behavioral" and q["round_type"] == "project":
                    pool.append(q)

        # Ensure coding problems are available when round reaches CODING_Q
        return pool

    @classmethod
    def pick_coding_problem(
        cls,
        company_id: str | None,
        topics: list[str] | None = None,
        difficulty: str = "Medium",
        exclude_ids: list[str] | None = None,
        bkt_mastery: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """
        Deterministically selects the highest-priority unseen coding problem driven by
        company intelligence relevance, BKT mastery gaps, and target difficulty.
        """
        all_problems = CodingBank.get_all()
        if not all_problems:
            raise ValueError("CodingBank is empty")

        excluded = set(exclude_ids or [])
        candidates = [p for p in all_problems if p.id not in excluded]
        if not candidates:
            candidates = all_problems

        cid = (company_id or "").lower()
        topic_list = [t.lower() for t in (topics or [])]
        bkt_lower = {k.lower(): float(v) for k, v in (bkt_mastery or {}).items()}

        scored: list[tuple[float, str, Any]] = []
        for p in candidates:
            s = 0.0
            if cid and cid in [c.lower() for c in p.companies]:
                s += 5.0
            p_topics = [t.lower() for t in p.topics]
            for pt in p_topics:
                if pt in topic_list:
                    # Earlier priority company topics weigh more
                    pos = topic_list.index(pt)
                    s += max(1.5, 4.0 - pos * 0.5)
                # BKT mastery weighting: target lower mastery topics, de-prioritize already mastered topics
                matched_probs = [
                    prob
                    for bk, prob in bkt_lower.items()
                    if pt == bk or pt in bk or bk in pt
                ]
                if matched_probs:
                    min_p = min(matched_probs)
                    if min_p < 0.65:
                        s += (0.75 - min_p) * 4.5
                    elif min_p >= 0.80:
                        s -= 0.8
            if p.difficulty.lower() == difficulty.lower():
                s += 1.5
            scored.append((s, p.id, p))

        scored.sort(key=lambda x: (-x[0], x[1]))
        chosen = scored[0][2]
        from app.routers.recommendations import _default_starter_code

        merged_starter = {**_default_starter_code(chosen.title), **(chosen.starter_code or {})}
        return {
            "id": chosen.id,
            "title": chosen.title,
            "difficulty": chosen.difficulty,
            "topics": chosen.topics,
            "description": chosen.description,
            "constraints": chosen.constraints,
            "starter_code": merged_starter,
            "visible_test_cases": [tc.model_dump() for tc in chosen.visible_test_cases],
        }

