"""
Module 4: Curated Coding Problem Bank.
Provides executable coding problems with input/output specifications,
starter code templates in Python/JS/Java/C++, visible test cases, and hidden evaluation test cases.
"""

from typing import Any
from pydantic import BaseModel
from app.integrations.judge0_client import TestCase


class CodingProblem(BaseModel):
    id: str
    section: str = "coding"
    title: str
    difficulty: str  # Easy, Medium, Hard
    topics: list[str]
    companies: list[str]
    description: str
    constraints: list[str]
    starter_code: dict[str, str]  # python, javascript, java, cpp
    visible_test_cases: list[TestCase]
    hidden_test_cases: list[TestCase]


CURATED_CODING_PROBLEMS: list[dict[str, Any]] = [
    {
        "id": "code-two-sum",
        "title": "Two Sum Target Indices",
        "difficulty": "Easy",
        "topics": ["Arrays", "Hash Table"],
        "companies": ["amazon", "google", "microsoft", "meta", "flipkart"],
        "description": (
            "Given an array of integers `nums` and an integer `target`, return indices of the two numbers such that they add up to `target`.\n"
            "Assume each input has exactly one solution, and you may not use the same element twice. Return the indices sorted in ascending order on a single line separated by space."
        ),
        "constraints": [
            "2 <= nums.length <= 10^4",
            "-10^9 <= nums[i] <= 10^9",
            "-10^9 <= target <= 10^9",
            "Exactly one valid answer exists.",
        ],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    lines = sys.stdin.read().split()\n"
                "    if not lines:\n"
                "        return\n"
                "    target = int(lines[0])\n"
                "    nums = [int(x) for x in lines[1:]]\n"
                "    \n"
                "    # Write your solution here\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const input = fs.readFileSync(0, 'utf-8').trim().split(/\\s+/);\n"
                "  if (input.length <= 1) return;\n"
                "  const target = parseInt(input[0], 10);\n"
                "  const nums = input.slice(1).map(Number);\n\n"
                "  // Write your solution here\n"
                "}\n\n"
                "solve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="9\n2 7 11 15", expected_output="0 1", is_hidden=False, weight=1.0),
            TestCase(input="6\n3 2 4", expected_output="1 2", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="6\n3 3", expected_output="0 1", is_hidden=True, weight=1.0),
            TestCase(input="0\n-3 4 3 90", expected_output="0 2", is_hidden=True, weight=1.0),
            TestCase(input="100\n10 20 30 40 50 60 70", expected_output="3 5", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-longest-substring",
        "title": "Longest Substring Without Repeating Characters",
        "difficulty": "Medium",
        "topics": ["Strings", "Sliding Window", "Hash Table"],
        "companies": ["amazon", "microsoft", "google", "uber", "adobe"],
        "description": (
            "Given a string `s`, find the length of the longest substring without repeating characters.\n"
            "Input is provided via standard input as a single line string. Output the integer length."
        ),
        "constraints": [
            "0 <= s.length <= 5 * 10^4",
            "`s` consists of English letters, digits, symbols and spaces.",
        ],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    s = sys.stdin.readline().rstrip('\\r\\n')\n"
                "    # Write your solution here\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const s = fs.readFileSync(0, 'utf-8').replace(/\\r?\\n$/, '');\n"
                "  // Write your solution here\n"
                "}\n\n"
                "solve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="abcabcbb", expected_output="3", is_hidden=False, weight=1.0),
            TestCase(input="bbbbb", expected_output="1", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="pwwkew", expected_output="3", is_hidden=True, weight=1.0),
            TestCase(input="", expected_output="0", is_hidden=True, weight=1.0),
            TestCase(input="dvdf", expected_output="3", is_hidden=True, weight=1.0),
            TestCase(input="aab!xyz12a", expected_output="8", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-merge-intervals",
        "title": "Merge Overlapping Intervals",
        "difficulty": "Medium",
        "topics": ["Arrays", "Sorting"],
        "companies": ["google", "amazon", "uber", "microsoft", "salesforce"],
        "description": (
            "Given an array of intervals where intervals[i] = [start_i, end_i], merge all overlapping intervals, "
            "and output the non-overlapping intervals in ascending order.\n"
            "Input format: First line integer N (number of intervals). Next N lines each contain two integers: start and end."
        ),
        "constraints": [
            "1 <= intervals.length <= 10^4",
            "intervals[i].length == 2",
            "0 <= start_i <= end_i <= 10^4",
        ],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    lines = sys.stdin.read().split()\n"
                "    if not lines:\n"
                "        return\n"
                "    n = int(lines[0])\n"
                "    intervals = []\n"
                "    idx = 1\n"
                "    for _ in range(n):\n"
                "        intervals.append([int(lines[idx]), int(lines[idx+1])])\n"
                "        idx += 2\n"
                "    \n"
                "    # Write your solution here\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const input = fs.readFileSync(0, 'utf-8').trim().split(/\\s+/);\n"
                "  if (!input.length) return;\n"
                "  const n = parseInt(input[0], 10);\n"
                "  const intervals = [];\n"
                "  let idx = 1;\n"
                "  for (let i = 0; i < n; i++) {\n"
                "    intervals.push([parseInt(input[idx], 10), parseInt(input[idx+1], 10)]);\n"
                "    idx += 2;\n"
                "  }\n\n"
                "  // Write your solution here\n"
                "}\n\n"
                "solve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="4\n1 3\n2 6\n8 10\n15 18", expected_output="1 6\n8 10\n15 18", is_hidden=False, weight=1.0),
            TestCase(input="2\n1 4\n4 5", expected_output="1 5", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1\n1 4", expected_output="1 4", is_hidden=True, weight=1.0),
            TestCase(input="3\n1 4\n0 4\n2 3", expected_output="0 4", is_hidden=True, weight=1.0),
            TestCase(input="3\n1 4\n2 3\n5 8", expected_output="1 4\n5 8", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-max-subarray",
        "title": "Maximum Subarray (Kadane's Algorithm)",
        "difficulty": "Easy",
        "topics": ["Arrays", "Dynamic Programming"],
        "companies": ["microsoft", "amazon", "apple", "adobe", "cisco"],
        "description": (
            "Given an integer array `nums`, find the subarray with the largest sum, and return its sum.\n"
            "Input format: Space-separated integers on standard input."
        ),
        "constraints": [
            "1 <= nums.length <= 10^5",
            "-10^4 <= nums[i] <= 10^4",
        ],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    nums = [int(x) for x in sys.stdin.read().split()]\n"
                "    if not nums:\n"
                "        return\n"
                "    # Write your solution here\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const nums = fs.readFileSync(0, 'utf-8').trim().split(/\\s+/).map(Number);\n"
                "  if (!nums.length) return;\n"
                "  // Write your solution here\n"
                "}\n\n"
                "solve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="-2 1 -3 4 -1 2 1 -5 4", expected_output="6", is_hidden=False, weight=1.0),
            TestCase(input="1", expected_output="1", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="5 4 -1 7 8", expected_output="23", is_hidden=True, weight=1.0),
            TestCase(input="-5 -2 -8 -1", expected_output="-1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-subarray-sum-k",
        "title": "Subarray Sum Equals K",
        "difficulty": "Medium",
        "topics": ["Arrays", "Hash Table", "Prefix Sum"],
        "companies": ["amazon", "google", "microsoft", "uber", "facebook", "meta"],
        "description": (
            "Given an integer array `nums` and an integer `k`, return the total number of contiguous subarrays whose sum equals `k`.\n"
            "Input format: First line contains integer `k`. Second line contains space-separated integers `nums`."
        ),
        "constraints": [
            "1 <= nums.length <= 2 * 10^4",
            "-1000 <= nums[i] <= 1000",
            "-10^7 <= k <= 10^7",
            "Aim for O(N) time and O(N) space using prefix sum + hash map.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="2\n1 1 1", expected_output="2", is_hidden=False, weight=1.0),
            TestCase(input="3\n1 2 3", expected_output="2", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="0\n1 -1 0", expected_output="3", is_hidden=True, weight=1.0),
            TestCase(input="-1\n-1 -1 1", expected_output="1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-number-of-islands",
        "title": "Number of Islands in 2D Grid",
        "difficulty": "Medium",
        "topics": ["Graphs", "Depth-First Search", "Breadth-First Search", "Matrix"],
        "companies": ["amazon", "google", "microsoft", "bloomberg", "uber"],
        "description": (
            "Given an m x n 2D grid of '1's (land) and '0's (water), count the number of islands.\n"
            "An island is surrounded by water and formed by connecting adjacent lands horizontally or vertically.\n"
            "Input format: First line contains two integers `m n`. Next `m` lines contain strings of '0' and '1' of length `n`."
        ),
        "constraints": [
            "1 <= m, n <= 300",
            "grid[i][j] is '0' or '1'.",
            "Target O(m * n) time complexity.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="4 5\n11110\n11010\n11000\n00000", expected_output="1", is_hidden=False, weight=1.0),
            TestCase(input="4 5\n11000\n11000\n00100\n00011", expected_output="3", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1 1\n0", expected_output="0", is_hidden=True, weight=1.0),
            TestCase(input="2 2\n10\n01", expected_output="2", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-bst-range-trim",
        "title": "Range Sum & Pruning in a Binary Search Tree",
        "difficulty": "Medium",
        "topics": ["Trees", "Binary Search Trees", "Recursion", "Depth-First Search"],
        "companies": ["amazon", "microsoft", "adobe", "salesforce"],
        "description": (
            "Given the values inserted into a Binary Search Tree (or tree nodes given in level-order where -1 is null) and range `[L, R]`, "
            "compute the sum of all node values lying within `[L, R]` (inclusive) by pruning branches outside `[L, R]`.\n"
            "Input format: First line has two integers `L R`. Second line has space-separated level-order node values (-1 means null)."
        ),
        "constraints": [
            "1 <= Number of nodes <= 10^4",
            "0 <= L <= R <= 10^5",
            "Prune subtrees using BST ordering properties for better than O(N) average traversal.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="7 15\n10 5 15 3 7 -1 18", expected_output="32", is_hidden=False, weight=1.0),
            TestCase(input="6 10\n10 5 15 3 7 13 18 1 -1 6", expected_output="23", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1 5\n10 5 15 3 7 -1 18", expected_output="8", is_hidden=True, weight=1.0),
            TestCase(input="20 30\n10 5 15", expected_output="0", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-rotated-search",
        "title": "Search in Rotated Sorted Array",
        "difficulty": "Medium",
        "topics": ["Arrays", "Binary Search"],
        "companies": ["amazon", "microsoft", "google", "uber", "adobe", "walmart"],
        "description": (
            "An integer array sorted in ascending order with distinct values was rotated at an unknown pivot index. "
            "Given the rotated array `nums` and an integer `target`, return the index of `target` if it is in `nums`, or `-1` if not. "
            "Your algorithm must run in O(log N) runtime complexity.\n"
            "Input format: First line contains `target`. Second line contains space-separated integers `nums`."
        ),
        "constraints": [
            "1 <= nums.length <= 10^4",
            "All values of nums are unique.",
            "Must achieve O(log N) time complexity.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="0\n4 5 6 7 0 1 2", expected_output="4", is_hidden=False, weight=1.0),
            TestCase(input="3\n4 5 6 7 0 1 2", expected_output="-1", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1\n1", expected_output="0", is_hidden=True, weight=1.0),
            TestCase(input="5\n3 1 2", expected_output="-1", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-valid-parentheses",
        "title": "Balanced Brackets & Expression Validator",
        "difficulty": "Easy",
        "topics": ["Strings", "Stack"],
        "companies": ["amazon", "google", "microsoft", "goldman-sachs", "jpmorgan-chase", "paypal"],
        "description": (
            "Given a string `s` containing just the characters '(', ')', '{', '}', '[' and ']', determine if the input string is valid.\n"
            "Print `true` if every opening bracket is closed by the same type of bracket in the correct order, else print `false`."
        ),
        "constraints": [
            "1 <= s.length <= 10^4",
            "s consists of parentheses only '()[]{}'.",
            "Aim for O(N) time and O(N) space.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="()[]{}", expected_output="true", is_hidden=False, weight=1.0),
            TestCase(input="([)]", expected_output="false", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="{[]}", expected_output="true", is_hidden=True, weight=1.0),
            TestCase(input="(((", expected_output="false", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-house-robber-dp",
        "title": "Maximum Non-Adjacent Sum (DP Optimization)",
        "difficulty": "Medium",
        "topics": ["Arrays", "Dynamic Programming"],
        "companies": ["google", "amazon", "microsoft", "cisco", "flipkart", "intuit"],
        "description": (
            "Given an integer array `nums` representing values stored at consecutive nodes along a street, "
            "compute the maximum total sum you can collect without selecting two adjacent indices.\n"
            "Input format: Space-separated integers `nums` on a single line."
        ),
        "constraints": [
            "1 <= nums.length <= 10^4",
            "0 <= nums[i] <= 400",
            "Target O(N) time and O(1) space using rolling DP state.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="1 2 3 1", expected_output="4", is_hidden=False, weight=1.0),
            TestCase(input="2 7 9 3 1", expected_output="12", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="2 1 1 2", expected_output="4", is_hidden=True, weight=1.0),
            TestCase(input="5", expected_output="5", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-coin-change-dp",
        "title": "Minimum Coins for Target Amount",
        "difficulty": "Medium",
        "topics": ["Dynamic Programming", "Breadth-First Search"],
        "companies": ["amazon", "google", "microsoft", "visa", "razorpay", "phonepe"],
        "description": (
            "Given an integer array `coins` of distinct denominations and an integer `amount`, return the fewest number of coins "
            "needed to make up that amount. If that amount cannot be made up by any combination of the coins, output `-1`.\n"
            "Input format: First line contains `amount`. Second line contains space-separated integer `coins`."
        ),
        "constraints": [
            "1 <= coins.length <= 12",
            "0 <= amount <= 10^4",
            "Target O(amount * len(coins)) time.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="11\n1 2 5", expected_output="3", is_hidden=False, weight=1.0),
            TestCase(input="3\n2", expected_output="-1", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="0\n1", expected_output="0", is_hidden=True, weight=1.0),
            TestCase(input="6249\n186 419 83 408", expected_output="20", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-course-schedule",
        "title": "Course Schedule Prerequisite Cycle Check",
        "difficulty": "Medium",
        "topics": ["Graphs", "Topological Sort", "Depth-First Search"],
        "companies": ["uber", "amazon", "google", "microsoft", "salesforce", "nvidia"],
        "description": (
            "There are `numCourses` labeled from 0 to `numCourses - 1`. You are given prerequisites pairs `(a, b)` meaning you must take course `b` before course `a`. "
            "Print `true` if it is possible to finish all courses (no dependency cycle), else `false`.\n"
            "Input format: First line `numCourses M` (number of edges). Next `M` lines contain two integers `a b`."
        ),
        "constraints": [
            "1 <= numCourses <= 2000",
            "0 <= M <= 5000",
            "Target O(V + E) topological sort / cycle detection.",
        ],
        "starter_code": {
            "python": "import sys\n\ndef solve():\n    pass\n\nif __name__ == '__main__':\n    solve()\n",
            "javascript": "const fs = require('fs');\n\nfunction solve() {\n}\n\nsolve();\n",
        },
        "visible_test_cases": [
            TestCase(input="2 1\n1 0", expected_output="true", is_hidden=False, weight=1.0),
            TestCase(input="2 2\n1 0\n0 1", expected_output="false", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="4 3\n1 0\n2 1\n3 2", expected_output="true", is_hidden=True, weight=1.0),
            TestCase(input="3 3\n0 1\n1 2\n2 0", expected_output="false", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-climbing-stairs",
        "title": "Climbing Stairs Ways",
        "difficulty": "Easy",
        "topics": ["Dynamic Programming", "Recursion"],
        "companies": ["google", "adobe", "walmart", "amazon"],
        "description": (
            "You are climbing a staircase taking `n` steps to reach the top. Each time you can climb 1 or 2 steps.\n"
            "Given a single integer `n` from stdin, print the number of distinct ways to reach the top."
        ),
        "constraints": ["1 <= n <= 45"],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    data = sys.stdin.read().strip()\n"
                "    if not data:\n"
                "        return\n"
                "    n = int(data)\n"
                "    # Print distinct ways to climb n stairs\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const s = fs.readFileSync(0, 'utf-8').trim();\n"
                "  if (!s) return;\n"
                "  const n = parseInt(s, 10);\n"
                "  // console.log(ways)\n"
                "}\n\nsolve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="2", expected_output="2", is_hidden=False, weight=1.0),
            TestCase(input="3", expected_output="3", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="1", expected_output="1", is_hidden=True, weight=1.0),
            TestCase(input="5", expected_output="8", is_hidden=True, weight=1.0),
            TestCase(input="10", expected_output="89", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-best-time-stock",
        "title": "Best Time to Buy and Sell Stock",
        "difficulty": "Easy",
        "topics": ["Arrays", "Greedy", "Dynamic Programming"],
        "companies": ["goldman-sachs", "morgan-stanley", "jpmorgan-chase", "amazon"],
        "description": (
            "Given daily stock prices separated by spaces on stdin, find the maximum profit from one buy followed by one future sell.\n"
            "If no profit is possible, print 0."
        ),
        "constraints": ["1 <= prices.length <= 10^5", "0 <= prices[i] <= 10^4"],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    prices = [int(x) for x in sys.stdin.read().split()]\n"
                "    if not prices:\n"
                "        return\n"
                "    # Print maximum profit\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const raw = fs.readFileSync(0, 'utf-8').trim();\n"
                "  if (!raw) return;\n"
                "  const prices = raw.split(/\\s+/).map(Number);\n"
                "}\n\nsolve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="7 1 5 3 6 4", expected_output="5", is_hidden=False, weight=1.0),
            TestCase(input="7 6 4 3 1", expected_output="0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="2 4 1", expected_output="2", is_hidden=True, weight=1.0),
            TestCase(input="1 2 3 4 5", expected_output="4", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-product-except-self",
        "title": "Product of Array Except Self",
        "difficulty": "Medium",
        "topics": ["Arrays", "Prefix Sum"],
        "companies": ["uber", "microsoft", "atlassian", "flipkart"],
        "description": (
            "Given integers `nums` on stdin separated by spaces, print the array `answer` separated by spaces "
            "where `answer[i]` equals the product of all elements except `nums[i]` without using division."
        ),
        "constraints": ["2 <= nums.length <= 10^5", "-30 <= nums[i] <= 30"],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    nums = [int(x) for x in sys.stdin.read().split()]\n"
                "    if not nums:\n"
                "        return\n"
                "    # Print space-separated products\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const raw = fs.readFileSync(0, 'utf-8').trim();\n"
                "  if (!raw) return;\n"
                "  const nums = raw.split(/\\s+/).map(Number);\n"
                "}\n\nsolve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="1 2 3 4", expected_output="24 12 8 6", is_hidden=False, weight=1.0),
            TestCase(input="-1 1 0 -3 3", expected_output="0 0 9 0 0", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="2 3 4 5", expected_output="60 40 30 24", is_hidden=True, weight=1.0),
            TestCase(input="0 0 5", expected_output="0 0 0", is_hidden=True, weight=1.0),
        ],
    },
    {
        "id": "code-valid-anagram",
        "title": "Valid Anagram Check",
        "difficulty": "Easy",
        "topics": ["Strings", "Hashing"],
        "companies": ["paypal", "salesforce", "oracle", "cisco"],
        "description": (
            "Given two strings `s` and `t` on two lines of stdin, print `true` if `t` is an anagram of `s`, and `false` otherwise."
        ),
        "constraints": ["1 <= s.length, t.length <= 5 * 10^4", "s and t consist of lowercase English letters."],
        "starter_code": {
            "python": (
                "import sys\n\n"
                "def solve():\n"
                "    lines = sys.stdin.read().splitlines()\n"
                "    s = lines[0].strip() if len(lines) > 0 else ''\n"
                "    t = lines[1].strip() if len(lines) > 1 else ''\n"
                "    # Print 'true' or 'false'\n"
                "    pass\n\n"
                "if __name__ == '__main__':\n"
                "    solve()\n"
            ),
            "javascript": (
                "const fs = require('fs');\n\n"
                "function solve() {\n"
                "  const lines = fs.readFileSync(0, 'utf-8').split(/\\r?\\n/);\n"
                "  const s = (lines[0] || '').trim();\n"
                "  const t = (lines[1] || '').trim();\n"
                "}\n\nsolve();\n"
            ),
        },
        "visible_test_cases": [
            TestCase(input="anagram\nnagaram", expected_output="true", is_hidden=False, weight=1.0),
            TestCase(input="rat\ncar", expected_output="false", is_hidden=False, weight=1.0),
        ],
        "hidden_test_cases": [
            TestCase(input="listen\nsilent", expected_output="true", is_hidden=True, weight=1.0),
            TestCase(input="ab\na", expected_output="false", is_hidden=True, weight=1.0),
        ],
    },
]

from app.services.oa_engine.coding_bank_extra import EXTRA_CURATED_CODING_PROBLEMS  # noqa: E402

CURATED_CODING_PROBLEMS.extend(EXTRA_CURATED_CODING_PROBLEMS)


def _enrich_problem(raw: dict[str, Any]) -> CodingProblem:
    title = str(raw.get("title") or "Problem")
    merged = {
        "python": (
            f"# Solution for: {title}\n"
            "import sys\n\n"
            "def solve():\n"
            "    data = sys.stdin.read().strip().splitlines()\n"
            "    # Write your solution here\n\n"
            "if __name__ == '__main__':\n"
            "    solve()\n"
        ),
        "javascript": (
            f"// Solution for: {title}\n"
            "const fs = require('fs');\n\n"
            "function solve() {\n"
            "  const input = fs.readFileSync(0, 'utf-8').trim().split(/\\n/);\n"
            "  // Write your solution here\n"
            "}\n\n"
            "solve();\n"
        ),
        "java": (
            f"// Solution for: {title}\n"
            "import java.io.*;\n"
            "import java.util.*;\n\n"
            "public class Main {\n"
            "    public static void main(String[] args) throws Exception {\n"
            "        BufferedReader br = new BufferedReader(new InputStreamReader(System.in));\n"
            "        // Write your solution here\n"
            "    }\n"
            "}\n"
        ),
        "cpp": (
            f"// Solution for: {title}\n"
            "#include <bits/stdc++.h>\n"
            "using namespace std;\n\n"
            "int main() {\n"
            "    ios::sync_with_stdio(false);\n"
            "    cin.tie(nullptr);\n"
            "    // Write your solution here\n"
            "    return 0;\n"
            "}\n"
        ),
        "c": (
            f"// Solution for: {title}\n"
            "#include <stdio.h>\n"
            "#include <stdlib.h>\n\n"
            "int main(void) {\n"
            "    // Write your solution here\n"
            "    return 0;\n"
            "}\n"
        ),
        **(raw.get("starter_code") or {}),
    }
    data = dict(raw)
    data["starter_code"] = merged
    return CodingProblem(**data)


class CodingBank:
    """
    Curated coding problem provider for OA simulations.
    """

    @classmethod
    def get_all(cls) -> list[CodingProblem]:
        return [_enrich_problem(p) for p in CURATED_CODING_PROBLEMS]

    @classmethod
    def get_by_id(cls, problem_id: str) -> CodingProblem | None:
        for p in CURATED_CODING_PROBLEMS:
            if p["id"] == problem_id:
                return _enrich_problem(p)
        return None

    @classmethod
    def sample_for_company(
        cls,
        company_slug: str | None = None,
        count: int = 2,
    ) -> list[CodingProblem]:
        all_problems = [_enrich_problem(p) for p in CURATED_CODING_PROBLEMS]
        if company_slug:
            matched = [p for p in all_problems if company_slug in p.companies]
            if len(matched) >= count:
                return matched[:count]
            elif matched:
                remaining = [p for p in all_problems if p not in matched]
                return matched + remaining[: count - len(matched)]
        return all_problems[:count]
