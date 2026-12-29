"""Strict binary32 differences survive gradual underflow, but can overflow."""
from itertools import product

from check_binary32 import rounded


def ratio(x):
    value = rounded(x)
    return value / value


def cases():
    for swap, reverse, weak, invert in product((False, True), repeat=4):
        # Make the selected edge establish a < b or a <= b.
        op = (">" if swap != invert else "<") + ("=" if weak != invert else "")
        condition = f"b {op} a" if swap else f"a {op} b"
        diff = "b - a" if reverse else "a - b"
        use = f"let d: f32 = {diff}; return d / d;"
        yes, no = ("return a;", use) if invert else (use, "return a;")
        body = f"if {condition} {{ {yes} }} {no}"

        def evaluate(a, b, rev=reverse, inclusive=weak):
            if a < b or (inclusive and a == b):
                return ratio(b - a if rev else a - b)
            return a

        name = "".join(str(int(flag)) for flag in (swap, reverse, weak, invert))
        yield "difference-" + name, body, evaluate, 3 + int(weak)

    yield "equal", "if a == b { return a - b; } return b;", lambda a, b: a - b if a == b else b, 2
    yield "equal_zero", "if a != b { return a; } let d: f32 = a - b; return d / d;", \
        lambda a, b: a if a != b else ratio(a - b), 3
    yield "two_weak", "if a <= b { if a >= b { return b - a; } } return a;", \
        lambda a, b: b - a if a == b else a, 2
    yield "other_arm", "if a < b { return a; } let d: f32 = a - b; return d / d;", \
        lambda a, b: a if a < b else ratio(a - b), 4
    yield "strict_zero", "if a < b { return (a - a) / (b - a); } return b;", \
        lambda a, b: (a - a) / rounded(b - a) if a < b else b, 3
    yield "unsafe_reciprocal", "if a < b { return b / (b - a); } return b;", \
        lambda a, b: b / rounded(b - a) if a < b else b, 4
    yield "rounded_product", "if a < b { let d: f32 = b - a; let x: f32 = d * d; return x / x; } return a;", \
        lambda a, b: ratio(rounded(b - a) ** 2) if a < b else a, 5
    yield "unordered", "let d: f32 = a - b; return d / d;", lambda a, b: ratio(a - b), 4

    # A weak inequality suffices for the sign of the difference. The
    # second operation combines opposite signs, including exact zeros.
    for reverse, weak in product((False, True), repeat=2):
        comparison = "<=" if weak else "<"
        diff, combine = ("b - a", "a - d") if reverse else ("a - b", "a + d")
        body = (f"if a >= a - a {{ if a {comparison} b {{ let d: f32 = {diff}; "
                f"return {combine}; }} }} return a;")

        def combine_result(a, b, rev=reverse, inclusive=weak):
            if a >= 0 and (a < b or (inclusive and a == b)):
                return a - rounded(b - a) if rev else a + rounded(a - b)
            return a

        yield f"combine-{int(reverse)}{int(weak)}", body, combine_result, 3
