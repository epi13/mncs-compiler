"""Binary32 products consumed by a second operation after rounding."""
from itertools import product

from check_binary32 import rounded


def cases():
    for left, right, sub in product((False, True), repeat=3):
        def evaluate(a, b, l=left, r=right, minus=sub):
            if (a >= 0 if l else a <= 0) and (b >= 0 if r else b <= 0):
                x = rounded(a * b)
                return x - a if minus else x + a
            return b

        first, second = (">=" if left else "<="), (">=" if right else "<=")
        body = (f"let z: f32 = a - a; if a {first} z {{ if b {second} z {{ "
                f"let x: f32 = a * b; return x {'-' if sub else '+'} a; }} }} return b;")
        yield f"product-{int(left)}-{int(right)}-{int(sub)}", body, evaluate, 3 + int(right != sub)

    yield "squares", "return (a * a) - (b * b);", \
        lambda a, b: rounded(a * a) - rounded(b * b), 4
    yield "squares_add", "return (a * a) + (b * b);", \
        lambda a, b: rounded(a * a) + rounded(b * b), 5
    yield "tiny_square", "if a != a - a { let x: f32 = a * a; return x / x; } return b;", \
        lambda a, b: rounded(a * a) / rounded(a * a) if a != 0 else b, 4
    yield "tiny_pair", "if a > a - a { if b > a - a { let x: f32 = a * b; return x / x; } } return a;", \
        lambda a, b: rounded(a * b) / rounded(a * b) if a > 0 and b > 0 else a, 4
    for swap in (False, True):
        expr = "b * a" if swap else "a * b"
        yield f"nonzero-{int(swap)}", (f"if b >= a / a {{ let x: f32 = {expr}; return x / x; }} return a;"), \
            lambda a, b: rounded(a * b) / rounded(a * b) if b >= a / a else a, 5
        yield f"preserved-{int(swap)}", (f"if a != a - a {{ if b >= a / a {{ let x: f32 = {expr}; "
                                         "return x / x; } } return a;"), \
            lambda a, b: rounded(a * b) / rounded(a * b) if a != 0 and b >= 1 else a, 3
    yield "large_square", "if b >= a / a { return a / (b * b); } return a;", \
        lambda a, b: a / rounded(b * b) if b >= a / a else a, 4
    yield "negative_square", "if b <= (a - a) - (a / a) { return a / (b * b); } return a;", \
        lambda a, b: a / rounded(b * b) if b <= -(a / a) else a, 4
    yield "bounded_square", "if b >= a - a { if b <= a / a { return (b * b) - b; } } return a;", \
        lambda a, b: rounded(b * b) - b if b >= 0 and b <= a / a else a, 3
    yield "bounded_negative", "if b <= a - a { if b >= (a - a) - (a / a) { return (b * b) + b; } } return a;", \
        lambda a, b: rounded(b * b) + b if b <= 0 and b >= -(a / a) else a, 3

    # Two unit lower bounds survive multiplication on its finite edge.
    # A product with only one such bound can still be a tiny divisor.
    for left, right in product((False, True), repeat=2):
        def evaluate(a, b, l=left, r=right):
            unit = rounded(a / a)
            if (a >= unit if l else a <= -unit) and (b >= unit if r else b <= -unit):
                return a / rounded(a * b)
            return b

        unit, minus = ">= a / a", "<= (a - a) - (a / a)"
        first, second = (unit if left else minus), (unit if right else minus)
        body = f"if a {first} {{ if b {second} {{ return a / (a * b); }} }} return b;"
        yield f"divisor-{int(left)}-{int(right)}", body, evaluate, 4

    yield "tiny_divisor", "if b >= a / a { return b / (a * b); } return a;", \
        lambda a, b: b / rounded(a * b) if b >= a / a else a, 5
