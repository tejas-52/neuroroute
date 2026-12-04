"""Safe arithmetic calculator (AST-based; no eval of arbitrary code)."""
from __future__ import annotations

import ast
import math
import operator
import re

_OPS = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: operator.pow,
    ast.USub: operator.neg, ast.UAdd: operator.pos,
}
_FUNCS = {"sqrt": math.sqrt, "log": math.log, "log10": math.log10, "abs": abs, "round": round,
          "min": min, "max": max, "exp": math.exp}
_EXPR_RE = re.compile(r"[\d\s\.\+\-\*/\^\(\)%,×÷x]+|sqrt\([^)]*\)")


class CalculatorError(ValueError):
    pass


def evaluate(expr: str) -> float:
    expr = expr.replace("×", "*").replace("÷", "/").replace("^", "**").replace(",", "")
    expr = re.sub(r"(?<=\d)\s*x\s*(?=\d)", "*", expr)
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as e:
        raise CalculatorError(f"not an arithmetic expression: {expr!r}") from e

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise CalculatorError("exponent too large")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
            return _FUNCS[node.func.id](*[ev(a) for a in node.args])
        raise CalculatorError(f"unsupported expression element: {type(node).__name__}")

    try:
        return float(ev(tree))
    except ZeroDivisionError as e:
        raise CalculatorError("division by zero") from e


_PCT_OF = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*%\s*of\s*(\d[\d,]*(?:\.\d+)?)", re.I)


def is_pure_calculation(question: str, expr: str) -> bool:
    """True when the question is just 'what is <expression>?' so the result IS the answer.

    In a word problem ('3/8 of the class are girls, how many boys?') the calculator result is
    only an intermediate fact, not the answer."""
    rest = question.lower().replace(expr.lower(), " ")
    rest = re.sub(r"[^a-z]+", " ", rest).split()
    return all(w in {"what", "is", "calculate", "compute", "evaluate", "how", "much", "of", "the", "value", "percent"} for w in rest)


def extract_expression(text: str) -> str | None:
    m = _PCT_OF.search(text)
    if m:
        return f"{m.group(1)} / 100 * {m.group(2)}"
    """Pull the longest arithmetic-looking span out of a question."""
    candidates = [m.group(0).strip() for m in _EXPR_RE.finditer(text)]
    candidates = [c for c in candidates if re.search(r"\d", c) and re.search(r"[\+\-\*/\^×÷x%]|sqrt", c)]
    candidates = [c.strip(" ,.") for c in candidates if not re.fullmatch(r"\d{4}-\d{2}", c.strip())]
    return max(candidates, key=len) if candidates else None


def format_number(v: float) -> str:
    return f"{int(v):,}" if v == int(v) and abs(v) < 1e15 else f"{v:,.6g}"
