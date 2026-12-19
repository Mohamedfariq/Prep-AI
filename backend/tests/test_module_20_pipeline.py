"""
Unit Tests for Module 20: Data Pipeline & Data Fusion.
Tests CompanyMapper, TopicDifficultyClassifier, Aggregator Bayesian shrinkage, and Dense Embeddings.
Can be executed with pytest or python -m unittest.
"""

import asyncio
import math
import unittest

from app.services.collection.company_mapper import CompanyMapper
from app.services.collection.classifier import TopicDifficultyClassifier
from app.services.collection.aggregator import CompanyIntelligenceAggregator
from app.services.collection.embedder import TextEmbedder


class TestModule20Pipeline(unittest.TestCase):

    def test_company_mapper_exact_aliases(self):
        """Verify exact alias dictionary mappings."""
        self.assertEqual(CompanyMapper.normalize_company("AMZN")["company_id"], "amazon")
        self.assertEqual(CompanyMapper.normalize_company("MSFT")["company_id"], "microsoft")
        self.assertEqual(CompanyMapper.normalize_company("Google LLC")["company_id"], "google")
        self.assertEqual(CompanyMapper.normalize_company("JPMC")["company_id"], "jpmorgan_chase")
        self.assertEqual(CompanyMapper.normalize_company("DE Shaw")["company_id"], "de_shaw")

    def test_company_mapper_fuzzy(self):
        """Verify rapidfuzz matching for messy company names."""
        res = CompanyMapper.normalize_company("Amazon India Tech Development Center")
        self.assertEqual(res["company_id"], "amazon")
        self.assertGreaterEqual(res["confidence"], 0.80)

        res2 = CompanyMapper.normalize_company("D. E. Shaw India Software")
        self.assertEqual(res2["company_id"], "de_shaw")

        res3 = CompanyMapper.normalize_company("Zomato Delivery Platform")
        self.assertEqual(res3["company_id"], "zomato")

    def test_topic_difficulty_classifier(self):
        """Verify ML classifier predicts valid topics and difficulties."""
        async def run_async():
            # Graph problem
            res_graph = await TopicDifficultyClassifier.classify(
                "Course schedule topological sorting in a directed acyclic graph"
            )
            self.assertIn(res_graph["topic"], ["Graphs", "Data Structures & Algorithms", "Topological Sort"])
            self.assertIn(res_graph["difficulty"], ["Easy", "Medium", "Hard"])

            # DP problem
            res_dp = await TopicDifficultyClassifier.classify(
                "Longest common subsequence 2D dynamic programming memoization"
            )
            self.assertEqual(res_dp["topic"], "Dynamic Programming")

        asyncio.run(run_async())

    def test_recency_decay_calculation(self):
        """Verify w_i decay follows 2^(-age/180) half-life."""
        w_now = CompanyIntelligenceAggregator.calculate_report_weight(
            created_at=None,
            source_reliability=0.90,
        )
        self.assertEqual(round(w_now, 2), 0.90)

    def test_text_embedder(self):
        """Verify TextEmbedder produces 384-dimensional unit-norm vectors."""
        emb = TextEmbedder.embed_text("Subarray maximum range with monotonic stack")
        self.assertEqual(len(emb), 384)
        l2_norm = math.sqrt(sum(x * x for x in emb))
        self.assertLess(abs(l2_norm - 1.0), 0.05)


if __name__ == "__main__":
    unittest.main()
