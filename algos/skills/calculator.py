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
    ("вычесть", "-"), ("отнять", "-"), ("прибавить", "+"),
    ("умножить", "*"), ("разделить", "/"), ("делить", "/"),
)
_HINTS = ("сколько", "посчитай", "вычисли", "чему", "равно", "найди", "значение")
_NOISE = ("будет", "быть", "рассчитай")


def _to_expr(query):
    """Строка запроса -> выражение из цифр и операторов ('' если не похоже)."""
    text = query.lower().replace("ё", "е")
    text = text.replace("?", " ").replace("!", " ")
    text = re.sub(r"(\d+(?:[.,]\d+)?)\s*(?:%|процент(?:ов|а)?)\s*(?:от|из)\s*(\d+(?:[.,]\d+)?)", r"\1*\2/100", text)
    text = text.replace(",", "").replace("×", "*").replace(":", "/").replace("^", "**")
    for word, sign in _WORDS:
        text = re.sub(r"\b%s\b" % re.escape(word), " %s " % sign, text)
    text = re.sub(r"(?<=\d)\s*[xх]\s*(?=\d|[(-])", "*", text)
    tokens = re.findall(r"\d+(?:\.\d+)?|[-+*/%()]|[^\W\d_]+|\S", text)
    parts = []
    is_valid = True
    for token in tokens:
        if re.fullmatch(r"\d+(?:\.\d+)?", token) or token in "-+*/%()":
            parts.append(token)
        elif token in _HINTS or token in _NOISE:
            pass
        elif token == ".":
            is_valid = False
            break
        else:
            is_valid = False
            break
    expr = "".join(parts)
    if not is_valid or len(expr) < 2 or not re.search(r"[-+*/%]", expr):
        expr = ""
    return expr


def _eval(node):
    if isinstance(node, ast.Expression):
        value = _eval(node.body)
    elif isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("bad constant")
        value = node.value
    elif isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left = _eval(node.left)
        right = _eval(node.right)
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ZeroDivisionError("деление на ноль")
        if isinstance(node.op, ast.Pow) and abs(right) > 10000:
            raise ValueError("степень слишком большая")
        value = _BIN[type(node.op)](left, right)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        value = _UNARY[type(node.op)](_eval(node.operand))
    else:
        raise ValueError("недопустимое выражение")
    return value


def _fmt(value):
    if isinstance(value, float):
        if not math.isfinite(value):
            pretty = None
        elif value.is_integer() and abs(value) < 10 ** 15:
            pretty = str(int(value))
        else:
            pretty = ("%.10f" % value).rstrip("0").rstrip(".")
    else:
        pretty = str(value)
    return pretty


def try_calc(query):
    """Ответ на арифметику или None, если это не выражение."""
    expr = _to_expr(query)
    ans = None
    if expr and len(expr) <= MAX_LEN:
        try:
            tree = ast.parse(expr, mode="eval")
            result = _eval(tree)
        except ZeroDivisionError:
            ans = "Делить на ноль нельзя."
        except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError,
                MemoryError, ZeroDivisionError):
            ans = None
        else:
            pretty = _fmt(result)
            if pretty is None or (isinstance(result, (int, float)) and abs(result) > 10 ** 15):
                ans = "Результат слишком большой."
            else:
                ans = "%s = %s" % (expr.replace("**", "^"), pretty)
    return ans
