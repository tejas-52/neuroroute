"""Built-in tools that need no external data."""
from __future__ import annotations

from typing import Any

from app.core.data_services import ToolResult
from app.tools import calculator


async def run_builtin(tool: str, question: str, context: dict[str, Any]) -> ToolResult:
    if tool == "calculator":
        expr = context.get("expression") or calculator.extract_expression(question)
        if not expr:
            return ToolResult(ok=False, tool=tool, error="no arithmetic expression found")
        try:
            value = calculator.evaluate(expr)
        except calculator.CalculatorError as e:
            return ToolResult(ok=False, tool=tool, error=str(e), detail={"expression": expr})
        out = f"{expr.strip()} = {calculator.format_number(value)}"
        pure = calculator.is_pure_calculation(question, expr) or bool(calculator._PCT_OF.search(question)) and \
            calculator.is_pure_calculation(question, calculator._PCT_OF.search(question).group(0))
        return ToolResult(ok=True, tool=tool, output=out, value=value,
                          detail={"expression": expr, "is_final_answer": pure})
    if tool == "web_search":
        return ToolResult(ok=False, tool=tool, error="web search adapter not configured (no search API key)")
    return ToolResult(ok=False, tool=tool, error=f"tool {tool!r} is not available")
