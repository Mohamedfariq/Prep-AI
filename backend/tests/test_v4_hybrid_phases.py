import asyncio
import os
import subprocess
import sys
import unittest
from pathlib import Path

from sqlalchemy import inspect, text

from app.config.settings import Settings
from app.database.postgres import AsyncSessionLocal, Base, engine
import app.models  # noqa: F401
from app.models.candidate import SkillProfile
from app.models.user import User


BACKEND_DIR = Path(__file__).resolve().parents[1]


class TestPhase1SafetyRails(unittest.IsolatedAsyncioTestCase):
    async def test_recommender_policy_flag_defaults_and_overrides(self):
        default_settings = Settings(_env_file=None)
        self.assertEqual(default_settings.resolved_recommender_policy, "baseline")

        for valid in ("baseline", "cold_start", "hybrid"):
            s = Settings(_env_file=None, recommender_policy=valid)
            self.assertEqual(s.resolved_recommender_policy, valid)

        invalid = Settings(_env_file=None, recommender_policy="unknown_mode")
        self.assertEqual(invalid.resolved_recommender_policy, "baseline")

    async def test_alembic_0004_upgrade_downgrade_upgrade_preserves_data(self):
        # Verify migration 0004 works cleanly on a clean SQLite database
        db_file = BACKEND_DIR / "_test_phase1_v4.db"
        if db_file.exists():
            db_file.unlink()
        env = dict(os.environ)
        env["ALEMBIC_DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_file.as_posix()}"

        try:
            up_head = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_head.returncode, 0, up_head.stderr + up_head.stdout)

            # Downgrade cleanly to 0003 to simulate pre-0004 production schema
            down_0003 = subprocess.run(
                [sys.executable, "-m", "alembic", "downgrade", "0003_phase2_phase3_rec_plan"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(down_0003.returncode, 0, down_0003.stderr + down_0003.stdout)

            import sqlite3

            con = sqlite3.connect(db_file)
            try:
                con.execute(
                    "INSERT INTO users (id, name, email, password_hash, graduation_year, branch) VALUES (?, ?, ?, ?, ?, ?)",
                    ("u-p1", "Phase1 User", "p1@example.com", "hash", 2025, "CSE"),
                )
                con.execute(
                    "INSERT INTO skill_profiles (id, user_id, topic_id, topic_name, category, self_rating, diagnostic_score, mastery_probability, decay_constant, attempts) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    ("sp-p1", "u-p1", "arrays", "Arrays", "DSA", 3.0, 0.7, 0.68, 90.0, 4),
                )
                con.commit()
            finally:
                con.close()

            up_0004 = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_0004.returncode, 0, up_0004.stderr + up_0004.stdout)

            con = sqlite3.connect(db_file)
            try:
                row = con.execute(
                    "SELECT mastery_probability, bkt_mastery, proficiency FROM skill_profiles WHERE id='sp-p1'"
                ).fetchone()
                tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            finally:
                con.close()

            self.assertIsNotNone(row)
            self.assertAlmostEqual(row[0], 0.68, places=4)
            self.assertAlmostEqual(row[1], 0.68, places=4)
            self.assertAlmostEqual(row[2], 0.68, places=4)
            for expected_table in (
                "attempt_events",
                "feature_snapshots",
                "error_clusters",
                "user_error_stats",
                "model_registry",
            ):
                self.assertIn(expected_table, tables)

            down = subprocess.run(
                [sys.executable, "-m", "alembic", "downgrade", "-1"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(down.returncode, 0, down.stderr + down.stdout)

            up_again = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(up_again.returncode, 0, up_again.stderr + up_again.stdout)
        finally:
            if db_file.exists():
                db_file.unlink()
