"""Shared lexicons and text helpers for classification and complexity estimation."""
from __future__ import annotations

import re

WORD_RE = re.compile(r"[a-z0-9₹%$.\-']+")


def words(text: str) -> list[str]:
    return WORD_RE.findall(text.lower())


def count_hits(text: str, patterns: list[str]) -> list[str]:
    """Return the patterns (regex, word-bounded) that occur in `text`."""
    low = text.lower()
    return [p for p in patterns if re.search(rf"(?<![a-z]){p}", low)]


ENTERPRISE = [
    r"spectov", r"spectovx", r"company", r"our ", r"department", r"revenue", r"profit", r"ebitda",
    r"expense", r"opex", r"employee", r"headcount", r"hires?\b", r"exits?\b", r"attrition", r"customers?",
    r"clients?", r"sales", r"tickets?", r"complaints?", r"products?", r"projects?", r"esg", r"emission",
    r"scope [12]", r"board", r"governance", r"director", r"fy ?\d", r"fiscal", r"\bcin\b", r"incorporat",
    r"paid-up", r"(paid-up|share|authori[sz]ed|working) capital", r"reserves", r"equity", r"balance sheet", r"doc-\d", r"prd-\d", r"proj-\d",
    r"policy", r"sla\b", r"catalogue", r"offering", r"mock", r"synthetic", r"nic ", r"registered office",
    r"uptime", r"incident", r"cloud spend", r"operations?", r"\bdoc(ument)? ids?\b",
]
SQL_CUES = [
    r"total", r"sum\b", r"average", r"\bmean\b", r"highest", r"lowest", r"most\b", r"least\b", r"\btop\b",
    r"how many", r"count", r"number of", r"compare", r"comparison", r"versus", r"\bvs\b", r"trend",
    r"monthly", r"quarterly", r"per month", r"growth", r"increase", r"decrease", r"rank", r"between fy",
    r"share of", r"ratio", r"margin", r"intensity", r"list (all|the)", r"which (department|customer|product|project|month)",
    r"find (all )?employees", r"in fy", r"for fy", r"breakdown", r"by (month|department|customer|product|region)", r"recent", r"latest", r"last (week|month|quarter|year)",
    r"days (after|before|between)", r"how long", r"roll forward", r"reconcile", r"what (products|services)",
    r"products? .*offer", r"list (all )?(the )?products", r"what (was|is) .* (revenue|profit|ebitda|headcount)",
    r"\bgrow", r"percentage", r"how much", r"from fy", r"(financial|fiscal) year ending",
]
RAG_CUES = [
    r"policy", r"policies", r"describe", r"description", r"what does .* (do|offer)", r"summari[sz]e", r"summary",
    r"complaints?", r"document", r"doc-\d", r"report", r"catalogue", r"overview", r"explain", r"according to",
    r"sla\b", r"privacy", r"code of conduct", r"handbook", r"which document",
    r"retrieval status", r"source", r"verify", r"is .* real", r"real (spectov )?offering", r"url",
    r"\bdoc(ument)? ids?\b", r"where is .* (listed|documented|described|mentioned)",
]
CODING = [
    r"python", r"javascript", r"typescript", r"\bjava\b", r"\bc\+\+", r"\bsql\b(?! table)", r"function", r"code",
    r"script", r"implement", r"debug", r"\bbug\b", r"refactor", r"algorithm", r"regex", r"unit test", r"\b(?:write|define|create|implement) (?:a |the )?class\b", r"\bclass (?:method|definition|hierarchy)",
    r"api endpoint", r"stack trace", r"exception", r"compile", r"big-o", r"complexity of",
]
MATH = [
    r"calculate", r"compute", r"solve", r"equation", r"integral", r"derivative", r"probability", r"percent",
    r"%", r"sqrt", r"square root", r"\d\s*[\+\*/×÷^]\s*\d", r"\d\s+-\s+\d", r"how much is", r"what is \d", r"interest",
]
REASONING = [
    r"why", r"explain", r"reason", r"analy[sz]e", r"evaluate", r"assess", r"trade-?off", r"implication",
    r"should (we|i|spectov)", r"justify", r"prove", r"step by step", r"show (your )?working", r"pros and cons",
    r"realistic", r"what might", r"what would", r"if .* then", r"recommend", r"is it plausible",
]
SUMMARIZATION = [r"summari[sz]e", r"summary", r"tl;?dr", r"in (two|three|\d) sentences", r"briefly", r"key points", r"overview"]
DOCUMENT = [r"document", r"doc-\d", r"policy", r"report", r"pdf", r"file", r"handbook", r"catalogue", r"which document"]
MULTI_HOP = [
    r"and then", r"\bthen\b", r"after that", r"step by step", r"roll forward", r"reconcile", r"compare",
    r"both", r"for each", r"and how many", r"and what", r"relative to", r"share of", r"not explained by",
    r"days after", r"intensity per", r"linked to", r"across", r"between .* and",
]
# Questions that link records to each other, or reason over dates and fiscal years. On real models the light and
# medium tiers answered these confidently and wrongly far more often than other short questions (validation and
# test categories "multi-table" and "temporal reasoning"); the planner sends them to the advanced tier.
RELATIONAL = [
    r"which \w+(?: \w+)? (?:use|used|uses|using)\b", r"(?:linked|related|connected|associated|mapped|tied) (?:to|with)\b",
    r"draws? on\b", r"depends? on\b", r"belongs? to\b", r"involv(?:e|es|ed|ing)\b",
    r"in which (?:fiscal )?(?:year|quarter|month)", r"(?:start|end|begin)\w* in (?:fy|fiscal)",
    r"spann?(?:ed|s)?\b", r"more than one (?:fiscal )?(?:year|quarter)", r"(?:running|active|ongoing|open) (?:on|as of|during)\b",
    r"as of \d", r"\d{4}-\d{2}-\d{2}", r"first \w+(?: \w+)* of (?:fy|fiscal|the year)", r"which (?:fiscal year|data table|table)",
]
TEMPORAL = [
    r"fy ?\d", r"fiscal", r"20\d\d", r"month", r"quarter", r"year", r"since", r"before", r"after", r"over time",
    r"recent", r"last (week|month|quarter|year)", r"days", r"period",
]
DOMAIN = [
    r"ebitda", r"pat\b", r"pbt\b", r"margin", r"scope [12]", r"tco2", r"emission", r"intensity", r"reserves",
    r"equity", r"paid-up", r"\bcin\b", r"nic", r"attrition", r"amorti[sz]", r"depreciation", r"wcag", r"sla",
    r"gradient", r"regression", r"asymptotic", r"recursion", r"concurrency",
]
AMBIGUOUS = [r"^(it|this|that|they)\b", r"something", r"stuff", r"things", r"etc", r"whatever", r"somehow"]
RISK = {
    "financial_decision": [r"invest", r"valuation", r"loan", r"funding", r"audit", r"tax", r"dividend"],
    "legal_compliance": [r"legal", r"compliance", r"lawsuit", r"contract", r"gdpr", r"regulat", r"mca", r"filing"],
    "verification_requested": [r"verify", r"is it true", r"is .* real", r"fact-?check", r"confirm"],
    "safety_security": [r"security", r"vulnerab", r"password", r"credential", r"medical", r"diagnos"],
}
CODE_EXEC = [r"run (it|this|the code)", r"test (it|this)", r"execute", r"write .* tests?", r"and test", r"verify .* code"]
WEB = [r"latest", r"today", r"news", r"current (price|weather|events?)", r"search the web", r"on the internet"]
