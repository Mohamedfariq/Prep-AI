import asyncio
import os
import sys

# Ensure backend root is on sys.path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.database.postgres import AsyncSessionLocal
from app.database.init_db import init_db
from app.services.collection.service import CollectionService


async def main():
    print("==================================================")
    print("PrepAI Module 19: Running Live GitHub Data Collection")
    print("Target Companies: Amazon, Google, Microsoft, Uber, Atlassian, Adobe, Goldman Sachs, Oracle, IBM...")
    print("==================================================")

    # 1. Initialize tables & seed sources
    await init_db()

    async with AsyncSessionLocal() as session:
        # Seed and get sources
        await CollectionService.seed_default_sources(session)
        sources = await CollectionService.list_sources(session)
        print(f"\n[1] Registered Sources ({len(sources)}):")
        for s in sources:
            print(f"  - [{s.id}] {s.name} (enabled={s.enabled})")

        # 2. Run PRITI24 / FAANG experiences (Amazon, Google, Microsoft, IBM, Oracle...)
        print("\n[2] Collecting from 'github_priti_experiences'...")
        try:
            res1 = await CollectionService.run_collection(session, "github_priti_experiences")
            print("  Result:", res1)
        except Exception as e:
            print("  Error collecting from github_priti_experiences:", e)

        # 3. Run IITD-CSE experiences (Uber, Atlassian, Adobe, Goldman Sachs, Rubrik...)
        print("\n[3] Collecting from 'github_iitd_placement_experiences'...")
        try:
            res2 = await CollectionService.run_collection(session, "github_iitd_placement_experiences")
            print("  Result:", res2)
        except Exception as e:
            print("  Error collecting from github_iitd_placement_experiences:", e)

        # 4. Fetch final collection stats
        print("\n[4] Final Data Collection & Provenance Telemetry:")
        stats = await CollectionService.get_stats(session)
        for k, v in stats.items():
            print(f"  - {k}: {v}")

        # 5. Show collected interview experiences sample
        exps = await CollectionService.get_experiences(session, limit=20)
        print(f"\n[5] Sample Collected Experiences ({len(exps)}):")
        for exp in exps:
            rounds_summary = ", ".join([r.get("round_name", "Round") for r in exp.rounds])
            print(f"  * Company: {exp.company_name:<15} | Role: {exp.role:<25} | Rounds ({len(exp.rounds)}): {rounds_summary[:45]}...")

    print("\n==================================================")
    print("MODULE 19 GITHUB DATA COLLECTION COMPLETED!")
    print("==================================================")


if __name__ == "__main__":
    asyncio.run(main())
