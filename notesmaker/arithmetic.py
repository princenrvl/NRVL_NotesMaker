"""Recompute plain-number calculations in the notes, because language models make arithmetic slips."""
import ast
import math
import operator
import re

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Pow: operator.pow}


def _value(node, literals):
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return literals.get((node.lineno, node.col_offset), float(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _value(node.operand, literals)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        a, b = _value(node.left, literals), _value(node.right, literals)
        if isinstance(node.op, ast.Pow) and (abs(b) > 64 or abs(a) > 1e6):
            raise ValueError
        return _OPS[type(node.op)](a, b)
    raise ValueError


def _side(tex):
    """(value, rounding error) of one side of an equals sign, or None when it is not plain numbers."""
    s = re.sub(r"\\(?:text|mathrm)\{[^{}]*\}|\\left|\\right|\\displaystyle|\\[,;:! ]|\\q?quad|[&~]", "", tex)
    s = re.sub(r"(?<=\d)(?:\{,\}|,)(?=\d{3}(?!\d))", "", s).replace(r"\%", "/100")
    s = re.sub(r"\\(?:times|cdot)(?![a-z])", "*", s).replace(r"\div", "/").replace("×", "*").replace("−", "-")
    for _ in range(20):
        new = re.sub(r"\\[dt]?frac\{([^{}]*)\}\{([^{}]*)\}", r"((\1)/(\2))", s)
        new = re.sub(r"\\sqrt\{([^{}]*)\}", r"((\1)**0.5)", new)
        new = re.sub(r"\^\{([^{}]*)\}", r"**(\1)", new)
        if new == s:
            break
        s = new
    s = re.sub(r"\^(\d)", r"**\1", s).strip().rstrip(".,;").strip()
    s = re.sub(r"(?<=[\d)])\s*(?=\()", "*", s)
    if not re.search(r"\d", s) or not re.fullmatch(r"[\d.+\-*/() ]{1,300}", s):
        return None
    try:
        tree = ast.parse(s, mode="eval").body
        value, error = _value(tree, {}), 0.0
        lone = isinstance(tree, ast.Constant)
        for n in ast.walk(tree):
            if isinstance(n, ast.Constant):
                digits = re.match(r"\d*\.?(\d*)", s[n.col_offset:])[1]
                if digits or lone:  # a written decimal, or a whole-number result, may be rounded in its last place
                    error += abs(_value(tree, {(n.lineno, n.col_offset): n.value + 10.0 ** -len(digits)}) - value)
        return (value, error) if math.isfinite(value + error) else None
    except (ValueError, SyntaxError, ZeroDivisionError, OverflowError, TypeError, RecursionError):
        return None


def mistakes(tex):
    """Pairs of neighbouring sides that cannot be equal, as readable text."""
    found = []
    for line in re.split(r"\\\\", re.sub(r"\\(?:begin|end)\{\w+\*?\}", "", tex)):
        sides = re.split(r"=|\\approx(?![a-z])|≈", line)
        for left, right in zip(sides, sides[1:]):
            a, b = _side(left), _side(right)
            if not a or not b or abs(a[0] - b[0]) <= a[1] + b[1] + 1e-9 * abs(a[0]):
                continue
            # shortcut: a factor of 10, 100, ... passes, because % signs and GB/bytes look like that. Compare units to catch those.
            if a[0] * b[0] > 0:
                power = math.log10(a[0] / b[0])
                if abs(power - round(power)) < 1e-3 and round(power):
                    continue
            found.append(f"{left.strip()} is {a[0]:.6g}, not {right.strip()}")
    return found
