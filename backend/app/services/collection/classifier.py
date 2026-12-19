"""
Module 20: Question & Experience Topic & Difficulty Classifier.
Hybrid implementation:
- Stage 1: Fast scikit-learn TF-IDF + LogisticRegression / NaiveBayes model trained on taxonomy keywords.
- Stage 2: LLMGateway fallback only for low-confidence or ambiguous classifications (< 0.60).
"""

import logging
from typing import Any
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import Pipeline

from app.services.taxonomy_service import load_taxonomy
from app.integrations.llm_gateway import LLMGateway

logger = logging.getLogger("uvicorn")


from pydantic import BaseModel, Field

class ClassificationOutput(BaseModel):
    topic: str = Field(description="Primary computer science topic name")
    difficulty: str = Field(description="Difficulty level: Easy, Medium, or Hard")
    reasoning: str = Field(default="Standard assessment problem", description="Brief justification")


class TopicDifficultyClassifier:
    """Classifies computer science questions and debrief segments into topic taxonomy and difficulty."""

    _model: Pipeline | None = None
    _difficulty_model: Pipeline | None = None
    _topic_classes: list[str] = []

    @classmethod
    def _train_default_models(cls):
        """Trains lightweight fast classifiers on taxonomy descriptions and exemplar questions."""
        taxonomy = load_taxonomy()
        if not taxonomy:
            return

        training_texts = []
        training_labels = []

        # Keywords and exemplar training samples per topic
        exemplars = {
            "arrays": ["two sum, subarray sum equals k, rotate array, prefix sum, sliding window max", "find duplicate in array, container with most water, merge intervals"],
            "strings": ["longest substring without repeating characters, valid anagram, palindromic substrings", "string compression, edit distance, regular expression matching"],
            "linked-lists": ["reverse linked list, detect cycle, merge two sorted lists, lru cache", "remove nth node from end, copy list with random pointer"],
            "stacks-queues": ["valid parentheses, daily temperatures, evaluate reverse polish notation, largest rectangle in histogram", "sliding window maximum with deque, min stack"],
            "trees": ["binary tree level order traversal, max depth, lowest common ancestor, serialize and deserialize", "invert binary tree, diameter of binary tree, path sum iii"],
            "binary-search-trees": ["validate binary search tree, k-th smallest element in bst, trim bst", "insert into bst, lowest common ancestor of bst"],
            "graphs": ["course schedule, number of islands, clone graph, network delay time dijkstra", "word ladder, topological sort, bipartite graph, alien dictionary"],
            "dynamic-programming": ["climbing stairs, coin change, longest increasing subsequence, edit distance", "0/1 knapsack, word break, house robber, maximal square, partition equal subset sum"],
            "greedy": ["jump game, gas station, task scheduler, candy, non-overlapping intervals", "assign cookies, lemonade change"],
            "binary-search": ["binary search in rotated sorted array, find minimum, search 2d matrix", "koko eating bananas, capacity to ship packages within d days"],
            "sliding-window": ["minimum window substring, longest repeating character replacement", "fruit into baskets, max consecutive ones"],
            "two-pointers": ["3sum, trapping rain water, remove duplicates from sorted array", "sort colors, two sum ii input array sorted"],
            "heaps": ["top k frequent elements, find median from data stream, merge k sorted lists", "kth largest element in an array, task scheduler with priority queue"],
            "backtracking": ["n-queens, word search, permutations, subsets, combination sum, sudoku solver", "generate parentheses, palindrome partitioning"],
            "operating-systems": ["virtual memory, paging, process synchronization, mutex and semaphore, deadlock prevention", "context switching, thread safe, multi-threading, fork and exec"],
            "dbms": ["sql queries, indexing b-tree, acid properties, normalization 1nf 2nf 3nf, transactions", "database isolation levels, sharding, replication, foreign keys"],
            "computer-networks": ["tcp vs udp, 3-way handshake, osi model 7 layers, dns resolution, http vs https", "congestion control, subnetting, socket programming"],
            "system-design": ["design url shortener, design rate limiter, design distributed cache, kafka architecture", "load balancing, cdn, database sharding, microservices architecture, cap theorem"],
            "object-oriented-programming": ["solid principles, inheritance, polymorphism, encapsulation, factory design pattern", "singleton, observer pattern, abstract classes, composition vs inheritance"],
            "bit-manipulation": ["single number, counting bits, reverse bits, bitwise and of numbers range", "power of two, sum of two integers without plus operator"],
        }

        for topic in taxonomy:
            tid = topic["id"]
            name = topic["name"]
            desc = topic.get("description", "")
            training_texts.append(f"{name} {desc}")
            training_labels.append(name)

            if tid in exemplars:
                for sample in exemplars[tid]:
                    training_texts.append(f"{name} {sample}")
                    training_labels.append(name)

        cls._model = Pipeline([
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, stop_words="english")),
            ("nb", MultinomialNB(alpha=0.1)),
        ])
        cls._model.fit(training_texts, training_labels)
        cls._topic_classes = list(cls._model.classes_)

        # Difficulty heuristic training set
        diff_texts = [
            ("reverse a string, two sum, find max element, check palindrome, linear search", "Easy"),
            ("valid parentheses, count vowels, merge two lists, fizz buzz, remove element", "Easy"),
            ("3sum, binary tree level order traversal, course schedule, coin change, lru cache", "Medium"),
            ("number of islands, search in rotated array, word search, design twitter, decode ways", "Medium"),
            ("trapping rain water, merge k sorted lists, edit distance, median of two sorted arrays, word ladder ii", "Hard"),
            ("alien dictionary, regular expression matching, largest rectangle in histogram, n queens, skyline problem", "Hard"),
        ]
        cls._difficulty_model = Pipeline([
            ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=1, stop_words="english")),
            ("nb", MultinomialNB(alpha=0.5)),
        ])
        cls._difficulty_model.fit([t[0] for t in diff_texts], [t[1] for t in diff_texts])

    @classmethod
    async def classify(cls, text: str) -> dict[str, Any]:
        """
        Classifies given problem or round text into topic and difficulty.
        If classifier confidence is < 0.60, falls back to LLMGateway for structured extraction.
        """
        if cls._model is None:
            cls._train_default_models()

        if not text or len(text.strip()) < 5:
            return {
                "topic": "General Problem Solving",
                "difficulty": "Medium",
                "confidence": 0.50,
                "method": "default",
            }

        # 1. Scikit-learn predictions
        probs = cls._model.predict_proba([text])[0]
        best_idx = int(np.argmax(probs))
        top_topic = cls._topic_classes[best_idx]
        topic_confidence = float(probs[best_idx])

        diff_probs = cls._difficulty_model.predict_proba([text])[0]
        diff_idx = int(np.argmax(diff_probs))
        difficulty = cls._difficulty_model.classes_[diff_idx]

        # 2. If confidence is high (>= 0.60), return deterministic ML prediction immediately
        if topic_confidence >= 0.60:
            return {
                "topic": top_topic,
                "difficulty": difficulty,
                "confidence": round(topic_confidence, 2),
                "method": "scikit_learn_nb",
            }

        # 3. Hybrid fallback: LLMGateway for ambiguous or low-confidence inputs
        try:
            prompt = (
                f"You are a technical interview classifier. Classify the following placement question or stage text.\n\n"
                f"Text: \"{text[:500]}\"\n\n"
                f"Return JSON with:\n"
                f"- topic: Primary topic (e.g. Arrays, Trees, Graphs, Dynamic Programming, Operating Systems, DBMS, System Design)\n"
                f"- difficulty: 'Easy', 'Medium', or 'Hard'\n"
                f"- reasoning: Brief justification\n"
            )
            system_prompt = "You are an expert technical interviewer and placement question evaluator. Output valid JSON matching the schema."
            llm_result = await LLMGateway.generate_structured(
                prompt=prompt,
                system_prompt=system_prompt,
                schema=ClassificationOutput,
                temperature=0.1,
            )
            if llm_result:
                return {
                    "topic": llm_result.topic,
                    "difficulty": llm_result.difficulty,
                    "confidence": 0.85,
                    "method": "llm_gateway_fallback",
                }
            return {
                "topic": top_topic,
                "difficulty": difficulty,
                "confidence": round(topic_confidence, 2),
                "method": "scikit_learn_fallback",
            }
        except Exception as e:
            logger.warning(f"LLM fallback classification error: {e}. Using ML prediction.")
            return {
                "topic": top_topic,
                "difficulty": difficulty,
                "confidence": round(topic_confidence, 2),
                "method": "scikit_learn_fallback",
            }
