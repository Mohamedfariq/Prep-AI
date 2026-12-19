"""
Module 4: Curated Core CS Fundamentals Question Bank.
High-frequency multiple-choice questions for OA rounds covering:
Operating Systems, DBMS, Computer Networks, and Object-Oriented Programming.
"""

import random
from pydantic import BaseModel


class CSQuestion(BaseModel):
    id: str
    section: str = "cs_mcq"
    topic: str  # Operating Systems, DBMS, Computer Networks, OOP
    difficulty: str  # Easy, Medium, Hard
    question: str
    options: list[str]
    correct_index: int
    explanation: str


CURATED_CS_MCQS: list[dict] = [
    # Operating Systems
    {
        "id": "cs-os-deadlock-conditions",
        "topic": "Operating Systems",
        "difficulty": "Easy",
        "question": "Which of the following is NOT one of Coffman's four necessary conditions for a deadlock to occur?",
        "options": [
            "Preemption of allocated resources by high-priority processes",
            "Mutual Exclusion",
            "Hold and Wait",
            "Circular Wait",
        ],
        "correct_index": 0,
        "explanation": "The four Coffman conditions are: Mutual Exclusion, Hold and Wait, No Preemption, and Circular Wait. If preemption is allowed, deadlocks cannot persist.",
    },
    {
        "id": "cs-os-thrashing",
        "topic": "Operating Systems",
        "difficulty": "Medium",
        "question": "What is 'thrashing' in the context of operating systems and virtual memory?",
        "options": [
            "A situation where the CPU spends more time paging (swapping pages in and out) than executing user instructions",
            "A security attack that floods the kernel with invalid system calls",
            "The simultaneous crash of all I/O peripheral controllers",
            "The rapid corruption of the master boot record",
        ],
        "correct_index": 0,
        "explanation": "Thrashing occurs when the system lacks sufficient physical frames to accommodate the working sets of active processes, causing the OS to spend more time swapping pages than executing code.",
    },
    {
        "id": "cs-os-process-vs-thread",
        "topic": "Operating Systems",
        "difficulty": "Easy",
        "question": "What resource is typically NOT shared between multiple threads belonging to the same process?",
        "options": [
            "Execution Stack and CPU Registers",
            "Heap Memory",
            "Open File Descriptors",
            "Code / Text Segment",
        ],
        "correct_index": 0,
        "explanation": "Threads within the same process share the code segment, data/heap segment, and OS resources (files, sockets). However, each thread maintains its own independent call stack, program counter (PC), and CPU register set.",
    },
    {
        "id": "cs-os-virtual-memory",
        "topic": "Operating Systems",
        "difficulty": "Medium",
        "question": "In a paged virtual memory architecture, what is the role of the Translation Lookaside Buffer (TLB)?",
        "options": [
            "A high-speed associative hardware cache for mapping virtual page numbers to physical frame numbers",
            "A buffer in RAM that stores compressed disk swap files",
            "A queue holding processes waiting for context switching",
            "A register holding the base address of the inverted page table",
        ],
        "correct_index": 0,
        "explanation": "The TLB is a dedicated hardware MMU cache that stores recent virtual-to-physical address translations, eliminating memory lookup overhead for page table traversal on cache hits.",
    },

    # DBMS
    {
        "id": "cs-dbms-acid-isolation",
        "topic": "DBMS",
        "difficulty": "Medium",
        "question": "In relational database transactions, which isolation level prevents Dirty Reads and Non-Repeatable Reads, but may still permit Phantom Reads under the ANSI SQL standard?",
        "options": [
            "Repeatable Read",
            "Read Committed",
            "Read Uncommitted",
            "Serializable",
        ],
        "correct_index": 0,
        "explanation": "Under the ANSI SQL-92 isolation levels, Repeatable Read guarantees no dirty reads and no non-repeatable reads. Phantom reads are only guaranteed to be prevented in Serializable isolation (or via MVCC snapshot isolation in modern engines like PostgreSQL).",
    },
    {
        "id": "cs-dbms-indexing-btree",
        "topic": "DBMS",
        "difficulty": "Medium",
        "question": "Why are B+ Trees predominantly preferred over Hash Indexes for primary database storage engines?",
        "options": [
            "B+ Trees support efficient range queries (e.g. BETWEEN, >, <) and sorted order traversals via leaf node pointers",
            "B+ Trees consume zero disk memory during insertion",
            "Hash indexes cannot handle integer primary keys",
            "B+ Trees provide O(1) worst-case lookup time compared to Hash tables",
        ],
        "correct_index": 0,
        "explanation": "Hash indexes only support point lookups (equality =). B+ Trees keep keys sorted and link all leaf nodes in a doubly-linked chain, enabling fast range scans in O(log N + K).",
    },
    {
        "id": "cs-dbms-normalization-3nf",
        "topic": "DBMS",
        "difficulty": "Hard",
        "question": "A relational table is in Third Normal Form (3NF) if and only if it is in 2NF and:",
        "options": [
            "Every non-prime attribute is non-transitively dependent on every candidate key",
            "All multivalued dependencies are eliminated",
            "Every determinant is a superkey (BCNF condition)",
            "Every attribute has an atomic domain only",
        ],
        "correct_index": 0,
        "explanation": "3NF requires being in 2NF and having no transitive functional dependencies of non-prime attributes on candidate keys (i.e., for X -> Y, either X is a superkey or Y is a prime attribute).",
    },

    # Computer Networks
    {
        "id": "cs-cn-tcp-handshake",
        "topic": "Computer Networks",
        "difficulty": "Easy",
        "question": "What is the correct sequence of control packets exchanged during a standard TCP connection establishment?",
        "options": [
            "SYN → SYN-ACK → ACK",
            "SYN → ACK → SYN-ACK",
            "ACK → SYN → ACK-ACK",
            "RST → SYN → ACK",
        ],
        "correct_index": 0,
        "explanation": "The 3-way TCP handshake begins with the client sending SYN, the server responding with SYN-ACK, and the client acknowledging with ACK.",
    },
    {
        "id": "cs-cn-dns-hierarchy",
        "topic": "Computer Networks",
        "difficulty": "Medium",
        "question": "When resolving a domain name like 'api.prepai.dev', which server is queried first after the local recursive resolver cache misses?",
        "options": [
            "Root Name Server",
            "Authoritative DNS Server for dev",
            "Top-Level Domain (TLD) Server for .dev",
            "Second-Level Domain Name Server",
        ],
        "correct_index": 0,
        "explanation": "Upon a cache miss, the recursive resolver starts from the DNS root zone (Root Name Server), which redirects to the .dev TLD nameserver, which directs to the authoritative nameserver for prepai.dev.",
    },
    {
        "id": "cs-cn-osi-layers",
        "topic": "Computer Networks",
        "difficulty": "Easy",
        "question": "At which layer of the OSI model do Routers primarily operate to forward packets based on logical IP addressing?",
        "options": [
            "Network Layer (Layer 3)",
            "Data Link Layer (Layer 2)",
            "Transport Layer (Layer 4)",
            "Physical Layer (Layer 1)",
        ],
        "correct_index": 0,
        "explanation": "Routers inspect Layer 3 IP headers and use routing tables to forward packets across different subnets. Switches primarily operate at Layer 2 (MAC addresses).",
    },

    # Object-Oriented Programming & System Design
    {
        "id": "cs-oop-solid-liskov",
        "topic": "OOP",
        "difficulty": "Medium",
        "question": "Which SOLID design principle asserts that objects of a superclass should be replaceable with objects of a subclass without breaking application correctness?",
        "options": [
            "Liskov Substitution Principle (LSP)",
            "Single Responsibility Principle (SRP)",
            "Interface Segregation Principle (ISP)",
            "Dependency Inversion Principle (DIP)",
        ],
        "correct_index": 0,
        "explanation": "Liskov Substitution Principle (LSP), formulated by Barbara Liskov, requires subclasses to honor the behavioral contracts and invariants established by their base classes.",
    },
    {
        "id": "cs-sys-cap-theorem",
        "topic": "OOP",
        "difficulty": "Medium",
        "question": "According to Brewer's CAP Theorem, when an unavoidable network partition (P) occurs in a distributed system, the system must trade off between:",
        "options": [
            "Consistency and Availability",
            "Throughput and Latency",
            "Concurrency and Atomicity",
            "Scalability and Fault Tolerance",
        ],
        "correct_index": 0,
        "explanation": "CAP states that in the event of a network partition (P), a distributed system must choose between guaranteeing Consistency (rejecting writes that cannot be synced) or Availability (accepting reads/writes that may return stale data).",
    },
]


class CSMCQBank:
    """
    Curated core CS fundamentals MCQ provider.
    """

    @classmethod
    def get_all_questions(cls) -> list[CSQuestion]:
        return [CSQuestion(**q) for q in CURATED_CS_MCQS]

    @classmethod
    def sample_questions(cls, count: int = 5, topic: str | None = None, seed: int | None = None) -> list[CSQuestion]:
        questions = [CSQuestion(**q) for q in CURATED_CS_MCQS]
        if topic:
            filtered = [q for q in questions if q.topic.lower() == topic.lower()]
            if filtered:
                questions = filtered

        rng = random.Random(seed)
        sample_count = min(count, len(questions))
        return rng.sample(questions, sample_count)
