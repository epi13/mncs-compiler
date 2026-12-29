"""Finite binary32 quotients from path-local comparisons."""
from itertools import product

from check_binary32 import rounded


def cases():
    # Every combination of polarity, operand order and strictness.
    for neg, strict, swap, invert in product((False, True), repeat=4):
        sign = "<=" if neg else ">="
        less = not (neg ^ swap ^ invert)
        op = ("<" if less else ">") + ("" if strict != invert else "=")
        condition = f"b {op} a" if swap else f"a {op} b"
        yes, no = ("b", "a / b") if invert else ("a / b", "b")
        body = f"if a {sign} a - a {{ if {condition} {{ return {yes}; }} return {no}; }} return a;"

        def evaluate(a, b, negative=neg, tight=strict):
            if not (a <= 0 if negative else a >= 0):
                return a
            small, large = (b, a) if negative else (a, b)
            return a / b if (small < large if tight else small <= large) else b

        label = "".join(str(int(flag)) for flag in (neg, strict, swap, invert))
        yield f"order-{label}", body, evaluate, 2 + int(not strict)

    yield "positive_weak", "if a > a - a { if a <= b { return a / b; } } return b;", \
        lambda a, b: a / b if 0 < a <= b else b, 2
    yield "negative_weak", "if a < a - a { if b <= a { return a / b; } } return b;", \
        lambda a, b: a / b if b <= a < 0 else b, 2
    yield "order_first", "if a < b { if a >= a - a { return a / b; } } return b;", \
        lambda a, b: a / b if 0 <= a < b else b, 2
    yield "weak_factor", "if a >= a - a { if a <= b { return (a / b) * b; } } return a;", \
        lambda a, b: rounded(a / b) * b if 0 <= a <= b else a, 3
    yield "strict_factor", "if a >= a - a { if a < b { return (a / b) * b; } } return a;", \
        lambda a, b: rounded(a / b) * b if 0 <= a < b else a, 2
    yield "reverse", "if a >= a - a { if a < b { return b / a; } } return b;", \
        lambda a, b: b / a if 0 <= a < b else b, 3
    yield "no_sign", "if a < b { return a / b; } return b;", \
        lambda a, b: a / b if a < b else b, 3
    yield "other_arm", "if a >= a - a { if a < b { return a / b; } return a / b; } return b;", \
        lambda a, b: a / b if a >= 0 else b, 3
    yield "equal_zero", "if a == b { return (a / b) * a; } return b;", \
        lambda a, b: rounded(a / b) * a if a == b else b, 3
    yield "not_equal", "if a != b { return a / b; } return b;", \
        lambda a, b: a / b if a != b else b, 3
    yield "rounded_zero", "if a >= a - a { if a < b { let x: f32 = a / b; return x / x; } } return a;", \
        lambda a, b: rounded(a / b) / rounded(a / b) if 0 <= a < b else a, 3
