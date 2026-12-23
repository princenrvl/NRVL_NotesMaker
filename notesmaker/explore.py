"""Formulas with sliders. The AI's expression is read into a small tree of allowed operations, so its text is never run as code."""
import ast
import math

OPS = {"+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b, "/": lambda a, b: a / b, "^": lambda a, b: a ** b,
       "neg": lambda a: -a, "abs": abs, "min": min, "max": max, "exp": math.exp, "log": math.log, "log2": math.log2, "log10": math.log10,
       "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tanh": math.tanh}  # web/notes.html has the same list
_BINARY = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.Pow: "^"}
_CALLS = {name: n for names, n in ((("abs", "exp", "log", "log2", "log10", "sqrt", "sin", "cos", "tanh"), 1), (("min", "max"), 2)) for name in names}


def tree(expression, names):
    """"1/(k + r)" -> ["/", 1, ["+", "k", "r"]]. Raises ValueError for anything else than arithmetic on these names."""
    def walk(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            return float(n.value)  # a whole number can grow without end, a float overflows at once
        if isinstance(n, ast.Name) and n.id in names:
            return n.id
        if isinstance(n, ast.Name) and n.id in ("pi", "e"):
            return getattr(math, n.id)
        if isinstance(n, ast.BinOp) and type(n.op) in _BINARY:
            return [_BINARY[type(n.op)], walk(n.left), walk(n.right)]
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return ["neg", walk(n.operand)] if isinstance(n.op, ast.USub) else walk(n.operand)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and _CALLS.get(n.func.id) == len(n.args) and not n.keywords:
            return [n.func.id, *map(walk, n.args)]
        raise ValueError
    try:
        return walk(ast.parse(expression.strip().replace("^", "**"), mode="eval").body)
    except (SyntaxError, RecursionError, MemoryError):
        raise ValueError from None


def value(node, at):
    if isinstance(node, list):
        return OPS[node[0]](*(value(n, at) for n in node[1:]))
    return float(at[node]) if isinstance(node, str) else node


def points(b, n=5):
    """[(first input, result)] over its range, with the other inputs at their start."""
    first, node = b["inputs"][0], tree(b["expression"], [i["symbol"] for i in b["inputs"]])
    at = {i["symbol"]: i["start"] for i in b["inputs"]}
    steps = round((first["max"] - first["min"]) / first["step"])
    xs = [first["min"] + first["step"] * k for k in sorted({round(steps * i / (n - 1)) for i in range(n)})]
    return [(x, value(node, {**at, first["symbol"]: x})) for x in xs]


def checked(b):
    """The block if its sliders work, otherwise only its formula, or None when there is none."""
    try:
        names = [i["symbol"] for i in b["inputs"]]
        if not 1 <= len(names) <= 4 or len(set(names)) != len(names) or not all(n.isascii() and n.isidentifier() for n in names) or {"pi", "e"} & set(names):
            raise ValueError
        for i in b["inputs"]:
            if not (i["min"] <= i["start"] <= i["max"] and i["min"] < i["max"] and 0 < i["step"] <= i["max"] - i["min"]):
                raise ValueError
        for turn in range(len(names)):  # every slider on its own must give real numbers
            for _, y in points({**b, "inputs": b["inputs"][turn:] + b["inputs"][:turn]}, 9):
                if isinstance(y, complex) or not math.isfinite(y):
                    raise ValueError
        return b
    except (ValueError, ArithmeticError, TypeError):
        return {"type": "equation", "origin": b["origin"], "latex": b["latex"]} if b["latex"].strip() else None
