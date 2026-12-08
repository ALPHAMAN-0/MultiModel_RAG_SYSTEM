"""Safe arithmetic for calculation questions.

The LLM is never trusted with arithmetic. It writes each step as an expression
("40 + 2.1*70 - 1.5*5"); this module checks the expression's syntax tree,
allows only numbers, + - * / ** %, brackets, earlier step names and a few maths
functions, and evaluates it itself. `eval` is never used.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass

MAX_EXPRESSION_CHARS = 300
MAX_STEPS = 12

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.Mod: operator.mod,
}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos}
_FUNCS = {
    "exp": math.exp,
    "log": math.log,  # natural log, as in the book's "log-odds"
    "ln": math.log,
    "log2": math.log2,
    "log10": math.log10,
    "sqrt": math.sqrt,
    "abs": abs,
    "min": min,
    "max": max,
    "round": round,
}
_CONSTANTS = {"e": math.e, "pi": math.pi}
NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")


class CalculationError(ValueError):
    pass


@dataclass
class Step:
    name: str
    expression: str
    value: float
    unit: str = ""


def normalise(expr: str) -> str:
    """Accept the symbols the book and LLMs write: ×, −, ÷, ^ and the book's "10 000"."""
    expr = expr.replace("×", "*").replace("·", "*").replace("−", "-").replace("÷", "/").replace("^", "**")
    expr = re.sub(r"(?<=\d) (?=\d{3}\b)", "", expr)  # "10 000" -> "10000" (commas stay: min(5,100))
    return expr.strip()


def safe_eval(expr: str, variables: dict[str, float] | None = None) -> float:
    variables = variables or {}
    expr = normalise(expr)
    if not expr or len(expr) > MAX_EXPRESSION_CHARS:
        raise CalculationError("expression is empty or too long")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as exc:
        raise CalculationError(f"not a valid expression: {expr!r}") from exc

    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            # floats, not ints: 9**99**99 must overflow at once, not build a huge integer
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:
                raise CalculationError("exponent too large")
            try:
                return _BINOPS[type(node.op)](left, right)
            except ZeroDivisionError as exc:
                raise CalculationError("division by zero") from exc
            except OverflowError as exc:
                raise CalculationError("number too large") from exc
        if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
            return _UNARY[type(node.op)](ev(node.operand))
        if isinstance(node, ast.Name):
            if node.id in variables:
                return variables[node.id]
            if node.id in _CONSTANTS:
                return _CONSTANTS[node.id]
            raise CalculationError(f"unknown name '{node.id}'")
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCS
            and not node.keywords
        ):
            try:
                return _FUNCS[node.func.id](*[ev(a) for a in node.args])
            except (ValueError, TypeError, OverflowError) as exc:
                raise CalculationError(f"{node.func.id}(): {exc}") from exc
        raise CalculationError(f"'{ast.unparse(node)}' is not allowed in a calculation")

    value = ev(tree)
    if isinstance(value, complex) or not math.isfinite(value):
        raise CalculationError("result is not a finite real number")
    return float(value)


def run_steps(steps: list[dict]) -> list[Step]:
    """Evaluate the LLM's steps in order; later steps may use earlier names."""
    if not isinstance(steps, list) or not steps or len(steps) > MAX_STEPS:
        raise CalculationError(f"expected a list of 1-{MAX_STEPS} steps")
    if not all(isinstance(s, dict) for s in steps):
        raise CalculationError("each step must be an object with a name and an expression")
    values: dict[str, float] = {}
    out = []
    for i, s in enumerate(steps, 1):
        name = str(s.get("name") or f"step{i}").strip()
        if not NAME.match(name) or name in _FUNCS or name in _CONSTANTS:
            raise CalculationError(f"bad step name {name!r}")
        expr = str(s.get("expression", ""))
        values[name] = safe_eval(expr, values)
        out.append(Step(name, normalise(expr), values[name], str(s.get("unit") or "").strip()))
    return out


def format_number(v: float) -> str:
    """179.5 -> '179.5'; 179500.0 -> '179,500'; 0.678571 -> '0.6786'; 2.0 -> '2'."""
    if abs(v) >= 1000:
        return f"{v:,.0f}" if abs(v - round(v)) < 1e-9 else f"{v:,.2f}"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    text = f"{v:.4g}" if abs(v) >= 1e-4 else f"{v:.3e}"
    return text


def _pretty(expr: str) -> str:
    expr = expr.replace("**", "^").replace("*", " × ").replace("/", " / ")
    expr = re.sub(r"(?<![0-9][eE])(?<=[\w)]) ?- ?(?=[\w(])", " − ", expr)
    return re.sub(r"\s+", " ", expr).strip()


def render_working(steps: list[Step]) -> str:
    lines = ["Working (arithmetic done in Python, not by the LLM):"]
    for s in steps:
        unit = f" {s.unit}" if s.unit else ""
        lines.append(f"  {s.name} = {_pretty(s.expression)} = {format_number(s.value)}{unit}")
    return "\n".join(lines)


def fill_placeholders(text: str, steps: list[Step]) -> str:
    """Replace {{name}} in the LLM's answer with the computed value."""
    values = {s.name: s.value for s in steps}

    def sub(m: re.Match) -> str:
        name = m.group(1).strip()
        return format_number(values[name]) if name in values else m.group(0)

    return re.sub(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}", sub, text)
