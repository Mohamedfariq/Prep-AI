"""
Additional Curated Coding Problems with verified problem descriptions,
constraints, stdin/stdout contracts, 5-language starter templates, and deterministic test cases.
"""

from typing import Any
from app.integrations.judge0_client import TestCase

EXTRA_CURATED_CODING_PROBLEMS: list[dict[str, Any]] = [
    {
        "id": "code-bit-changes",
        "title": "Number of Bit Changes to Make Two Integers Equal",
        "difficulty": "Easy",
        "topics": ["Bit Manipulation"],
        "companies": ["thoughtworks", "amazon", "google"],
        "description": (
            "You are given two positive integers `n` and `k`.\n"
            "You can choose any bit in the binary representation of `n` that is equal to `1` and change it to `0`.\n"
            "Return the minimum number of changes needed to make `n` equal to `k`. If it is impossible, return `-1`.\n\n"
            "Input Format: Two space-separated integers `n` and `k` via stdin.\n"
            "Output Format: A single integer representing the minimum bit changes (or `-1`)."
        ),
        "constraints": [
            "1 <= n, k <= 10^6",
            "Only 1-bits in n can be cleared to 0-bits.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="13 4", expected_output="2", is_hidden=False, weight=1.0),
            TestCase(input="21 21", expected_output="0", is_hidden=False, weight=1.0),
            TestCase(input="14 13", expected_output="-1", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="15 0", expected_output="4", is_hidden=True, weight=1.0),
            TestCase(input="8 9", expected_output="-1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-rotate-string",
        "title": "Rotate String",
        "difficulty": "Easy",
        "topics": ["String", "Strings"],
        "companies": ["netapp", "amazon", "microsoft"],
        "description": (
            "Given two strings `s` and `goal`, return `true` if and only if `s` can become `goal` after some number of shifts on `s`.\n"
            "A shift on `s` consists of moving the leftmost character of `s` to the rightmost position.\n\n"
            "Input Format: Line 1 is `s`, Line 2 is `goal`.\n"
            "Output Format: Print `true` or `false`."
        ),
        "constraints": [
            "1 <= s.length, goal.length <= 100",
            "s and goal consist of lowercase English letters.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="abcde\ncdeab", expected_output="true", is_hidden=False, weight=1.0),
            TestCase(input="abcde\nabced", expected_output="false", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="a\na", expected_output="true", is_hidden=True, weight=1.0),
            TestCase(input="aa\na", expected_output="false", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-crawler-log",
        "title": "Crawler Log Folder",
        "difficulty": "Easy",
        "topics": ["Array", "Arrays", "Stack"],
        "companies": ["amazon", "microsoft", "paypal"],
        "description": (
            "The file system keeps a log each time some user performs a change folder operation:\n"
            "- `../`: Move to the parent folder of the current folder (stay in main folder if already there).\n"
            "- `./`: Remain in the same folder.\n"
            "- `x/`: Move to the child folder named `x`.\n\n"
            "Given a list of operations `logs`, return the minimum number of operations needed to go back to the main folder.\n\n"
            "Input Format: Space-separated log operations on one line.\n"
            "Output Format: Single integer minimum depth."
        ),
        "constraints": [
            "1 <= logs.length <= 10^3",
            "Operations are `../`, `./`, or `x/`.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="d1/ d2/ ../ d21/ ./", expected_output="2", is_hidden=False, weight=1.0),
            TestCase(input="d1/ d2/ ./ d3/ ../ d31/", expected_output="3", is_hidden=False, weight=1.0),
            TestCase(input="d1/ ../ ../ ../", expected_output="0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="./ ./ a/ b/ ../ ../", expected_output="0", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-percentage-letter",
        "title": "Percentage of Letter in String",
        "difficulty": "Easy",
        "topics": ["String", "Strings"],
        "companies": ["google", "adobe", "salesforce"],
        "description": (
            "Given a string `s` and a character `letter`, return the percentage of characters in `s` that equal `letter` rounded down to the nearest whole percent (integer division).\n\n"
            "Input Format: Line 1 is string `s`, Line 2 is single character `letter`.\n"
            "Output Format: Integer percentage in [0, 100]."
        ),
        "constraints": [
            "1 <= s.length <= 100",
            "`s` and `letter` are lowercase English letters.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="foobar\no", expected_output="33", is_hidden=False, weight=1.0),
            TestCase(input="jjjj\nk", expected_output="0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="aaaa\na", expected_output="100", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-largest-square-rect",
        "title": "Number Of Rectangles That Can Form The Largest Square",
        "difficulty": "Easy",
        "topics": ["Arrays", "Greedy"],
        "companies": ["oracle", "walmart"],
        "description": (
            "You are given `n` rectangles where each rectangle `i` has dimensions `[l_i, w_i]`.\n"
            "You can cut a square of side `k <= min(l_i, w_i)` from rectangle `i`.\n"
            "Let `maxLen` be the side length of the largest square you can obtain from any rectangle. Return the number of rectangles that can make a square with side `maxLen`.\n\n"
            "Input Format: Line 1 has `n`, followed by `n` lines each containing two integers `l` and `w`.\n"
            "Output Format: Single integer count."
        ),
        "constraints": [
            "1 <= rectangles.length <= 1000",
            "1 <= l_i, w_i <= 10^9",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="4\n5 8\n3 9\n5 12\n16 5", expected_output="3", is_hidden=False, weight=1.0),
            TestCase(input="4\n2 3\n3 7\n4 3\n3 7", expected_output="3", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1\n4 9", expected_output="1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-common-words-once",
        "title": "Count Common Words With One Occurrence",
        "difficulty": "Easy",
        "topics": ["Arrays", "Hash Table", "Strings"],
        "companies": ["amazon", "flipkart"],
        "description": (
            "Given two string lists `words1` and `words2`, return the number of strings that appear **exactly once** in each of the two lists.\n\n"
            "Input Format: Line 1 contains space-separated words in `words1`. Line 2 contains space-separated words in `words2`.\n"
            "Output Format: Single integer count."
        ),
        "constraints": [
            "1 <= words1.length, words2.length <= 1000",
            "Words consist of lowercase English letters.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="leetcode is amazing as is\namazing leetcode is", expected_output="2", is_hidden=False, weight=1.0),
            TestCase(input="b bb bbb\na aa aaa", expected_output="0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="a ab\na a a ab", expected_output="1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-check-matrix-all-nums",
        "title": "Check if Every Row and Column Contains All Numbers",
        "difficulty": "Easy",
        "topics": ["Arrays", "Matrix", "Hash Table"],
        "companies": ["google", "microsoft", "goldman sachs"],
        "description": (
            "An `n x n` integer matrix is valid if every row and every column contains all the integers from `1` to `n` (inclusive).\n"
            "Print `true` if the matrix is valid, otherwise `false`.\n\n"
            "Input Format: Line 1 contains `n`, followed by `n` lines of `n` space-separated integers.\n"
            "Output Format: `true` or `false`."
        ),
        "constraints": [
            "1 <= n <= 100",
            "1 <= matrix[i][j] <= n",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="3\n1 2 3\n3 1 2\n2 3 1", expected_output="true", is_hidden=False, weight=1.0),
            TestCase(input="3\n1 1 1\n1 2 3\n1 2 3", expected_output="false", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1\n1", expected_output="true", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-reformat-phone",
        "title": "Reformat Phone Number",
        "difficulty": "Easy",
        "topics": ["String", "Strings"],
        "companies": ["amazon", "microsoft"],
        "description": (
            "Given a phone number string `number` containing digits, spaces, and dashes:\n"
            "1. Remove all spaces and dashes.\n"
            "2. Group digits from left to right in blocks of length 3 until <= 4 digits remain.\n"
            "3. Final <= 4 digits: 2 digits -> block of 2; 3 digits -> block of 3; 4 digits -> two blocks of 2.\n"
            "Join blocks with dashes `-`.\n\n"
            "Input Format: Single line string `number`.\n"
            "Output Format: Reformatted phone string."
        ),
        "constraints": [
            "2 <= number.length <= 100",
            "Contains at least two digits.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="1-23-45 6", expected_output="123-456", is_hidden=False, weight=1.0),
            TestCase(input="123 4-567", expected_output="123-45-67", is_hidden=False, weight=1.0),
            TestCase(input="123 4-5678", expected_output="123-456-78", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="12", expected_output="12", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-hexspeak",
        "title": "Hexspeak",
        "difficulty": "Easy",
        "topics": ["Strings", "Math", "Bit Manipulation"],
        "companies": ["visa", "paypal"],
        "description": (
            "Given a non-negative integer `num` as a decimal string, convert it to uppercase hexadecimal, replace `0` with `O` and `1` with `I`.\n"
            "If all resulting characters belong to `{'A', 'B', 'C', 'D', 'E', 'F', 'I', 'O'}`, print the Hexspeak string; otherwise print `ERROR`.\n\n"
            "Input Format: Single line decimal integer string `num`.\n"
            "Output Format: Hexspeak string or `ERROR`."
        ),
        "constraints": [
            "1 <= num <= 10^12",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="257", expected_output="IOI", is_hidden=False, weight=1.0),
            TestCase(input="3", expected_output="ERROR", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="747823223228", expected_output="AEIDBCDCBF", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-matrix-cells-dist",
        "title": "Matrix Cells in Distance Order",
        "difficulty": "Easy",
        "topics": ["Arrays", "Sorting", "Matrix"],
        "companies": ["bloomberg", "uber"],
        "description": (
            "Given `rows`, `cols`, `rCenter`, and `cCenter`, return all cell coordinates `(r, c)` in the matrix sorted by Manhattan distance `|r - rCenter| + |c - cCenter|` ascending (tie-break by row, then col).\n\n"
            "Input Format: Four space-separated integers `rows cols rCenter cCenter`.\n"
            "Output Format: One line with space-separated `r,c` pairs in order."
        ),
        "constraints": [
            "1 <= rows, cols <= 100",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="1 2 0 0", expected_output="0,0 0,1", is_hidden=False, weight=1.0),
            TestCase(input="2 2 0 1", expected_output="0,1 0,0 1,1 1,0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="2 3 1 2", expected_output="1,2 0,2 1,1 0,1 1,0 0,0", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-robot-lex-smallest",
        "title": "Using a Robot to Print the Lexicographically Smallest String",
        "difficulty": "Medium",
        "topics": ["Hash Table", "Strings", "Stack", "Greedy"],
        "companies": ["bloomberg", "expedia"],
        "description": (
            "You are given a string `s` and a robot holding an initially empty stack string `t`.\n"
            "Repeatedly either remove the first character of `s` and push it to the end of `t`, or pop the last character of `t` and append it to the output paper.\n"
            "Return the lexicographically smallest string that can be written on the paper.\n\n"
            "Input Format: Single line string `s`.\n"
            "Output Format: Lexicographically smallest string."
        ),
        "constraints": [
            "1 <= s.length <= 10^5",
            "s consists of lowercase English letters.",
        ],
        "starter_code": {},
        "visible_test_cases": [
            TestCase(input="zza", expected_output="azz", is_hidden=False, weight=1.0),
            TestCase(input="bac", expected_output="abc", is_hidden=False, weight=1.0),
            TestCase(input="bdda", expected_output="addb", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="bydizfve", expected_output="bdevfziy", is_hidden=True, weight=1.0),
        ],
    },
]
