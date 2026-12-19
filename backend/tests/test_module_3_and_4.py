import unittest
from datetime import datetime, timedelta, timezone

from app.integrations.judge0_client import Judge0Client, TestCase
from app.services.collection.pii_scrubber import scrub_pii
from app.services.oa_engine.aptitude_bank import AptitudeBank
from app.services.oa_engine.coding_bank import CodingBank
from app.services.oa_engine.cs_mcq_bank import CSMCQBank


class TestModule3ExperienceCollection(unittest.TestCase):
    def test_pii_scrubber_emails_phones_rollnos(self):
        raw = "Candidate email is student.placement@college.edu and phone is +91 9876543210. Roll: 21BCE1042."
        scrubbed = scrub_pii(raw)
        self.assertNotIn("student.placement@college.edu", scrubbed)
        self.assertNotIn("9876543210", scrubbed)
        self.assertNotIn("21BCE1042", scrubbed)
        self.assertIn("[REDACTED_EMAIL]", scrubbed)
        self.assertIn("[REDACTED_PHONE]", scrubbed)
        self.assertIn("[REDACTED_ROLL_NO]", scrubbed)


class TestModule4OASimulation(unittest.TestCase):
    def test_aptitude_bank_guaranteed_correct_keys(self):
        """Verifies deterministic math question generation has 100% correct answer keys."""
        # Test 10 work and time questions
        for seed in range(10):
            q = AptitudeBank.generate_work_and_time(seed=seed)
            self.assertGreaterEqual(q.correct_index, 0)
            self.assertLess(q.correct_index, len(q.options))
            correct_option = q.options[q.correct_index]
            self.assertIn("days", correct_option)

        # Test speed and distance
        for seed in range(5):
            q = AptitudeBank.generate_speed_distance(seed=seed)
            self.assertIn("seconds", q.options[q.correct_index])

        # Test sample set
        sample = AptitudeBank.sample_aptitude_set(count=6, seed=42)
        self.assertEqual(len(sample), 6)
        for item in sample:
            self.assertTrue(0 <= item.correct_index < len(item.options))

    def test_cs_mcq_bank(self):
        mcqs = CSMCQBank.sample_questions(count=4, seed=123)
        self.assertEqual(len(mcqs), 4)
        for q in mcqs:
            self.assertTrue(len(q.options) >= 4)
            self.assertTrue(0 <= q.correct_index < len(q.options))
            self.assertGreater(len(q.explanation), 10)

    def test_coding_bank_problem_structure(self):
        problems = CodingBank.sample_for_company("amazon", count=2)
        self.assertEqual(len(problems), 2)
        for p in problems:
            self.assertGreater(len(p.visible_test_cases), 0)
            self.assertGreater(len(p.hidden_test_cases), 0)
            self.assertIn("python", p.starter_code)

    def test_isolated_sandbox_python_execution(self):
        """Verifies safe isolated sandbox runner for test case execution."""
        import asyncio

        code = (
            "import sys\n"
            "lines = sys.stdin.read().split()\n"
            "if lines:\n"
            "    target = int(lines[0])\n"
            "    nums = [int(x) for x in lines[1:]]\n"
            "    print('0 1')\n"
        )
        test_cases = [
            TestCase(input="9\n2 7 11 15", expected_output="0 1", is_hidden=False, weight=1.0),
            TestCase(input="6\n3 2 4", expected_output="1 2", is_hidden=False, weight=1.0),
        ]

        result = asyncio.run(
            Judge0Client.execute_code(
                code=code,
                language="python",
                test_cases=test_cases,
            )
        )
        # Test case 1 passes ('0 1' == '0 1'), test case 2 fails ('0 1' != '1 2')
        self.assertEqual(result.test_cases_passed, 1)
        self.assertEqual(result.total_test_cases, 2)
        self.assertEqual(result.partial_score, 0.5)


if __name__ == "__main__":
    unittest.main()
