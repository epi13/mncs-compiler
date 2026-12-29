"""Check path-local binary32 finiteness without dropping the first trap."""
from itertools import product
import operator

from check_binary32 import rounded


OPS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}


def cases():
    for (i, first), (j, second), swap in product(enumerate(OPS), enumerate(OPS), (False, True)):
        rhs = f"b {second} a" if swap else f"a {second} b"
        body = f"let x: f32 = a {first} b; return (x - x) + ({rhs});"

        def evaluate(a, b, f=OPS[first], g=OPS[second], rev=swap):
            x = rounded(f(a, b))
            y = rounded(g(b, a) if rev else g(a, b))
            return (x - x) + y

        reuse = first == second and (not swap or first != "/")
        yield f"pair-{i}{j}{int(swap)}", body, evaluate, 3 if reuse else 4

    for index, expr in enumerate(("b / b", "(a - a) / b", "a / a", "b / a")):
        def evaluate(a, b, i=index):
            x = rounded(a / b)
            numerator = (b, a - a, a, b)[i]
            return (x - x) + rounded(numerator / (b if i < 2 else a))

        yield f"divisor-{index}", f"let x: f32 = a / b; return (x - x) + ({expr});", evaluate, 3 + int(index >= 2)

    yield "copy", "let x: f32 = a / b; if x > a { return b / b; } return a / b;", \
        lambda a, b: b / b if rounded(a / b) > a else a / b, 3
    yield "siblings", "if a < b { return a / b; } return b / b;", \
        lambda a, b: a / b if a < b else b / b, 4
    yield "reverse_arm", "if a > b { return a * b; } return b * a;", \
        lambda a, b: a * b if a > b else b * a, 4
    yield "different_value", "let x: f32 = a / b; return x / b;", \
        lambda a, b: rounded(a / b) / b, 4
    yield "underflow", "let x: f32 = a / b; return x / x;", \
        lambda a, b: rounded(a / b) / rounded(a / b), 4
    yield "signed_zero", "let x: f32 = a / b; if x == x { return (a - a) / b; } return x;", \
        lambda a, b: (a - a) / b if rounded(a / b) == rounded(a / b) else a, 3
