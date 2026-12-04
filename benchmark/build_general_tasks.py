"""General (non-SpectoV) benchmark tasks: maths, coding, reasoning, summarisation, general facts.

The SpectoV benchmark is all enterprise questions; routing also has to handle questions that
need no company data. Every answer here is checkable: computed numbers, unit tests for code,
exact answers for reasoning and facts, required key points for summaries.

Usage: python3 benchmark/build_general_tasks.py   -> benchmark/general_tasks.jsonl
"""
from __future__ import annotations

import json
import os
import random
from datetime import date, timedelta

rng = random.Random(20261203)
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "general_tasks.jsonl")
items: list[dict] = []


def add(kind: str, q: str, expected: str, answer_type: str, tier: int, **extra) -> None:
    items.append({"id": f"G-{len(items) + 1:03d}", "benchmark_type": f"general_{kind}", "question": q,
                  "expected_answer": expected, "answer_type": answer_type, "complexity_tier": tier,
                  "difficulty": ["Easy", "Medium", "Hard", "Expert"][tier - 1], "answerable": True,
                  "must_flag_synthetic": False, "must_recommend_verification": False, "evidence_ids": "",
                  "trust_label": "GENERAL", **extra})


def fmt(v: float) -> str:
    return f"{v:,.2f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"


# ---------------- maths (60)
for _ in range(20):
    a, b = rng.randint(12, 999), rng.randint(3, 99)
    op = rng.choice(["*", "+", "-"])
    v = {"*": a * b, "+": a + b, "-": a - b}[op]
    add("math", f"What is {a} {op} {b}?", fmt(v), "numeric", 1)
for _ in range(15):
    p, n = rng.choice([5, 12, 15, 18, 25, 40]), rng.randint(200, 9000)
    add("math", f"What is {p}% of {n:,}?", fmt(p * n / 100), "numeric", 1)
for _ in range(15):
    total, num, den = rng.choice([24, 32, 40, 48, 56]), rng.choice([1, 3, 5]), 8
    girls = total * num // den
    add("math", f"A class has {total} students and {num}/{den} of them are girls. How many boys are there?",
        fmt(total - girls), "numeric", 2)
for _ in range(10):
    principal, r, years = rng.choice([10000, 25000, 50000]), rng.choice([6, 8, 10]), rng.choice([2, 3, 4])
    v = round(principal * (1 + r / 100) ** years, 2)
    add("math", f"Step by step: what is the value of ₹{principal:,} invested at {r}% per year, compounded annually, after {years} years? "
        "Round to two decimals.", fmt(v), "numeric", 3)

# ---------------- coding (36)
CODE = [
    (1, "reverse_string(s)", "returns the string reversed", "def reverse_string(s):\n    return s[::-1]",
     ["assert reverse_string('abc') == 'cba'", "assert reverse_string('') == ''"]),
    (1, "is_palindrome(s)", "returns True if s reads the same backwards, ignoring case and spaces",
     "def is_palindrome(s):\n    t = ''.join(s.lower().split())\n    return t == t[::-1]",
     ["assert is_palindrome('Never odd or even')", "assert not is_palindrome('abc')"]),
    (1, "count_vowels(s)", "returns the number of vowels (a, e, i, o, u, case-insensitive)",
     "def count_vowels(s):\n    return sum(c in 'aeiou' for c in s.lower())",
     ["assert count_vowels('Hello World') == 3", "assert count_vowels('xyz') == 0"]),
    (2, "fizzbuzz(n)", "returns a list of strings for 1..n using the FizzBuzz rules",
     "def fizzbuzz(n):\n    out = []\n    for i in range(1, n + 1):\n        s = ('Fizz' if i % 3 == 0 else '') + ('Buzz' if i % 5 == 0 else '')\n        out.append(s or str(i))\n    return out",
     ["assert fizzbuzz(5) == ['1', '2', 'Fizz', '4', 'Buzz']", "assert fizzbuzz(15)[-1] == 'FizzBuzz'"]),
    (2, "merge_intervals(intervals)", "merges overlapping [start, end] intervals and returns them sorted",
     "def merge_intervals(intervals):\n    out = []\n    for s, e in sorted(intervals):\n        if out and s <= out[-1][1]:\n            out[-1][1] = max(out[-1][1], e)\n        else:\n            out.append([s, e])\n    return out",
     ["assert merge_intervals([[1,3],[2,6],[8,10]]) == [[1,6],[8,10]]", "assert merge_intervals([]) == []"]),
    (2, "word_frequencies(text)", "returns a dict of lowercase word counts, ignoring punctuation .,!?",
     "def word_frequencies(text):\n    import re\n    from collections import Counter\n    return dict(Counter(re.findall(r'[a-z]+', text.lower())))",
     ["assert word_frequencies('A b a!') == {'a': 2, 'b': 1}"]),
    (3, "LRUCache(capacity) class with get(key) and put(key, value)", "implements a least-recently-used cache; get returns -1 when missing",
     "from collections import OrderedDict\nclass LRUCache:\n    def __init__(self, capacity):\n        self.c, self.d = capacity, OrderedDict()\n    def get(self, k):\n        if k not in self.d:\n            return -1\n        self.d.move_to_end(k)\n        return self.d[k]\n    def put(self, k, v):\n        self.d[k] = v\n        self.d.move_to_end(k)\n        if len(self.d) > self.c:\n            self.d.popitem(last=False)",
     ["c = LRUCache(2); c.put(1, 1); c.put(2, 2); c.get(1); c.put(3, 3)", "assert c.get(2) == -1 and c.get(1) == 1 and c.get(3) == 3"]),
    (3, "shortest_path(graph, start, end)", "returns the minimum total weight between two nodes of a weighted dict-of-dicts graph using Dijkstra's algorithm (or None if unreachable)",
     "import heapq\ndef shortest_path(graph, start, end):\n    dist = {start: 0}\n    pq = [(0, start)]\n    while pq:\n        d, u = heapq.heappop(pq)\n        if u == end:\n            return d\n        if d > dist.get(u, float('inf')):\n            continue\n        for v, w in graph.get(u, {}).items():\n            nd = d + w\n            if nd < dist.get(v, float('inf')):\n                dist[v] = nd\n                heapq.heappush(pq, (nd, v))\n    return None",
     ["g = {'a': {'b': 1, 'c': 4}, 'b': {'c': 2}, 'c': {}}", "assert shortest_path(g, 'a', 'c') == 3 and shortest_path(g, 'c', 'a') is None"]),
    (3, "longest_common_subsequence(a, b)", "returns the length of the longest common subsequence of two strings",
     "def longest_common_subsequence(a, b):\n    dp = [[0] * (len(b) + 1) for _ in range(len(a) + 1)]\n    for i in range(len(a)):\n        for j in range(len(b)):\n            dp[i+1][j+1] = dp[i][j] + 1 if a[i] == b[j] else max(dp[i][j+1], dp[i+1][j])\n    return dp[-1][-1]",
     ["assert longest_common_subsequence('abcde', 'ace') == 3", "assert longest_common_subsequence('', 'x') == 0"]),
]
PHRASES = ["Write a Python function {sig} that {spec}.", "In Python, implement {sig}: it {spec}. Include a short test.",
           "Write {sig} in Python which {spec}, and test it with asserts.", "Implement a Python {sig} that {spec}."]
for tier, sig, spec, ref, tests in CODE:
    for phrase in PHRASES:
        add("coding", phrase.format(sig=sig, spec=spec), f"```python\n{ref}\n```", "code_tests", tier,
            tests="\n".join(tests))

# ---------------- reasoning (32)
for _ in range(8):
    a, d = rng.randint(1, 9), rng.randint(2, 7)
    seq = [a + d * i for i in range(5)]
    add("reasoning", f"What is the next number in the sequence {', '.join(map(str, seq))}?", str(a + d * 5), "numeric", 1)
for _ in range(8):
    seq = [n * (n + 1) for n in range(1, 6)]
    k = rng.randint(0, 3)
    seq = [x + k for x in seq]
    add("reasoning", f"Explain the pattern and give the next number: {', '.join(map(str, seq))}", str(6 * 7 + k), "numeric", 2)
DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
for _ in range(8):
    start, n = rng.randrange(7), rng.choice([10, 45, 100, 250, 365])
    add("reasoning", f"If today is {DAYS[start]}, what day of the week will it be in {n} days? Explain your reasoning.",
        DAYS[(start + n) % 7], "exact", 2)
SYLL = [("bloops", "razzies", "lazzies", "Yes"), ("zorbs", "quibs", "flems", "Yes")]
for a, b, c, ans in SYLL:
    add("reasoning", f"If all {a} are {b} and all {b} are {c}, are all {a} definitely {c}?", ans, "boolean", 1)
    add("reasoning", f"If all {a} are {b} and some {b} are {c}, are all {a} definitely {c}? Explain why.", "No", "boolean", 3)
for _ in range(4):
    x, y = rng.randint(3, 9), rng.randint(2, 6)
    add("reasoning", f"Step by step: a train leaves at 9:00 going {x * 10} km/h; a second train leaves the same station at "
        f"{9 + y // 2}:00 going {x * 10 + 20} km/h on the same track. After how many hours from 9:00 does the second catch the first?",
        fmt((x * 10 + 20) * (y // 2) / 20), "numeric", 3)

# ---------------- summarisation (16)
TOPICS = [
    ("a city library", ["opening hours", "membership"], "The library now opens at 8 am instead of 10 am on weekdays. Membership is free for students. A new digital lending service lets members borrow e-books. Parking near the main entrance will close for repairs in March."),
    ("a solar project", ["solar", "electricity"], "A village installed 120 solar panels on the school roof. The panels now cover most of the school's electricity needs. Excess power is shared with the health centre. The project cost was paid by a state grant and a local cooperative."),
    ("a coding club", ["weekly", "python"], "The coding club meets weekly on Thursdays. Beginners start with Python and move to small web projects. Mentors from local companies review projects every month. The club wants volunteers to help with a summer camp."),
    ("a hospital update", ["waiting", "appointments"], "The hospital reduced average waiting time from 90 to 40 minutes by introducing online appointments. Walk-in patients are still accepted in the mornings. A new pharmacy counter opened on the ground floor. Staff training continues through the year."),
]
for topic, keys, text in TOPICS:
    for phrase in ["Summarize this text about {t} in two sentences: {x}", "Give a one-sentence summary of the following note on {t}: {x}",
                   "Briefly summarize: {x}", "What are the key points of this update about {t}? {x}"]:
        add("summarization", phrase.format(t=topic, x=text), "; ".join(keys), "keywords", 2, keywords=keys,
            reference_summary=text.split(".")[0] + ". " + text.split(".")[1].strip() + ".")

# ---------------- general facts (16)
FACTS = [("What is the chemical symbol for gold?", "Au"), ("How many sides does a hexagon have?", "6"),
         ("What is the capital of Japan?", "Tokyo"), ("At sea level, at what temperature in Celsius does water boil?", "100"),
         ("How many minutes are in a day?", "1,440"), ("Which planet is known as the Red Planet?", "Mars"),
         ("What is the largest ocean on Earth?", "Pacific"), ("How many bits are in a byte?", "8"),
         ("What gas do plants absorb from the air for photosynthesis?", "Carbon dioxide"), ("What is the square root of 144?", "12"),
         ("Who wrote the play Romeo and Juliet?", "Shakespeare"), ("How many continents are there?", "7"),
         ("What is the freezing point of water in Fahrenheit?", "32"), ("What is the binary representation of the decimal number 10?", "1010"),
         ("Which language is primarily spoken in Brazil?", "Portuguese"), ("How many hours are in a week?", "168")]
for q, a in FACTS:
    add("factual", q, a, "numeric" if a.replace(",", "").isdigit() else "exact", 1)

with open(OUT, "w", encoding="utf-8") as f:
    for it in items:
        f.write(json.dumps(it, ensure_ascii=False) + "\n")
print(len(items), "general tasks ->", OUT)
