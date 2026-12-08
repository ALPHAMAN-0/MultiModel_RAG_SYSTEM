"""The calculator does the arithmetic, so it must be right and must be safe."""

from __future__ import annotations

import math

import pytest

from app.calculator import (
    CalculationError,
    fill_placeholders,
    format_number,
    render_working,
    run_steps,
    safe_eval,
)


@pytest.mark.parametrize(
    "expr, expected",
    [
        ("40 + 2.1*70 - 1.5*5", 179.5),  # house-price model, page 16
        ("40 + 2.1 × 70 − 1.5 × 5", 179.5),  # the book's own symbols
        ("1/(1+exp(-0))", 0.5),  # sigmoid(0), equation 4.1.1
        ("0.95*0.10 / (0.95*0.10 + 0.05*0.90)", 0.095 / 0.14),  # Bayes with 10% prevalence (exercise 2.1)
        ("2^3", 8.0),
        ("10 000 * 0.01", 100.0),  # the book writes thousands with a space
        ("exp(0.4)", math.exp(0.4)),  # odds multiplier of a 0.4 weight, page 21
        ("min(5,100) + max(1, 2)", 7.0),
        ("-3 + abs(-4)", 1.0),
        ("log(e)", 1.0),
    ],
)
def test_safe_eval(expr, expected):
    assert safe_eval(expr) == pytest.approx(expected)


@pytest.mark.parametrize(
    "expr",
    [
        "__import__('os').system('echo hi')",
        "(1).__class__",
        "open('secret.txt')",
        "[x for x in range(10)]",
        "lambda: 1",
        "2**1000",
        "1/0",
        "unknown + 1",
        "sqrt(-1)",
        "",
        "1" * 400,
    ],
)
def test_unsafe_or_invalid_expressions_are_rejected(expr):
    with pytest.raises(CalculationError):
        safe_eval(expr)


def test_steps_use_earlier_results():
    steps = run_steps(
        [
            {"name": "tp", "expression": "95"},
            {"name": "precision", "expression": "tp / 300"},
            {"name": "recall", "expression": "tp / 100", "unit": ""},
        ]
    )
    assert [round(s.value, 4) for s in steps] == [95, 0.3167, 0.95]


def test_bad_step_names_are_rejected():
    with pytest.raises(CalculationError):
        run_steps([{"name": "exp", "expression": "1"}])
    with pytest.raises(CalculationError):
        run_steps([{"name": "a b", "expression": "1"}])
    with pytest.raises(CalculationError):
        run_steps([])


def test_working_and_placeholders():
    steps = run_steps([{"name": "price", "expression": "40 + 2.1*70 - 1.5*5", "unit": "thousand dollars"}])
    assert "price = 40 + 2.1 × 70 − 1.5 × 5 = 179.5 thousand dollars" in render_working(steps)
    assert fill_placeholders("about {{ price }}k, {{other}}", steps) == "about 179.5k, {{other}}"


@pytest.mark.parametrize(
    "value, text",
    [(179.5, "179.5"), (179500.0, "179,500"), (0.678571, "0.6786"), (2.0, "2"), (1234.567, "1,234.57"), (-0.5, "-0.5")],
)
def test_format_number(value, text):
    assert format_number(value) == text


@pytest.mark.parametrize(
    "expr",
    ["(((9**99)**99)**99)**9", "((((9**99)**99)**99)**99)**99", "exp(1000)", "(1e300)**100", "9**99*9**99*9**99*9**99"],
)
def test_huge_numbers_fail_fast_instead_of_hanging(expr):
    import time

    t0 = time.perf_counter()
    with pytest.raises(CalculationError):
        safe_eval(expr)
    assert time.perf_counter() - t0 < 0.5


def test_malformed_steps_are_calculation_errors():
    with pytest.raises(CalculationError):
        run_steps("40 + 2")  # a string, not a list
    with pytest.raises(CalculationError):
        run_steps(["40 + 2"])  # list of strings
