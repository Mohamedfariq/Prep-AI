import asyncio
import os
import sys

# Add backend directory to sys.path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.database.postgres import AsyncSessionLocal
from app.database.init_db import init_db
from app.services.collection.pii_scrubber import scrub_pii
from app.services.collection.extractor import ExperienceExtractor
from app.services.collection.robots_guard import RobotsGuard
from app.services.collection.service import CollectionService


async def test_module_19():
    print("========================================")
    print("Testing Module 19: Data Collection & Provenance")
    print("========================================")

    # 1. Test PII Scrubber
    print("\n[1] Testing PII Scrubber...")
    sample_text = (
        "Candidate Name: Rahul Sharma, Email: rahul.sharma2021@campus.edu, "
        "Phone: +91-9876543210, Roll No: 20BCE1042 was interviewed at Amazon."
    )
    cleaned = scrub_pii(sample_text)
    assert "[REDACTED_EMAIL]" in cleaned, "Email should be redacted"
    assert "[REDACTED_PHONE]" in cleaned, "Phone should be redacted"
    assert "[REDACTED_ROLL_NO]" in cleaned, "Roll number should be redacted"
    print("[OK] PII Scrubber passed: Sanitized output ->", cleaned)

    # 2. Test Robots.txt Guard
    print("\n[2] Testing Robots.txt Guard...")
    guard = RobotsGuard()
    allowed = await guard.can_fetch("https://github.com/coder33333/Leetcode-Company-Wise-Questions")
    assert allowed is True, "Public GitHub repository should be allowed"
    print("[OK] RobotsGuard passed: Public GitHub repository permitted.")

    # 3. Test Experience & Question Extractor
    print("\n[3] Testing ExperienceExtractor...")
    experience_text = """
    Target Company: Amazon
    Role: SDE-1
    Batch: 2024
    Round 1 (OA): Solved 2 questions on HackerRank. Topics were Arrays (Two Sum variation) and Subarray Sum.
    Round 2 (Technical Interview): Live coding round on Binary Trees and LCA. System design question on URL shortener.
    Result: Selected for SDE-1 role.
    """
    extracted = ExperienceExtractor.extract_from_raw_payload(experience_text, {"Company": "Amazon"})
    assert extracted is not None, "Extraction should produce structured object"
    assert extracted.company_name == "Amazon", f"Expected Amazon, got {extracted.company_name}"
    assert len(extracted.rounds) >= 2, f"Expected at least 2 rounds, got {len(extracted.rounds)}"
    assert len(extracted.questions) >= 2, f"Expected questions extracted, got {len(extracted.questions)}"
    assert extracted.offer_status == "Offered"
    print(f"[OK] Extractor passed: Detected {extracted.company_name}, {len(extracted.rounds)} rounds, {len(extracted.questions)} questions.")

    # 4. Test Database Initialization & Default Sources
    print("\n[4] Testing Database Initialization & Source Registry...")
    await init_db()
    async with AsyncSessionLocal() as session:
        sources = await CollectionService.list_sources(session)
        assert len(sources) >= 3, f"Expected at least 3 default sources, got {len(sources)}"
        print(f"[OK] Source Registry seeded: Found {len(sources)} registered sources:")
        for s in sources:
            print(f"  - [{s.id}] {s.name} (method: {s.access_method}, prior: {s.reliability_score}, enabled: {s.enabled})")

        # 5. Test CSV Senior Placement Feedback Ingestion
        print("\n[5] Testing CSV Senior Placement Ingestion Pipeline...")
        sample_csv = """Candidate Name,Target Company,Role,Round Details,Questions Asked,Offer Status
Aarav Gupta,Microsoft,SDE-1,Round 1: Codility OA,Reverse Nodes in k-Group and LRU Cache,Selected
Priya Nair,Google,SWE,Round 1: Google Meet Technical,Graph BFS Shortest Path in Maze and Trie Auto-complete,Selected
Vikram Singh,Uber,Software Engineer,Round 1: HackerRank OA,Sliding Window Maximum and Top K Frequent Elements,Selected
"""
        result = await CollectionService.import_csv_feedback(session, sample_csv, "vit_chennai_seniors_2024.csv")
        print("[OK] CSV Ingestion Pipeline Result:", result)
        assert result["documents_collected"] == 3 or result["documents_skipped_duplicate"] == 3, f"Expected 3 documents processed, got {result}"

        # 6. Test Deduplication (Running same CSV again should detect 0 new documents)
        print("\n[6] Testing Change Detection & Deduplication (SHA-256 Content Hash)...")
        dup_result = await CollectionService.import_csv_feedback(session, sample_csv, "vit_chennai_seniors_2024.csv")
        print("[OK] Deduplication Result:", dup_result)
        assert dup_result["documents_collected"] == 0, "Duplicate documents should be 0"
        assert dup_result["documents_skipped_duplicate"] == 3, "All 3 documents should be skipped as duplicates"

        # 7. Test Provenance Tracking
        print("\n[7] Verifying Provenance and Attribution Links in PostgreSQL...")
        exps = await CollectionService.get_experiences(session, limit=5)
        assert len(exps) > 0, "Experiences should be present in database"
        for exp in exps:
            assert exp.source_id is not None, "source_id must not be None"
            assert exp.raw_document_id is not None, "raw_document_id must not be None"
            print(f"  - Company: {exp.company_name} | Role: {exp.role} | Source: {exp.source_id} | Raw Doc: {exp.raw_document_id[:8]}...")

        # 8. Test Overall Pipeline Stats
        stats = await CollectionService.get_stats(session)
        print("\n[8] Pipeline Health & Statistics:")
        for k, v in stats.items():
            print(f"  - {k}: {v}")

    print("\n========================================")
    print("ALL MODULE 19 TESTS PASSED SUCCESSFULLY!")
    print("========================================")


if __name__ == "__main__":
    asyncio.run(test_module_19())
