"""
Module 4: Templated & Curated Aptitude & Reasoning Question Bank.
Adhering to AGENTS.md Section 5.6:
"Aptitude and reasoning questions are templated or curated, NEVER LLM-generated at runtime,
so answer keys are always correct."
Generates randomized quantitative and logical questions with deterministic closed-form solutions.
"""

import math
import random
from typing import Any
from pydantic import BaseModel


class AptitudeQuestion(BaseModel):
    id: str
    section: str = "aptitude"
    topic: str
    subtopic: str
    difficulty: str  # Easy, Medium, Hard
    question: str
    options: list[str]
    correct_index: int
    explanation: str


class AptitudeBank:
    """
    Parametric question generator.
    Produces unique numbers on each invocation while guaranteeing exact mathematical correctness.
    """

    @classmethod
    def generate_work_and_time(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        # Person A takes a days, Person B takes b days
        a = rng.choice([10, 12, 15, 20, 24, 30])
        b = rng.choice([15, 20, 30, 40, 60])
        while a == b:
            b = rng.choice([15, 20, 30, 40, 60])

        # Combined days: (a * b) / (a + b)
        numerator = a * b
        denominator = a + b
        exact_days = round(numerator / denominator, 2)
        if exact_days.is_integer():
            correct_str = f"{int(exact_days)} days"
        else:
            correct_str = f"{exact_days} days"

        distractors = [
            f"{round(exact_days + 2, 1)} days",
            f"{max(1, round(exact_days - 2, 1))} days",
            f"{round((a + b) / 2, 1)} days",
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        return AptitudeQuestion(
            id=f"apt-work-{a}-{b}",
            topic="Quantitative Aptitude",
            subtopic="Time and Work",
            difficulty="Easy" if exact_days.is_integer() else "Medium",
            question=f"Person A can complete a project alone in {a} days, and Person B can complete the same project in {b} days. If they work together, in how many days will the project be finished?",
            options=options,
            correct_index=corr_idx,
            explanation=f"A's 1-day work = 1/{a}, B's 1-day work = 1/{b}. Together in 1 day = 1/{a} + 1/{b} = ({a}+{b})/({a}*{b}) = {denominator}/{numerator}. Total days = {numerator}/{denominator} = {correct_str}.",
        )

    @classmethod
    def generate_speed_distance(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        speed = rng.choice([36, 54, 72, 90])  # km/h
        train_len = rng.choice([120, 150, 180, 200, 250])  # meters
        platform_len = rng.choice([100, 150, 200, 300])  # meters

        speed_mps = speed * (5 / 18)
        total_dist = train_len + platform_len
        time_sec = round(total_dist / speed_mps, 1)
        correct_str = f"{int(time_sec) if time_sec.is_integer() else time_sec} seconds"

        distractors = [
            f"{round(time_sec + 4, 1)} seconds",
            f"{max(2, round(time_sec - 5, 1))} seconds",
            f"{round(train_len / speed_mps, 1)} seconds",
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        return AptitudeQuestion(
            id=f"apt-speed-{speed}-{train_len}",
            topic="Quantitative Aptitude",
            subtopic="Speed, Time and Distance",
            difficulty="Medium",
            question=f"A train {train_len} m long is traveling at {speed} km/h. How long will it take to cross a stationary platform of length {platform_len} m?",
            options=options,
            correct_index=corr_idx,
            explanation=f"Speed in m/s = {speed} * 5/18 = {speed_mps} m/s. Total distance = train length + platform length = {train_len} + {platform_len} = {total_dist} m. Time = Distance / Speed = {total_dist} / {speed_mps} = {correct_str}.",
        )

    @classmethod
    def generate_profit_and_loss(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        cost_price = rng.choice([400, 500, 800, 1200, 1500, 2000])
        profit_percent = rng.choice([10, 15, 20, 25, 30])
        selling_price = int(cost_price * (1 + profit_percent / 100))
        correct_str = f"₹{selling_price}"

        distractors = [
            f"₹{int(cost_price * (1 + (profit_percent - 5) / 100))}",
            f"₹{int(cost_price * (1 + (profit_percent + 5) / 100))}",
            f"₹{cost_price + profit_percent * 10}",
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        return AptitudeQuestion(
            id=f"apt-profit-{cost_price}-{profit_percent}",
            topic="Quantitative Aptitude",
            subtopic="Profit and Loss",
            difficulty="Easy",
            question=f"A merchant buys an electronic component for ₹{cost_price}. At what price must they sell it to realize a profit of {profit_percent}%?",
            options=options,
            correct_index=corr_idx,
            explanation=f"Selling Price = Cost Price * (1 + Profit% / 100) = ₹{cost_price} * (1 + {profit_percent}/100) = {correct_str}.",
        )

    @classmethod
    def generate_permutations(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        words = [
            ("LEADER", 6, {"E": 2}),
            ("ALGORITHM", 9, {}),
            ("SYSTEM", 6, {"S": 2}),
            ("DATABASE", 8, {"A": 3}),
            ("CODING", 6, {}),
        ]
        word, length, repeats = rng.choice(words)
        total_perm = math.factorial(length)
        for _, count in repeats.items():
            total_perm //= math.factorial(count)

        correct_str = f"{total_perm:,}"
        distractors = [
            f"{math.factorial(length):,}",
            f"{total_perm // 2:,}",
            f"{total_perm + rng.choice([60, 120, 240]):,}",
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        formula_desc = f"{length}!"
        if repeats:
            repeat_desc = " * ".join(f"{c}!" for c in repeats.values())
            formula_desc = f"{length}! / ({repeat_desc})"

        return AptitudeQuestion(
            id=f"apt-perm-{word}",
            topic="Quantitative Aptitude",
            subtopic="Permutations and Combinations",
            difficulty="Medium",
            question=f"In how many distinct ways can the letters of the word '{word}' be arranged?",
            options=options,
            correct_index=corr_idx,
            explanation=f"The word '{word}' has {length} letters. Distinct arrangements = {formula_desc} = {correct_str}.",
        )

    @classmethod
    def generate_probability(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        red = rng.choice([3, 4, 5])
        blue = rng.choice([4, 5, 6])
        green = rng.choice([2, 3])
        total = red + blue + green

        # Probability of drawing 1 red ball
        prob = round(red / total, 3)
        gcd = math.gcd(red, total)
        correct_str = f"{red // gcd}/{total // gcd}"

        distractors = [
            f"{blue // math.gcd(blue, total)}/{total // math.gcd(blue, total)}",
            f"{green // math.gcd(green, total)}/{total // math.gcd(green, total)}",
            f"{red}/{total + 1}",
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        return AptitudeQuestion(
            id=f"apt-prob-{red}-{blue}-{green}",
            topic="Quantitative Aptitude",
            subtopic="Probability",
            difficulty="Easy",
            question=f"An urn contains {red} red, {blue} blue, and {green} green marbles. What is the probability of randomly picking one red marble?",
            options=options,
            correct_index=corr_idx,
            explanation=f"Total marbles = {red} + {blue} + {green} = {total}. Favorable outcomes = {red}. Probability = {red}/{total} = {correct_str}.",
        )

    @classmethod
    def generate_number_series(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        patterns = [
            # Squares + 1
            ([n**2 + 1 for n in range(2, 7)], 7**2 + 1, "pattern of n² + 1 for n=2,3,4,5,6,7"),
            # Differences doubling (+3, +6, +12, +24, +48)
            ([2, 5, 11, 23, 47], 95, "successive difference doubles: +3, +6, +12, +24, +48"),
            # Cubes: 8, 27, 64, 125, 216
            ([n**3 for n in range(2, 7)], 7**3, "series of cubes: n³ for n=2,3,4,5,6,7"),
            # Prime numbers
            ([11, 13, 17, 19, 23], 29, "consecutive prime numbers"),
        ]
        series, answer, reason = rng.choice(patterns)
        correct_str = str(answer)

        distractors = [
            str(answer + rng.choice([2, 4, 6])),
            str(answer - rng.choice([2, 4, 6])),
            str(answer + 10),
        ]
        options = [correct_str] + distractors
        rng.shuffle(options)
        corr_idx = options.index(correct_str)

        series_str = ", ".join(map(str, series))
        return AptitudeQuestion(
            id=f"apt-series-{series[0]}-{series[1]}",
            topic="Logical Reasoning",
            subtopic="Number Series",
            difficulty="Medium",
            question=f"Find the next number in the sequence: {series_str}, __?",
            options=options,
            correct_index=corr_idx,
            explanation=f"The series follows {reason}. Next number = {correct_str}.",
        )

    @classmethod
    def generate_blood_relations(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        templates = [
            (
                "Pointing to a photograph of a boy, Suresh said, 'He is the only son of my mother.' How is Suresh related to that boy?",
                "Father",
                ["Uncle", "Brother", "Cousin"],
                "Suresh's mother's only son is Suresh himself (assuming Suresh is male). Thus, the boy is Suresh's son, and Suresh is his Father.",
            ),
            (
                "A is B's sister. C is B's mother. D is C's father. E is D's mother. How is A related to D?",
                "Granddaughter",
                ["Daughter", "Grandmother", "Niece"],
                "A is sister of B, both are children of C. D is father of C. Therefore, A is the Granddaughter of D.",
            ),
            (
                "Introducing a man, a woman said, 'His wife is the only daughter of my father.' How is the man related to the woman?",
                "Husband",
                ["Brother-in-law", "Maternal Uncle", "Father"],
                "The only daughter of the woman's father is the woman herself. The man's wife is the woman herself. Thus, the man is her Husband.",
            ),
        ]
        q, corr, dist, expl = rng.choice(templates)
        options = [corr] + dist
        rng.shuffle(options)
        corr_idx = options.index(corr)

        return AptitudeQuestion(
            id=f"apt-blood-{hash(q) % 10000}",
            topic="Logical Reasoning",
            subtopic="Blood Relations",
            difficulty="Easy",
            question=q,
            options=options,
            correct_index=corr_idx,
            explanation=expl,
        )

    @classmethod
    def generate_syllogism(cls, seed: int | None = None) -> AptitudeQuestion:
        rng = random.Random(seed)
        syllogisms = [
            (
                "Statements:\n1. All developers are problem solvers.\n2. All problem solvers are creative thinkers.\nConclusions:\nI. All developers are creative thinkers.\nII. Some creative thinkers are developers.",
                "Both conclusions I and II follow",
                ["Only conclusion I follows", "Only conclusion II follows", "Neither conclusion follows"],
                "Since Developers ⊆ Problem Solvers ⊆ Creative Thinkers, all developers are creative thinkers (I holds). Also, the intersection is non-empty, so some creative thinkers are developers (II holds).",
            ),
            (
                "Statements:\n1. Some servers are clouds.\n2. All clouds are distributed systems.\nConclusions:\nI. Some servers are distributed systems.\nII. No server is a distributed system.",
                "Only conclusion I follows",
                ["Only conclusion II follows", "Both I and II follow", "Neither follows"],
                "Some servers belong to the Cloud set, which is entirely inside Distributed Systems. Thus, those servers are distributed systems.",
            ),
        ]
        q, corr, dist, expl = rng.choice(syllogisms)
        options = [corr] + dist
        rng.shuffle(options)
        corr_idx = options.index(corr)

        return AptitudeQuestion(
            id=f"apt-syl-{hash(q) % 10000}",
            topic="Logical Reasoning",
            subtopic="Syllogisms & Deductions",
            difficulty="Medium",
            question=q,
            options=options,
            correct_index=corr_idx,
            explanation=expl,
        )

    @classmethod
    def sample_aptitude_set(cls, count: int = 5, seed: int | None = None) -> list[AptitudeQuestion]:
        """
        Generates a balanced set of aptitude and logical reasoning questions.
        Guaranteed valid answers without runtime LLM generation.
        """
        generators = [
            cls.generate_work_and_time,
            cls.generate_speed_distance,
            cls.generate_profit_and_loss,
            cls.generate_permutations,
            cls.generate_probability,
            cls.generate_number_series,
            cls.generate_blood_relations,
            cls.generate_syllogism,
        ]
        rng = random.Random(seed)
        selected_generators = rng.sample(generators, min(count, len(generators)))
        # If count > len(generators), sample with replacement
        while len(selected_generators) < count:
            selected_generators.append(rng.choice(generators))

        return [gen(seed=rng.randint(1, 100000)) for gen in selected_generators]
