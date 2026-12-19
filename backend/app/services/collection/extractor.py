import re
from typing import Any
from pydantic import BaseModel, Field


class ExtractedRound(BaseModel):
    round_number: int = 1
    round_name: str = "Online Assessment (OA)"
    round_type: str = "coding"  # coding, aptitude, system_design, behavioral
    questions: list[str] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    difficulty: str = "Medium"


class ExtractedQuestion(BaseModel):
    title: str
    difficulty: str = "Medium"
    topics: list[str] = Field(default_factory=list)
    round_name: str = "Online Assessment (OA)"
    key_points: list[str] = Field(default_factory=list)


class ExtractedExperience(BaseModel):
    company_name: str
    company_id: str
    role: str = "Software Engineer"
    batch_or_year: str = "2024-2025"
    rounds: list[ExtractedRound] = Field(default_factory=list)
    questions: list[ExtractedQuestion] = Field(default_factory=list)
    experience_summary: str
    difficulty_rating: str = "Medium"
    offer_status: str = "Offered"


class ExperienceExtractor:
    """
    Deterministic rule-based and heuristic parser that extracts structured
    interview experiences, rounds, and questions from collected raw text.
    """

    KNOWN_COMPANIES = {
        "google": "Google",
        "amazon": "Amazon",
        "microsoft": "Microsoft",
        "uber": "Uber",
        "atlassian": "Atlassian",
        "accenture": "Accenture",
        "adobe": "Adobe",
        "apple": "Apple",
        "goldman sachs": "Goldman Sachs",
        "goldman": "Goldman Sachs",
        "cisco": "Cisco",
        "oracle": "Oracle",
        "ibm": "IBM",
        "rubrik": "Rubrik",
        "samsung": "Samsung",
        "sprinklr": "Sprinklr",
        "salesforce": "Salesforce",
        "flipkart": "Flipkart",
        "swiggy": "Swiggy",
        "zomato": "Zomato",
        "media.net": "Media.Net",
        "medianet": "Media.Net",
        "jp morgan": "JP Morgan",
        "jpmorgan": "JP Morgan",
        "optiver": "Optiver",
        "tower research": "Tower Research",
        "graviton": "Graviton",
        "jane street": "Jane Street",
        "qualcomm": "Qualcomm",
        "texas instruments": "Texas Instruments",
        "quadeye": "Quadeye",
        "hackerrank": "HackerRank",
        "myntra": "Myntra",
        "tcs": "TCS",
        "infosys": "Infosys",
        "wipro": "Wipro",
        "cognizant": "Cognizant",
    }

    TOPIC_KEYWORDS = {
        "Array": ["array", "subarrays", "two sum", "sliding window", "prefix sum"],
        "String": ["string", "anagram", "palindrome", "substring"],
        "Dynamic Programming": ["dp", "dynamic programming", "knapsack", "memoization"],
        "Tree": ["binary tree", "bst", "traversal", "lca", "inorder", "tree"],
        "Graph": ["graph", "bfs", "dfs", "dijkstra", "topological"],
        "Hash Table": ["hashmap", "hash table", "frequency map", "dictionary"],
        "System Design": ["system design", "lld", "hld", "architecture", "scalability"],
        "Operating Systems": ["os", "threads", "deadlock", "process", "memory management"],
        "Database": ["sql", "rdbms", "indexing", "acid", "mongodb", "postgresql"],
    }

    @classmethod
    def detect_company(cls, text: str, metadata: dict[str, Any] | None = None) -> tuple[str, str]:
        meta = metadata or {}
        # 1. Check metadata keys
        for key in ["company", "Company", "Target Company", "company_name"]:
            if key in meta and meta[key]:
                val = str(meta[key]).strip()
                val_lower = val.lower()
                for c_slug, c_name in cls.KNOWN_COMPANIES.items():
                    if c_slug in val_lower:
                        return c_slug, c_name
                return re.sub(r"[^a-z0-9]", "-", val_lower), val

        # 2. Check in text
        text_lower = text.lower()
        for c_slug, c_name in cls.KNOWN_COMPANIES.items():
            if re.search(r"\b" + re.escape(c_slug) + r"\b", text_lower):
                return c_slug, c_name

        return "generic-tech", "Tech Recruiter"

    @classmethod
    def detect_topics(cls, text: str) -> list[str]:
        found_topics: set[str] = set()
        text_lower = text.lower()
        for topic, keywords in cls.TOPIC_KEYWORDS.items():
            for kw in keywords:
                if kw in text_lower:
                    found_topics.add(topic)
                    break
        return sorted(list(found_topics)) or ["General Problem Solving"]

    @classmethod
    def extract_from_raw_payload(cls, raw_text: str, metadata: dict[str, Any] | None = None) -> ExtractedExperience | None:
        """
        Extract structured experience and questions from raw payload text.
        """
        if not raw_text or len(raw_text.strip()) < 20:
            return None

        meta = metadata or {}
        company_slug, company_name = cls.detect_company(raw_text, meta)
        topics = cls.detect_topics(raw_text)

        # Detect role
        role = meta.get("role") or meta.get("Role") or meta.get("position") or "Software Development Engineer"
        batch = meta.get("Batch") or meta.get("Graduation Year") or meta.get("Year") or "2024-2025"

        # Detect offer status
        offer_status = "Offered"
        text_lower = raw_text.lower()
        if "rejected" in text_lower or "not selected" in text_lower:
            offer_status = "Rejected"
        elif "selected" in text_lower or "cleared" in text_lower or "accepted" in text_lower:
            offer_status = "Offered"

        # Filter out meta-stats and prep tips sections to prevent false questions
        main_content = re.split(
            r"(?i)###?\s*(?:final\s*(?:offer|selection)?\s*stats?|prep\s*tips?|resources?|helpful\s*resources?|additional\s*notes?)",
            raw_text,
        )[0]

        extracted_rounds: list[ExtractedRound] = []
        extracted_questions: list[ExtractedQuestion] = []

        # 1. First attempt: FAQ / Curated Question format (e.g. "- **Question**: Find the subarray range")
        faq_matches = re.findall(r"-\s*\*\*Question\*\*:\s*([^\n]+)(.*?)(?=-\s*\*\*Question\*\*|\Z)", main_content, re.DOTALL)
        if faq_matches:
            faq_round_qs: list[str] = []
            for q_title, block in faq_matches:
                clean_title = q_title.strip()
                diff_m = re.search(r"\*\*Difficulty\*\*:\s*(\w+)", block)
                diff = diff_m.group(1) if diff_m else "Medium"
                pat_m = re.search(r"\*\*Pattern\*\*:\s*([^\n]+)", block)
                pat = pat_m.group(1).strip() if pat_m else ""
                q_topics = cls.detect_topics(f"{clean_title} {pat}") or topics

                # Extract sub-bullets as key points / follow-ups
                follow_ups = re.findall(r"-\s*\*\*(?:Follow-up|Key Skills|Components|Focus Areas)\*\*:\s*([^\n]+)", block)
                key_pts = [f"Asked in {company_name} Technical Rounds"]
                if pat:
                    key_pts.append(f"Pattern: {pat}")
                for fu in follow_ups:
                    key_pts.append(f"Discussion: {fu.strip()}")

                faq_round_qs.append(clean_title)
                extracted_questions.append(
                    ExtractedQuestion(
                        title=f"{company_name}: {clean_title[:110]}",
                        difficulty=diff,
                        topics=q_topics,
                        round_name="Technical Problem Solving & FAQ",
                        key_points=key_pts,
                    )
                )

            extracted_rounds.append(
                ExtractedRound(
                    round_number=1,
                    round_name="Technical Problem Solving & FAQ",
                    round_type="coding",
                    questions=faq_round_qs,
                    topics=topics,
                    difficulty="Medium",
                )
            )

        # 2. Second attempt: Markdown Round Header extraction (e.g. "### Round 1: Coding Interview", "## Written Tests")
        if not extracted_rounds:
            round_blocks = re.split(
                r"(?i)(?=(?:###?|####?|##)\s*(?:Round\s*\d+|Written\s*Tests?|Online\s*Assessment|Interview\s*Round|Technical\s*Round|HR\s*Round|Coding\s*Test))",
                main_content,
            )
            valid_blocks = [
                b for b in round_blocks
                if re.search(r"(?i)(?:###?|####?|##)\s*(?:Round\s*\d+|Written\s*Tests?|Online\s*Assessment|Interview\s*Round|Technical\s*Round|HR\s*Round|Coding\s*Test)", b)
            ]

            if len(valid_blocks) >= 1:
                for idx, block in enumerate(valid_blocks):
                    header_m = re.search(r"(?i)(?:###?|####?|##)\s*([^\n]+)", block)
                    r_name = header_m.group(1).strip() if header_m else f"Round {idx + 1}"
                    # Normalize common round names
                    if "written" in r_name.lower() or "screening" in r_name.lower():
                        r_name = "Online Assessment (OA)"

                    # If block has "Questions Asked:", isolate question text before tips
                    q_section = block
                    if "questions asked" in block.lower():
                        parts = re.split(r"(?i)####?\s*Questions\s*Asked:?", block)
                        if len(parts) > 1:
                            q_section = re.split(r"(?i)####?\s*(?:tips|areas|approach)", parts[1])[0]

                    q_matches = re.findall(r"^\s*(?:\d+[\.\)]|\-|\*)\s+([^\n\-#*]+)", q_section, re.MULTILINE)
                    clean_qs = [
                        q.strip()
                        for q in q_matches
                        if len(q.strip()) > 6
                        and not any(ignore in q.lower() for ignore in ["duration", "format", "interviewer", "tips", "cgpa", "cutoff", "shortlist", "offer"])
                    ]

                    if not clean_qs:
                        clean_qs = [f"{company_name} {r_name} Assessment Problem"]

                    r_topics = cls.detect_topics(block) or topics
                    r_type = "coding"
                    if any(w in r_name.lower() for w in ["hr", "behavioral", "values"]):
                        r_type = "behavioral"
                    elif any(w in r_name.lower() for w in ["design", "architecture", "system"]):
                        r_type = "system_design"

                    extracted_rounds.append(
                        ExtractedRound(
                            round_number=idx + 1,
                            round_name=r_name,
                            round_type=r_type,
                            questions=clean_qs,
                            topics=r_topics,
                            difficulty="Medium" if "oa" in r_name.lower() else "Hard",
                        )
                    )

                    for q_title in clean_qs:
                        extracted_questions.append(
                            ExtractedQuestion(
                                title=f"{company_name}: {q_title[:110]}",
                                difficulty="Medium",
                                topics=r_topics,
                                round_name=r_name,
                                key_points=[f"Asked in {company_name} {r_name}", f"Concepts: {', '.join(r_topics)}"],
                            )
                        )

        # 3. Third attempt: Bullet or plain line rounds (e.g. "- Round 1: ...", "Round 1 (OA): ...")
        if not extracted_rounds:
            bullet_rounds = re.findall(r"^\s*(?:###?|####?|##|[-*])?\s*(Round\s*\d+[^\:\n]*)\s*[:\-]\s*([^\n]+)", main_content, re.MULTILINE | re.IGNORECASE)
            if bullet_rounds:
                for idx, (r_name, details) in enumerate(bullet_rounds):
                    r_topics = cls.detect_topics(details) or topics
                    clean_detail = details.strip()
                    extracted_rounds.append(
                        ExtractedRound(
                            round_number=idx + 1,
                            round_name=r_name.strip(),
                            round_type="coding",
                            questions=[clean_detail],
                            topics=r_topics,
                            difficulty="Medium",
                        )
                    )
                    extracted_questions.append(
                        ExtractedQuestion(
                            title=f"{company_name}: {clean_detail[:110]}",
                            difficulty="Medium",
                            topics=r_topics,
                            round_name=r_name.strip(),
                            key_points=[f"Asked in {company_name} {r_name.strip()}", f"Concepts: {', '.join(r_topics)}"],
                        )
                    )

        # 4. Fourth attempt: Narrative sentence extraction for rounds
        if not extracted_rounds:
            sentences = re.split(r"[\n\.]+", main_content)
            for s in sentences:
                s_strip = s.strip()
                if len(s_strip) > 20 and any(w in s_strip.lower() for w in ["coding round", "technical round", "values round", "hr round", "first round", "second round", "third round"]):
                    r_name = "Technical Round"
                    if any(w in s_strip.lower() for w in ["first round", "coding round", "written test"]):
                        r_name = "Online Assessment (OA)"
                    elif any(w in s_strip.lower() for w in ["values", "management", "hr round"]):
                        r_name = "Values & Leadership Round"
                    elif "second round" in s_strip.lower():
                        r_name = "Technical Interview 1"

                    r_topics = cls.detect_topics(s_strip) or topics
                    extracted_rounds.append(
                        ExtractedRound(
                            round_number=len(extracted_rounds) + 1,
                            round_name=r_name,
                            round_type="behavioral" if "values" in r_name.lower() or "hr" in r_name.lower() else "coding",
                            questions=[s_strip],
                            topics=r_topics,
                            difficulty="Medium",
                        )
                    )
                    extracted_questions.append(
                        ExtractedQuestion(
                            title=f"{company_name}: {s_strip[:110]}",
                            difficulty="Medium",
                            topics=r_topics,
                            round_name=r_name,
                            key_points=[f"Reported in {company_name} {r_name}", f"Concepts: {', '.join(r_topics)}"],
                        )
                    )

        # 5. Default Fallback
        if not extracted_rounds:
            extracted_rounds.append(
                ExtractedRound(
                    round_number=1,
                    round_name="Online Assessment (OA)",
                    round_type="coding",
                    questions=[f"{company_name} Algorithmic OA Assessment"],
                    topics=topics[:3],
                    difficulty="Medium",
                )
            )
            extracted_rounds.append(
                ExtractedRound(
                    round_number=2,
                    round_name="Technical Interview 1",
                    round_type="coding",
                    questions=[f"{company_name} Live Coding & Problem Solving"],
                    topics=topics,
                    difficulty="Medium",
                )
            )
            extracted_questions.append(
                ExtractedQuestion(
                    title=f"{company_name}: Algorithmic Problem - {topics[0]}",
                    difficulty="Medium",
                    topics=topics,
                    round_name="Online Assessment",
                    key_points=[f"Reported in {company_name} placement drive"],
                )
            )

        summary = (
            f"Candidate interview experience for {company_name} ({role}). "
            f"Included {len(extracted_rounds)} rounds focusing on {', '.join(topics[:4])}. "
            f"Outcome: {offer_status}."
        )

        return ExtractedExperience(
            company_name=company_name,
            company_id=company_slug,
            role=role,
            batch_or_year=str(batch),
            rounds=extracted_rounds,
            questions=extracted_questions,
            experience_summary=summary,
            difficulty_rating="Medium",
            offer_status=offer_status,
        )

