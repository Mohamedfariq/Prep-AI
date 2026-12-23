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
    topic: str  # Operating Systems, DBMS, Computer Networks, OOP, Languages
    topic_id: str | None = None
    category: str = "CS Fundamentals"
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
    # Concurrency & Synchronization
    {
        "id": "cs-conc-mutex-semaphore",
        "topic": "Concurrency & Deadlocks",
        "topic_id": "concurrency-sync",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "What is the fundamental behavioral difference between a binary mutex lock and a counting semaphore?",
        "options": [
            "A mutex enforces strict ownership so only the locking thread may unlock it, whereas any thread can signal a semaphore",
            "A semaphore can only synchronize processes across separate machines",
            "A mutex allows multiple concurrent writers inside the critical section",
            "Semaphores require busy-waiting whereas mutexes cannot block",
        ],
        "correct_index": 0,
        "explanation": "A mutex has strict thread ownership (acquire and release must happen on the same thread), whereas a semaphore acts as a signaling counter usable across producer/consumer threads.",
    },
    {
        "id": "cs-conc-race-aba",
        "topic": "Concurrency & Deadlocks",
        "topic_id": "concurrency-sync",
        "category": "CS Fundamentals",
        "difficulty": "Hard",
        "question": "How is the ABA problem typically mitigated in lock-free compare-and-swap (CAS) algorithms?",
        "options": [
            "Pairing the pointer/value with a monotonically increasing version tag (double-width CAS / tagged pointers)",
            "Replacing atomic instructions with recursive user-space mutexes",
            "Disabling CPU instruction caching globally",
            "Spawning a watchdog thread that sleeps between CAS attempts",
        ],
        "correct_index": 0,
        "explanation": "Attaching a monotonic version counter alongside the reference detects intermediate modifications even when the observed value reverts from A to B and back to A.",
    },
    {
        "id": "cs-conc-deadlock-avoid",
        "topic": "Concurrency & Deadlocks",
        "topic_id": "concurrency-sync",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "In multi-threaded systems acquiring locks L1 and L2, which lightweight locking convention prevents circular wait deadlocks?",
        "options": [
            "Enforcing a strict global lock acquisition ordering across all threads",
            "Calling yield() inside every catch block",
            "Using spinlocks instead of OS mutexes",
            "Increasing thread stack size to avoid preemption",
        ],
        "correct_index": 0,
        "explanation": "Acquiring multiple locks in a deterministic total order breaks the Circular Wait condition cleanly.",
    },
    # DBMS & Transactions/Indexing
    {
        "id": "cs-dbms-er-keys",
        "topic": "DBMS",
        "topic_id": "dbms-core",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "What distinguishes a Candidate Key from a Super Key in relational database schema design?",
        "options": [
            "A Candidate Key is a minimal Super Key with no redundant attributes",
            "A Super Key cannot include nullable attributes whereas a Candidate Key can",
            "A Candidate Key can only contain one attribute while a Super Key must be composite",
            "A Super Key references another table's primary key",
        ],
        "correct_index": 0,
        "explanation": "Every candidate key is a super key, and it is minimal—removing any attribute from it destroys the uniqueness property.",
    },
    {
        "id": "cs-tx-wal",
        "topic": "Transactions & Indexing",
        "topic_id": "transactions-indexing",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "Why must relational databases flush Write-Ahead Log (WAL) records to durable storage before committing a transaction?",
        "options": [
            "To guarantee atomicity and durability on crash recovery without flushing every dirty data page immediately",
            "To eliminate the need for locks on B+ Tree index nodes",
            "To compress SQL query plans inside the buffer pool",
            "To avoid writing secondary indexes to disk altogether",
        ],
        "correct_index": 0,
        "explanation": "WAL appends sequential redo/undo log records before modifying heap pages, guaranteeing crash recovery while keeping random disk writes deferred.",
    },
    {
        "id": "cs-tx-clustered-index",
        "topic": "Transactions & Indexing",
        "topic_id": "transactions-indexing",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "Why can a relational table have at most one Clustered Index?",
        "options": [
            "A clustered index dictates the physical storage order of the actual table rows on disk",
            "Database engines reserve secondary indexes strictly for foreign keys",
            "Clustered indexes cannot store string columns",
            "Multiple clustered indexes invalidate ACID isolation levels",
        ],
        "correct_index": 0,
        "explanation": "Because table rows can only be physically ordered one way on disk pages, only one index can be the clustered index.",
    },
    # Application Protocols
    {
        "id": "cs-app-http2-multiplex",
        "topic": "Application Protocols",
        "topic_id": "application-protocols",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "How does HTTP/2 eliminate application-layer Head-of-Line (HoL) blocking that plagued HTTP/1.1?",
        "options": [
            "Multiplexing interleaved binary frames for concurrent streams over a single TCP connection",
            "Switching all HTTP requests to stateless UDP datagrams by default",
            "Requiring a dedicated TLS handshake per request",
            "Disabling response compression on JSON payloads",
        ],
        "correct_index": 0,
        "explanation": "HTTP/2 splits requests/responses into binary frames with stream IDs, allowing multiple requests to progress concurrently over one TCP socket.",
    },
    {
        "id": "cs-app-rest-idempotent",
        "topic": "Application Protocols",
        "topic_id": "application-protocols",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "Which HTTP methods are defined as idempotent according to RFC 9110?",
        "options": [
            "GET, PUT, DELETE, and HEAD",
            "POST, PUT, and PATCH",
            "Only GET and POST",
            "CONNECT and POST",
        ],
        "correct_index": 0,
        "explanation": "Repeating identical GET, HEAD, PUT, or DELETE requests leaves the server in the same state as a single execution; POST creates non-idempotent side effects.",
    },
    {
        "id": "cs-app-tls-handshake",
        "topic": "Application Protocols",
        "topic_id": "application-protocols",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "In HTTPS (TLS), why is asymmetric cryptography used during the handshake while symmetric encryption protects the data stream?",
        "options": [
            "Asymmetric keys authenticate identity and safely exchange a session key, while symmetric AES/ChaCha20 is orders of magnitude faster for bulk payload encryption",
            "Symmetric keys cannot encrypt binary HTTP bodies",
            "Asymmetric encryption is broken after 64 KB of traffic",
            "Browsers only support RSA for JSON payloads",
        ],
        "correct_index": 0,
        "explanation": "TLS uses asymmetric key exchange (ECDHE/certificates) to agree on ephemeral symmetric session keys, getting both secure key exchange and high-throughput encryption.",
    },
    # OOP Design & Design Patterns
    {
        "id": "cs-oop-vtable",
        "topic": "OOP",
        "topic_id": "oop-design",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "How is runtime polymorphism (dynamic method dispatch) typically implemented in compiled OOP languages?",
        "options": [
            "Through a per-class virtual method table (vtable) referenced via a hidden pointer in each object",
            "By copying base class source code into subclasses at runtime",
            "By resolving method names via HTTP lookups to the compiler",
            "Only through static function overloading at link time",
        ],
        "correct_index": 0,
        "explanation": "Each polymorphic object carries a vptr pointing to its concrete class's vtable of function pointers, allowing O(1) indirect dispatch.",
    },
    {
        "id": "cs-oop-comp-vs-inh",
        "topic": "OOP",
        "topic_id": "oop-design",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "Why does clean object-oriented design frequently recommend 'Composition over Inheritance'?",
        "options": [
            "Composition delegates behavior through small interfaces at runtime without tight coupling to parent implementation details",
            "Inheritance is disallowed in Java and C++ interfaces",
            "Composition automatically eliminates memory allocations",
            "Inheritance cannot override virtual methods",
        ],
        "correct_index": 0,
        "explanation": "Composition avoids the fragile base class problem and allows behaviors to be swapped dynamically via dependency injection.",
    },
    {
        "id": "cs-pat-strategy-vs-factory",
        "topic": "Design Patterns",
        "topic_id": "design-patterns",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "Which behavioral design pattern encapsulates interchangeable algorithms behind a common interface so they can vary independently from clients?",
        "options": [
            "Strategy Pattern",
            "Singleton Pattern",
            "Prototype Pattern",
            "Flyweight Pattern",
        ],
        "correct_index": 0,
        "explanation": "Strategy encapsulates a family of algorithms behind a shared contract and lets the context delegate execution to any chosen implementation at runtime.",
    },
    {
        "id": "cs-pat-observer",
        "topic": "Design Patterns",
        "topic_id": "design-patterns",
        "category": "CS Fundamentals",
        "difficulty": "Easy",
        "question": "In event-driven architectures, which pattern establishes a one-to-many dependency so dependent listeners are notified whenever a subject's state changes?",
        "options": [
            "Observer Pattern",
            "Adapter Pattern",
            "Builder Pattern",
            "Facade Pattern",
        ],
        "correct_index": 0,
        "explanation": "The Observer pattern decouples event producers (subjects) from subscribers so multiple listeners react automatically to updates.",
    },
    {
        "id": "cs-pat-singleton-dcl",
        "topic": "Design Patterns",
        "topic_id": "design-patterns",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "Why does double-checked locking in a multi-threaded lazy Singleton require `volatile` (or atomic memory ordering)?",
        "options": [
            "To prevent instruction reordering from exposing a partially constructed instance reference to another thread",
            "To force garbage collection after every method call",
            "To bypass OS scheduler preemption",
            "To share stack frames across sibling threads",
        ],
        "correct_index": 0,
        "explanation": "Without acquire/release or volatile semantics, the CPU/compiler may assign the reference before running the constructor, causing another thread to observe an uninitialized object.",
    },
    # System Design HLD
    {
        "id": "cs-sd-consistent-hash",
        "topic": "System Design",
        "topic_id": "system-design-hld",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "What key advantage does Consistent Hashing provide over `hash(key) % N` when scaling distributed caches or shards?",
        "options": [
            "Adding or removing a node only remaps approximately 1/N of keys instead of invalidating nearly the entire keyspace",
            "It eliminates network hops across availability zones",
            "It guarantees strong linearizability across disconnected clusters",
            "It compresses cached values automatically",
        ],
        "correct_index": 0,
        "explanation": "Consistent hashing places nodes and keys on a hash ring (often with virtual nodes), minimizing key movement when nodes join or leave.",
    },
    {
        "id": "cs-sd-write-back-cache",
        "topic": "System Design",
        "topic_id": "system-design-hld",
        "category": "CS Fundamentals",
        "difficulty": "Medium",
        "question": "What is the primary trade-off of a Write-Back (Write-Behind) cache compared to a Write-Through cache?",
        "options": [
            "Write-Back offers lower write latency and coalesces writes, at the risk of losing un-flushed data if the cache crashes",
            "Write-Back slows down reads by writing synchronously to replicas",
            "Write-Through loses data on normal power-off",
            "Write-Back cannot support TTL eviction",
        ],
        "correct_index": 0,
        "explanation": "Write-Back acknowledges writes in memory and flushes asynchronously to backing storage, improving write throughput at the cost of volatility before flush.",
    },
    # Languages: Python
    {
        "id": "lang-py-gil",
        "topic": "Python Internals",
        "topic_id": "python-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "Why does CPU-bound multi-threading in standard CPython fail to scale across multiple CPU cores?",
        "options": [
            "The Global Interpreter Lock (GIL) permits only one thread to execute Python bytecode at a time per process",
            "Python threads share zero memory with one another",
            "CPython converts all threads into coroutines at import time",
            "Operating systems forbid Python processes from using more than one core",
        ],
        "correct_index": 0,
        "explanation": "CPython's GIL serializes bytecode execution across threads in one process; CPU-bound workloads use multiprocessing or C extensions, while I/O-bound tasks release the GIL during I/O.",
    },
    {
        "id": "lang-py-mutable-default",
        "topic": "Python Internals",
        "topic_id": "python-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "Why is defining `def append_item(x, buf=[]):` considered a bug-prone anti-pattern in Python?",
        "options": [
            "Default arguments are evaluated once at function definition time, so `buf` is shared and mutated across calls",
            "Lists cannot be passed as default parameter values in Python 3",
            "It raises a SyntaxError when `x` is omitted",
            "It copies the entire heap on every call",
        ],
        "correct_index": 0,
        "explanation": "Default objects are bound once when `def` executes; mutable defaults should use `None` and initialize `buf = []` inside the function body.",
    },
    {
        "id": "lang-py-generators",
        "topic": "Python Internals",
        "topic_id": "python-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "What memory advantage do Python generators (`yield`) have over returning a full `list` for streaming large datasets?",
        "options": [
            "Generators produce values lazily one at a time in O(1) auxiliary memory without materializing the whole sequence",
            "Generators store elements compressed inside a tuple",
            "Generators automatically parallelize loops across GPU cores",
            "Generators bypass reference counting in CPython",
        ],
        "correct_index": 0,
        "explanation": "Generators suspend and resume stack frame state lazily on each `next()` call, keeping memory footprint constant regardless of stream length.",
    },
    # Languages: Java
    {
        "id": "lang-java-equals-hashcode",
        "topic": "Java & JVM",
        "topic_id": "java-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "What happens in Java if a class overrides `equals()` without overriding `hashCode()` when used as a `HashMap` key?",
        "options": [
            "Logically equal keys may produce different hash codes, causing `HashMap.get()` to miss existing entries",
            "The JVM refuses to compile the class",
            "HashMap falls back to binary search on keys",
            "`equals()` becomes synchronized automatically",
        ],
        "correct_index": 0,
        "explanation": "Java's contract requires equal objects (`a.equals(b)`) to share the same `hashCode()` so bucket lookups in hash-based collections locate the entry reliably.",
    },
    {
        "id": "lang-java-concurrenthashmap",
        "topic": "Java & JVM",
        "topic_id": "java-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "How does modern Java `ConcurrentHashMap` achieve higher concurrency than `Collections.synchronizedMap()`?",
        "options": [
            "Lock-free CAS reads plus fine-grained per-bucket/node synchronization on writes instead of one global lock",
            "It serializes all threads onto the AWT event dispatch thread",
            "It forbids null keys and uses busy-spin loops on every lookup",
            "It copies the entire backing array on every `get()`",
        ],
        "correct_index": 0,
        "explanation": "In Java 8+, `ConcurrentHashMap` uses `volatile` node pointers for lock-free reads and synchronizes only on individual bin heads during updates.",
    },
    {
        "id": "lang-java-gc-gen",
        "topic": "Java & JVM",
        "topic_id": "java-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "Why do JVM garbage collectors divide the heap into Young (Eden/Survivor) and Old/Tenured generations?",
        "options": [
            "Under the weak generational hypothesis, most objects die young, making frequent fast Minor GCs on a small region highly efficient",
            "Static primitive fields cannot live in the Young generation",
            "Old generation memory is stored on SSD instead of RAM",
            "Young generation objects never require pointer updates",
        ],
        "correct_index": 0,
        "explanation": "Reclaiming short-lived allocations quickly in Eden avoids scanning long-lived objects repeatedly during most collection cycles.",
    },
    # Languages: C++
    {
        "id": "lang-cpp-virtual-destructor",
        "topic": "C++ & Memory",
        "topic_id": "cpp-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "What bug occurs in C++ if a polymorphic base class has a non-virtual destructor and a derived object is deleted via a `Base*` pointer?",
        "options": [
            "Undefined behavior (typically only Base's destructor runs, leaking Derived class resources)",
            "Compiler automatically injects a garbage collector pass",
            "Derived's destructor executes twice cleanly",
            "Stack frames of unrelated threads are zeroed",
        ],
        "correct_index": 0,
        "explanation": "Deleting a derived object through a base pointer when `~Base()` is non-virtual causes undefined behavior and skips `~Derived()` cleanup.",
    },
    {
        "id": "lang-cpp-weak-ptr",
        "topic": "C++ & Memory",
        "topic_id": "cpp-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "When should `std::weak_ptr` be used alongside `std::shared_ptr` in C++?",
        "options": [
            "To break cyclic ownership references (such as parent-child back-pointers) so reference counts can drop to zero",
            "To bypass RAII destructors for raw stack variables",
            "To enforce compile-time deep copies of large vectors",
            "To replace `std::unique_ptr` whenever single ownership is desired",
        ],
        "correct_index": 0,
        "explanation": "`std::weak_ptr` observes a `shared_ptr`-managed resource without incrementing the strong reference count, preventing reference-cycle memory leaks.",
    },
    {
        "id": "lang-cpp-move-semantics",
        "topic": "C++ & Memory",
        "topic_id": "cpp-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "What does `std::move(x)` actually do at runtime in C++11 and newer?",
        "options": [
            "It is an unconditional compile-time cast of `x` to an rvalue reference (`T&&`) enabling move constructors/assignment to transfer resources",
            "It immediately zeroes out the source object's bytes in memory",
            "It allocates a copy of `x` inside a shared heap arena",
            "It forces synchronous disk serialization",
        ],
        "correct_index": 0,
        "explanation": "`std::move` itself generates zero machine instructions—it casts an lvalue to an rvalue reference so move overloads can steal internal buffers instead of deep-copying.",
    },
    # Languages: JavaScript
    {
        "id": "lang-js-event-loop",
        "topic": "JavaScript & Runtime",
        "topic_id": "javascript-lang",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "In JavaScript's event loop, in what order do a synchronous `console.log`, a resolved `Promise.then(...)`, and `setTimeout(..., 0)` execute?",
        "options": [
            "Synchronous code first, then Promise microtasks, then setTimeout macrotasks",
            "setTimeout macrotasks first, then Promise microtasks, then synchronous code",
            "Promise microtasks interrupt synchronous code mid-frame",
            "All three run simultaneously on separate OS threads",
        ],
        "correct_index": 0,
        "explanation": "The JS engine drains the call stack, then flushes the entire microtask queue (`Promise.then`, `queueMicrotask`) before picking the next macrotask (`setTimeout`).",
    },
    {
        "id": "lang-js-closure",
        "topic": "JavaScript & Runtime",
        "topic_id": "javascript-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "What is a closure in JavaScript?",
        "options": [
            "A function bundled together with lexical references to its surrounding outer scope variables even after the outer function returns",
            "A syntax error thrown when closing a brace inside an arrow function",
            "A built-in browser API for closing WebSocket connections",
            "An immutable frozen array created via `Object.freeze()`",
        ],
        "correct_index": 0,
        "explanation": "Functions retain access to variables in their lexical parent scope (`[[Environment]]`), enabling stateful callbacks, memoization, and private encapsulation.",
    },
    {
        "id": "lang-js-prototype",
        "topic": "JavaScript & Runtime",
        "topic_id": "javascript-lang",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "How does JavaScript resolve property lookup when a property does not exist directly on an object?",
        "options": [
            "It walks up the object's `[[Prototype]]` chain until the property is found or reaches `null`",
            "It raises a compile-time TypeError immediately",
            "It copies properties from `window.globalThis` automatically",
            "It queries class vtables generated by V8 ahead of time",
        ],
        "correct_index": 0,
        "explanation": "JS uses prototypal delegation: property reads walk `Object.getPrototypeOf(obj)` up the chain until found or `undefined` is returned at `null`.",
    },
    # Languages: SQL Queries
    {
        "id": "lang-sql-where-having",
        "topic": "SQL Queries",
        "topic_id": "sql-queries",
        "category": "Languages",
        "difficulty": "Easy",
        "question": "When writing an aggregate SQL query with `GROUP BY`, how do `WHERE` and `HAVING` differ?",
        "options": [
            "`WHERE` filters individual rows before grouping, whereas `HAVING` filters grouped aggregates after `GROUP BY`",
            "`HAVING` runs before `FROM` and cannot reference `COUNT(*)`",
            "`WHERE` supports aggregate functions like `AVG(salary)` directly",
            "They are identical aliases in ANSI SQL",
        ],
        "correct_index": 0,
        "explanation": "Execution order evaluates `WHERE` on raw rows first, computes groups and aggregates (`GROUP BY`), and then filters groups via `HAVING`.",
    },
    {
        "id": "lang-sql-rank-denserank",
        "topic": "SQL Queries",
        "topic_id": "sql-queries",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "Given tied scores `[100, 100, 90]`, what ranks do SQL window functions `RANK()` vs `DENSE_RANK()` assign?",
        "options": [
            "`RANK()` assigns `[1, 1, 3]` (leaves a gap), whereas `DENSE_RANK()` assigns `[1, 1, 2]` (no gaps)",
            "Both return `[1, 2, 3]` deterministically",
            "`DENSE_RANK()` leaves gaps whereas `RANK()` never skips numbers",
            "`RANK()` requires a self-join to handle ties",
        ],
        "correct_index": 0,
        "explanation": "`RANK()` skips numbers equal to tie multiplicity (`1, 1, 3`), while `DENSE_RANK()` assigns consecutive integer rank tiers (`1, 1, 2`).",
    },
    {
        "id": "lang-sql-left-join-filter",
        "topic": "SQL Queries",
        "topic_id": "sql-queries",
        "category": "Languages",
        "difficulty": "Medium",
        "question": "If you write `SELECT * FROM users u LEFT JOIN orders o ON u.id = o.user_id WHERE o.status = 'paid'`, what happens to users with zero orders?",
        "options": [
            "They are filtered out because the `WHERE` predicate rejects `NULL` values on `o.status`, turning it effectively into an `INNER JOIN`",
            "They are preserved with `o.status` forced to `'paid'`",
            "PostgreSQL raises a runtime syntax exception",
            "They appear twice in the result set",
        ],
        "correct_index": 0,
        "explanation": "To preserve unmatched left rows, filter right-table conditions inside the `ON` clause (`AND o.status = 'paid'`) rather than the outer `WHERE` clause.",
    },
]


class CSMCQBank:
    """
    Curated core CS fundamentals & language MCQ provider.
    """

    @classmethod
    def get_all_questions(cls) -> list[CSQuestion]:
        return [CSQuestion(**q) for q in CURATED_CS_MCQS]

    @classmethod
    def get_by_id(cls, q_id: str) -> CSQuestion | None:
        for q in CURATED_CS_MCQS:
            if q["id"] == q_id:
                return CSQuestion(**q)
        return None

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
