"""
Module 18 Offline Ablation Evaluation Script.
Runs all configured recommendation ablation modes against a target user in PostgreSQL
and writes a reproducible comparison summary (relevance, diversity, topic coverage, time utilization).

Usage (from `backend/`):
    python -m scripts.run_ablation_eval --company amazon --daily-minutes 90
"""

import argparse
import asyncio
import json
from typing import Any
from sqlalchemy import select

from app.database.postgres import AsyncSessionLocal
from app.models.user import User
from app.services.personalization.ablation import run_ablation_comparison


async def main_async(user_id: str | None, company: str | None, daily_minutes: int, limit: int) -> dict[str, Any]:
    async with AsyncSessionLocal() as db:
        resolved_uid = user_id
        if not resolved_uid:
            u = (await db.execute(select(User).limit(1))).scalars().first()
            if not u:
                raise RuntimeError("No users found in PostgreSQL database.")
            resolved_uid = u.id

        report = await run_ablation_comparison(
            db=db,
            user_id=resolved_uid,
            company_id=company,
            daily_minutes=daily_minutes,
            limit=limit,
        )
        return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Module 18 recommendation ablation evaluation.")
    parser.add_argument("--user-id", default=None, help="Candidate user_id (defaults to first user in DB)")
    parser.add_argument("--company", default="amazon", help="Target company slug or name")
    parser.add_argument("--daily-minutes", type=int, default=90, help="Daily study budget in minutes")
    parser.add_argument("--limit", type=int, default=10, help="Max questions per mode")
    parser.add_argument("--out", default=None, help="Optional path to write JSON results")
    args = parser.parse_args()

    report = asyncio.run(main_async(args.user_id, args.company, args.daily_minutes, args.limit))
    print(f"\n=== Module 18 Ablation Evaluation (user={report['user_id']}, company={report['company_id']}) ===")
    header = f"{'Mode':24s} | {'N':>2s} | {'Rel':>5s} | {'Gap':>5s} | {'Diff':>5s} | {'Div':>5s} | {'Cov%':>5s} | {'Time%':>5s}"
    print(header)
    print("-" * len(header))
    for exp in report["experiments"]:
        print(
            f"{exp['mode']:24s} | "
            f"{exp['count']:2d} | "
            f"{exp['avg_company_relevance']:5.3f} | "
            f"{exp['avg_skill_gap_alignment']:5.3f} | "
            f"{exp['avg_difficulty_fit']:5.3f} | "
            f"{exp['diversity_score']:5.3f} | "
            f"{exp['company_topic_coverage_percent']:5.1f} | "
            f"{exp['time_utilization_percent']:5.1f}"
        )

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2)
        print(f"\nSaved full JSON ablation report to {args.out}")


if __name__ == "__main__":
    main()
