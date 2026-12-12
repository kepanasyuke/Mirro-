"""Навык: арифметика. «сколько будет 17*23», «12 плюс 30», «(5+7)*3».

Считает через ast без eval/exec: только числа, + - * / // % **,
скобки и унарный минус. Один return у try_calc: str|None.
"""
import ast
import math
import operator
import re

MAX_LEN = 120

_BIN = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}

_WORDS = (
    ("в степени", "**"), ("умножь на", "*"), ("умножить на", "*"),
    ("разделить на", "/"), ("делить на", "/"), ("плюс", "+"), ("минус", "-"),
    ("умножить", "*"), ("разделить", "/"), ("делить", "/"),
)
_HINTS = ("сколько", "посчитай", "вычисли", "чему", "равно", "найди", "значение")
_NOISE = ("будет", "быть", "рассчитай")


def _to_expr(query):
    """Строка запроса -> выражение из цифр и операторов ('' если не похоже)."""
    text = query.lower().replace("ё", "е")
    text = re.sub(r"(?<=\d)\s*,\s*(?=\d)", ".", text)
    text = text.replace(",", "").replace("×", "*").replace(":", "/").replace("^", "**")
    for word, sign in _WORDS:
        text = re.sub(r"\b%s\b" % re.escape(word), " %s " % sign, text)
    text = re.sub(r"(?<=\d)\s*[xх]\s*(?=\d|[(-])", "*", text)
    tokens = re.findall(r"\d+(?:\.\d+)?|[-+*/%()]|[^\W\d_]+|\S", text)
    parts = []
    for token in tokens:
        if re.fullmatch(r"\d+(?:\.\d+)?", token) or token in "-+*/%()":
            parts.append(token)
        elif token in _HINTS or token in _NOISE:
            continue
        elif token == ".":
            return ""
        else:
            return ""
    expr = "".join(parts)
    return "" if len(expr) < 2 or not re.search(r"[-+*/%]", expr) else expr


def _eval(node):
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("bad constant")
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left = _eval(node.left)
        right = _eval(node.right)
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ZeroDivisionError("деление на ноль")
        if isinstance(node.op, ast.Pow) and abs(right) > 10000:
            raise ValueError("степень слишком большая")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    raise ValueError("недопустимое выражение")


def _fmt(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            return None
        if value.is_integer() and abs(value) < 10 ** 15:
            return str(int(value))
        return ("%.10f" % value).rstrip("0").rstrip(".")
    return str(value)


def try_calc(query):
    """Ответ на арифметику или None, если это не выражение."""
    expr = _to_expr(query)
    if not expr or len(expr) > MAX_LEN:
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        result = _eval(tree)
    except ZeroDivisionError:
        return "Делить на ноль нельзя."
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError,
            MemoryError, ZeroDivisionError):
        return None
    pretty = _fmt(result)
    if pretty is None or (isinstance(result, (int, float)) and abs(result) > 10 ** 15):
        return "Результат слишком большой."
    return "%s = %s" % (expr.replace("**", "^"), pretty)
