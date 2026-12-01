"""Check Cura setting formulas before they are evaluated.

Cura's printer definitions hold small Python expressions ("math.ceil(speed_print * 35 / 70)").
Definitions can come from Cura's Marketplace or other third parties, so each formula is parsed and
walked first: only literals, setting names, arithmetic, comparisons, conditionals, comprehensions,
calls to known functions and the few `math` names Cura uses are allowed. Anything else (attribute
access like `().__class__`, imports, lambdas, assignments) is rejected before eval sees it.

Work is bounded too: `**` only with a small constant exponent, and no `*` that repeats a sequence
or string, so `9**9**9` or `"a" * 10**10` can't hang the check or eat the machine's memory.
"""

from __future__ import annotations

import ast
from functools import cache

ALLOWED_NODES = (
    ast.Expression,
    ast.BoolOp,
    ast.BinOp,
    ast.UnaryOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.Name,
    ast.Constant,
    ast.Attribute,
    ast.Subscript,
    ast.Slice,
    ast.List,
    ast.Tuple,
    ast.Set,
    ast.Dict,
    ast.GeneratorExp,
    ast.ListComp,
    ast.SetComp,
    ast.comprehension,
    ast.keyword,
    ast.Load,
    ast.Store,
    ast.operator,
    ast.boolop,
    ast.unaryop,
    ast.cmpop,
)
# The math names Cura's formulas use (plus sin/cos); nothing slow like factorial or comb.
MATH_NAMES = frozenset({"atan", "ceil", "cos", "degrees", "floor", "pi", "radians", "sin", "sqrt", "tan"})
MAX_POWER = 3  # Cura squares sizes; larger constant exponents aren't needed
# Calls that return a list or string: multiplying one by a number repeats it.
SEQUENCE_CALLS = frozenset({"extruderValues", "list", "map", "str"})
SEQUENCE_NODES = (ast.List, ast.Tuple, ast.Set, ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.Dict)


class UnsafeFormula(ValueError):
    """A formula uses syntax that Cura's setting formulas never need."""


@cache
def checked(expr: str, callables: frozenset[str]) -> ast.Expression:
    """Parse `expr` and return its tree, or raise UnsafeFormula / SyntaxError.
    `callables` are the bare function names the formula may call."""
    tree = ast.parse(expr.strip(), mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED_NODES):
            raise UnsafeFormula(f"{type(node).__name__} is not allowed in a setting formula")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise UnsafeFormula(f"name {node.id!r} is not allowed")
        if isinstance(node, ast.Attribute) and not _is_math_function(node):
            raise UnsafeFormula(f"attribute .{node.attr} is not allowed (only math.<function>)")
        if isinstance(node, ast.Call) and not _is_allowed_call(node.func, callables):
            raise UnsafeFormula(f"call to {ast.unparse(node.func)!r} is not allowed")
        if isinstance(node, ast.BinOp):
            _check_bounded(node)
    return tree


def _check_bounded(node: ast.BinOp) -> None:
    if isinstance(node.op, ast.Pow):
        exponent = node.right
        small = (
            isinstance(exponent, ast.Constant)
            and isinstance(exponent.value, (int, float))
            and abs(exponent.value) <= MAX_POWER
        )
        if not small:
            raise UnsafeFormula(f"only constant exponents up to {MAX_POWER} are allowed")
    if isinstance(node.op, ast.Mult) and (_makes_sequence(node.left) or _makes_sequence(node.right)):
        raise UnsafeFormula("multiplying a list or string is not allowed")


def _makes_sequence(node: ast.expr) -> bool:
    if isinstance(node, SEQUENCE_NODES):
        return True
    if isinstance(node, ast.Constant):
        return isinstance(node.value, (str, bytes))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in SEQUENCE_CALLS
    return isinstance(node, ast.BinOp) and (_makes_sequence(node.left) or _makes_sequence(node.right))


def _is_math_function(node: ast.Attribute) -> bool:
    return isinstance(node.value, ast.Name) and node.value.id == "math" and node.attr in MATH_NAMES


def _is_allowed_call(func: ast.expr, callables: frozenset[str]) -> bool:
    if isinstance(func, ast.Name):
        return func.id in callables
    return isinstance(func, ast.Attribute) and _is_math_function(func)
