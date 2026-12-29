"""Replay the independent two-stage binary64 pins through one native process."""
import argparse
import json
import operator
import struct
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

from check_binary64 import CASES, ROOT, TARGET, SOURCE, check


def sources(root):
    for name, (fn, arity, _) in CASES.items():
        yield name, name, SOURCE, fn, arity
    source = root / "matrix.mncs"
    predicates = [("==", operator.eq), ("!=", operator.ne), ("<", operator.lt),
                  ("<=", operator.le), (">", operator.gt), (">=", operator.ge)]
    for i, (symbol, predicate) in enumerate(predicates):
        for reverse in (False, True):
            for yes in (False, True):
                name = f"guard_{i}_{int(reverse)}_{int(yes)}"
                for literal in ("1.0", "-1.0"):
                    key = name + ("_negative" if literal.startswith("-") else "")
                    left, right = (literal, "a") if reverse else ("a", literal)
                    arms = f"a, {literal}" if yes else f"{literal}, a"
                    source.write_text(
                        "mncs 0.19; module mncs.compiler.live.native_binary64;\n"
                        f"fn {name}(a: f64) -> (result: f64) {{ "
                        f"return {literal} / select({left} {symbol} {right}, {arms}); }}\n")

                    def oracle(a, bound=float(literal), pred=predicate, rev=reverse, arm=yes):
                        condition = pred(bound, a) if rev else pred(a, bound)
                        return bound / (a if condition == arm else bound)

                    yield key, name, source, oracle, 1


def request(source, name, pin):
    def pack(data):
        return struct.pack("<Q", len(data)) + data

    data = source.read_bytes()
    pages = [data[i:i+1024] for i in range(0, len(data), 1024)]
    return (struct.pack("<Q", 1) + pack(b"00_" + source.name.encode())
            + struct.pack("<QQ", len(data), len(pages)) + b"".join(map(pack, pages))
            + pack((TARGET + name).encode()) + pack(bytes.fromhex(pin)))


def qualify(root, constructor, raw):
    cases = json.loads((ROOT / "evidence/gen10-native/constructor-binary64.json").read_bytes())["cases"]
    additions = json.loads((ROOT / "evidence/gen10-native/binary64-magnitude.json").read_bytes())["cases"]
    if cases.keys() & additions.keys():
        raise ValueError("successor overwrote a historical case")
    cases.update(additions)
    seen = set()
    runs = traps = 0

    def invoke(source, name, pin, dest, status):
        before = set(root.iterdir())
        p = subprocess.run([constructor, source, TARGET + name, pin, dest],
                           env={"PATH": ""}, capture_output=True, timeout=30)
        if p.returncode != status or (status and set(root.iterdir()) != before):
            raise ValueError((name, status, p.returncode, p.stderr[:200]))

    for key, name, source, fn, arity in sources(root):
        row = cases[key]
        pin = row["pin"]
        bad = f"{int(pin, 16) ^ 1:064x}"
        exe = root / key
        invoke(source, name, bad, exe, 4)
        invoke(source, name, pin, exe, 0)
        code = exe.read_bytes()
        if sha256(code).hexdigest() != row["elf"]:
            raise ValueError((key, "ELF mismatch"))
        if raw:
            path = root / "request"
            for digest, expected in [(pin, code), (bad, b"")]:
                path.write_bytes(request(source, name, digest))
                p = subprocess.run([raw, path], env={"PATH": ""}, capture_output=True,
                                   check=True, timeout=30)
                if p.stdout != expected:
                    raise ValueError((key, "raw transport mismatch"))
        r, t = check(exe, fn, arity)
        if (r, t) != (row["runs"], row["traps"]):
            raise ValueError((key, r, t))
        runs += r
        traps += t
        seen.add(key)
    if set(cases) - seen != {"diamond_safe", "diamond_unknown", "swapped"}:
        raise ValueError(set(cases) - seen)
    pin = cases["half"]["pin"]
    dest = root / "rejected"
    for name in ("wrong", "mixed", "trig"):
        invoke(SOURCE, name, pin, dest, 4)
    invoke(SOURCE, "half", pin[:-1], dest, 3)
    changed = root / SOURCE.name
    changed.write_text(SOURCE.read_text().replace("a * 0.5", "a * 2.0"))
    invoke(changed, "half", pin, dest, 4)
    link = root / "link.mncs"
    link.symlink_to(SOURCE)
    invoke(link, "half", pin, dest, 2)
    dest.write_bytes(b"keep")
    invoke(SOURCE, "half", pin, dest, 2)
    if dest.read_bytes() != b"keep":
        raise ValueError("overwrote existing destination")
    print(json.dumps(dict(cases=len(seen), runs=runs, traps=traps, wrong_pins=len(seen),
                          raw_parity=bool(raw), extra_rejections=7)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("constructor", type=Path)
    parser.add_argument("--raw-project", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        qualify(Path(folder), args.constructor.resolve(),
                args.raw_project.resolve() if args.raw_project else None)
