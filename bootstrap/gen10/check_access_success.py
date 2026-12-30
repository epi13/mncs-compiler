"""Verify normal-path index evidence, identity restrictions and retained traps."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.parse import unquote


def run(source, action, *args, code=0):
    p = subprocess.run([sys.argv[1], action, source, *args], capture_output=True, timeout=120)
    if p.returncode != code:
        raise SystemExit((action, args, p.returncode, p.stdout[:500], p.stderr[:500]))
    return json.loads(p.stdout)


def check(module, expected, answers, source=None):
    if source is None:
        source = Path(__file__).with_name(module + ".mncs")
    rows = run(source, "obligations")["obligations"]
    if Counter((r["identity"], r["status"]) for r in rows) != Counter(
        (r["obligation"], r["status"]) for r in run(source, "verify", code=1)
    ):
        raise SystemExit("verification disagrees with obligations")

    groups = defaultdict(list)
    for row in rows:
        if any(k in row["identity"] for k in ("sequence-index-bounds:", "sequence-replace-bounds:")):
            groups[row["subject"].split("::")[1]].append(row)

    if groups.keys() != expected.keys():
        raise SystemExit(groups.keys())
    for name, premises in expected.items():
        checks = sorted(groups[name], key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
        for row, prior in zip(checks, premises, strict=True):
            if prior is None:
                if row["status"] != "UNKNOWN" or not row.get("fallback"):
                    raise SystemExit(("missing runtime check", row))
            elif (row["status"] != "PASS" or row.get("fallback") or row["freshness"] != "current"
                  or row["method"] != "language-guarded-sequence-range"
                  or {c["subject"] for c in checks}.intersection(row["dependencies"])
                  != {row["subject"], *(checks[i]["subject"] for i in prior)}):
                raise SystemExit(("missing earlier access", row))

    if module == "access_product":
        program = json.loads(run(source, "canonicalize")["json"])
        for fn in program["functions"]:
            name = fn["name"]
            if name not in ("scaled", "stride", "offset", "update"):
                continue
            proved, = [row for row in groups[name] if row["status"] == "PASS"]
            ops = fn["body"]["blocks"][0]["operations"]
            product, = [op["id"] for op in ops if op["kind"].get("integer", {}).get("operator") == "mul"]
            if product not in {unquote(dep).split("::")[-1] for dep in proved["dependencies"]}:
                raise SystemExit(("missing product dependency", name))

    if module == "access_chain":
        program = json.loads(run(source, "canonicalize")["json"])
        for fn in program["functions"]:
            name = fn["name"]
            if name not in ("chain", "dividend", "residue"):
                continue
            proved, = [row for row in groups[name] if row["status"] == "PASS"]
            operations = fn["body"]["blocks"][0]["operations"]
            # All integer operations before the second read form its proof.
            # The wrapping result addition after the read is unrelated.
            required = {op["id"] for op in operations[:-1] if "integer" in op["kind"]}
            actual = {unquote(dep).split("::")[-1] for dep in proved["dependencies"]}
            if len(required) != (5 if name == "chain" else 1) or not required <= actual:
                raise SystemExit(("missing arithmetic path", name, required, actual))

    with tempfile.TemporaryDirectory() as directory:
        args = Path(directory) / "args.json"
        args.write_text("[]")
        for name, answer in answers.items():
            call = run(source, "call", "--module", f"proofs.{module}", "--function", name,
                       "--args", args, code=int(not isinstance(answer, int)))["call"]
            if not isinstance(answer, int):
                if call["status"] != "runtime_failure" or (answer or "bound") not in call["failure_reason"]:
                    raise SystemExit((name, call))
            elif call["returned"][0]["integer"]["value"] != answer:
                raise SystemExit((name, call))


# Numbers identify the earlier accesses on which a proof depends.
check("access_success",
      dict(repeat=[None, [0]], larger=[None, [0]], smaller=[None, None],
           unrelated=[None, None], other_slot=[None, None], arms=[None, None],
           update=[None, [0]], copy=[None, [0], [0]]),
      dict(twice_ok=22, exact_ok=44, updated=42, copied=4, empty=None,
           short_exact=None, short_view=None, different=None, update_edge=None,
           copy_edge=None, left=None, right=None))
check("access_paths",
      dict(repeated=[None, [0]], different=[None, None], diamond=[None, None, [0, 1]],
           bypass=[None, None], exact=[None, [0]], foreign=[None, None],
           skipped=[None, None], fixed=[None, [0]]),
      dict(field_ok=7, left_ok=11, right_ok=13, exact_ok=3, three_trips=20,
           field_edge=None, left_edge=None, right_edge=None, open_path=None,
           foreign_edge=None, zero_trips=None, first_edge=None))
check("access_order",
      dict(stride=[None, [0]], retreat=[None, [0]], first=[None, [0]],
           bounded=[None, [0]], past=[None, None], wrap_add=[None, None],
           wrap_sub=[None, None]),
      dict(stride_ok=8, retreat_ok=8, first_ok=3, mask_ok=3, empty=None,
           too_far=None, add_edge=None, sub_edge=None,
           overflow="integer add overflow", underflow="integer sub overflow"))
print("Verified 48 bounds obligations, 13 results and 21 retained traps")

check("access_chain",
      dict(chain=[None, [0]], residue=[None, [0]], dividend=[None, [0]],
           wrong_divisor=[None, None], wrapped=[None, None], toggled=[None, None],
           foreign=[None, None]),
      dict(good=10, mod_ok=8, small=6, bad_divisor=None, zero="integer div overflow",
           mod_zero="integer mod overflow", bad_sub="integer sub overflow",
           bad_add="integer add overflow", wrapped_edge=None, toggle_edge=None,
           foreign_edge=None))
print("Verified 14 chained bounds obligations, three results and eight retained traps")

# A proven increment does not prove the following access. Every earlier
# dynamic read or update used as an arithmetic premise must remain checked.
check("index_arithmetic",
      dict(next_slot=[None], pair=[None, None], after_update=[None],
           before=[None], other=[None], underflow=[None], bypass=[None],
           next_access=[None, None], projected=[None], sibling=[None],
           joined=[None, None], wider=[None, None], unchecked=[None],
           no_trip=[None], both_indices=[None, None], through_loop=[None],
           checked=[None, None], forwarded=[None], unchecked_seed=[None],
           unchecked_step=[None, None], wide_step=[None, None]),
      dict(carried_empty=8, carried_last=7, carried_index_trap=None,
           seed_trap="integer add overflow", step_trap="integer add overflow",
           forwarded_ok=2, wide_trap="integer sub overflow",
           left_path=7, right_path=0, bad_width="integer sub overflow",
           bad_branch="integer add overflow", empty_loop="integer add overflow",
           fields_ok=1, fields_bad="integer add overflow", across=42,
           loop_ok=11, loop_empty=8, edge=10, product=42, changed=1, past=None, short=None,
           wrap="integer sub overflow", skipped="integer add overflow"))


def arithmetic(source, expected):
    rows = run(source, "obligations")["obligations"]
    for name, count in expected.items():
        group = [r for r in rows if r["subject"].split("::")[1] == name]
        row, = [r for r in group if "integer-overflow:" in r["identity"]
                and "explicit-Wrapping" not in r["method"]
                and "iteration-counter-decrement" not in r["method"]]
        if not count:
            if row["status"] != "UNKNOWN" or not row.get("fallback"):
                raise SystemExit(("unsafe arithmetic", row))
            continue
        checks = sorted((r for r in group if "sequence-index-bounds:" in r["identity"]
                         or "sequence-replace-bounds:" in r["identity"]),
                        key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
        premises = [r["subject"] for r in checks[:count]]
        if (len(premises) != count or row["status"] != "PASS" or row.get("fallback")
                or row["freshness"] != "current" or Counter(row["dependencies"][2:]) != Counter(premises)
                or any(r["status"] != "UNKNOWN" or not r.get("fallback") for r in checks)):
            raise SystemExit(("incorrect access dependencies", row, checks))


root = Path(__file__).parent
arithmetic(root / "index_arithmetic.mncs",
           dict(next_slot=1, pair=2, after_update=1, next_access=1,
                before=0, other=0, underflow=0, bypass=0,
                projected=1, sibling=0, joined=2, wider=0, unchecked=0,
                no_trip=0, both_indices=2, through_loop=1, checked=2, forwarded=1,
                unchecked_seed=0, unchecked_step=0, wide_step=0))
arithmetic(root / "library/spatial/grid.mncs", dict(grid_query=1))
print("Verified arithmetic after successful indexing and retained grid bounds")

check("index_offsets",
      dict(scaled=[None], short=[None], pair=[None, None, None], update=[None],
           earlier=[None], wrapped=[None], unchecked=[None], divided=[None]),
      dict(edge=5, two=10, replaced=8, half=5, earlier_ok=9,
           negative="integer sub overflow", missing=None, before="integer mul overflow",
           wrap="integer sub overflow", other="integer sub overflow"))


def offsets():
    rows = run(root / "index_offsets.mncs", "obligations")["obligations"]
    # In source order, None requires a runtime check. Each tuple lists
    # the exact preceding SSA operation numbers supporting this proof.
    expected = {
        "scaled": [(0,), (0, 2), (0, 2, 4)],
        "short": [(0,), (0, 2), None],
        "pair": [(1,), (1, 2, 5), (1, 2, 5, 6)],
        "update": [(1, 5, 7)],
        "earlier": [None, (1, 2)],
        "wrapped": [None],
        # A successful j * 4 is at most U64_MAX - 3, independently of a[i].
        "unchecked": [None, (2,), None],
        "divided": [(), (), (0, 2, 4, 7)],
    }

    def number(subject):
        return int(unquote(subject).split("$")[-1])

    for name, proofs in expected.items():
        checks = [r for r in rows if r["subject"].split("::")[1] == name
                  and "integer-overflow:" in r["identity"] and "Wrapping" not in r["method"]]
        for row, proof in zip(sorted(checks, key=lambda r: number(r["subject"])), proofs, strict=True):
            if proof is None:
                if row["status"] != "UNKNOWN" or not row.get("fallback"):
                    raise SystemExit(("lost offset trap", row))
                continue
            deps = row["dependencies"][2:]
            if (row["status"] != "PASS" or row.get("fallback") or row["freshness"] != "current"
                    or any(d.split("::")[1] != name for d in deps)
                    or tuple(sorted(map(number, deps))) != proof):
                raise SystemExit(("wrong offset premises", name, row))


offsets()
print("Verified 19 offset obligations, five results and five retained traps")


def offset_limits():
    # Enumerate every legal slot independently of the compiler's intervals.
    functions = []
    expected = {}
    for cap in (2, 3, 8, 17, 257):
        for stride in (2, 7, 64):
            limit = max(i * stride + 1 for i in range(cap))
            for delta in (0, 1):
                name = f"p_{cap}_{stride}_{delta}"
                expected[name] = "PASS" if delta == 0 else "UNKNOWN"
                functions.append(f"""
fn {name}(a: [u64; up_to {cap}], i: u64) -> (result: u64) {{
    let v: u64 = a[i];
    return v +% ({limit - delta} - (i * {stride} + 1));
}}
""")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "limits.mncs"
        path.write_text("mncs 0.19;\nmodule proofs.limits;\n" + "".join(functions))
        groups = defaultdict(list)
        for row in run(path, "obligations")["obligations"]:
            if "integer-overflow:" in row["identity"] and "Wrapping" not in row["method"]:
                groups[row["subject"].split("::")[1]].append(row)
        if groups.keys() != expected.keys():
            raise SystemExit("Missing offset limit functions")
        for name, rows in groups.items():
            rows.sort(key=lambda r: int(unquote(r["subject"]).split("$")[-1]))
            if [r["status"] for r in rows] != ["PASS", "PASS", expected[name]]:
                raise SystemExit(("offset boundary disagreement", name, rows))


offset_limits()
print("Verified 15 exact offset limits and 15 one-short controls")

check("derived_access",
      dict(lookup=[None, [0]], short=[None, None], view=[None, None],
           store=[None, [0]], grid=[None, None, [0, 1]], updated=[None, [0]],
           before=[None, None], wrong=[None, None], wrapped=[None, None]),
      dict(read_ok=5, write_ok=5, grid_ok=13, changed=5, one_short=None,
           empty=None, seed=None, late=None, other=None, wrap=None))


def derived_access_paths():
    source = root / "derived_access.mncs"
    rows = run(source, "obligations")["obligations"]
    program = json.loads(run(source, "canonicalize")["json"])
    for fn in program["functions"]:
        name = fn["name"]
        if name not in ("lookup", "store", "grid", "updated"):
            continue
        row, = [r for r in rows if r["subject"].split("::")[1] == name
                and r["method"] == "language-guarded-sequence-range"]
        ops = fn["body"]["blocks"][0]["operations"]
        definitions = {result["id"]: op for op in ops for result in op["results"]}
        access = next(op for op in ops if op["id"] == unquote(row["subject"]).split("::")[-1])
        pending = [access["operands"][1]]
        required = set()
        while pending:
            op = definitions.get(pending.pop())
            if op and "integer" in op["kind"] and op["id"] not in required:
                required.add(op["id"])
                pending.extend(op["operands"])
        evidence = {unquote(d).split("::")[-1] for d in row["dependencies"]}
        if len(required) != 2 or not required <= evidence:
            raise SystemExit(("missing derived access dependencies", name, required, evidence))


derived_access_paths()
print("Verified 19 derived access obligations, four results and six retained traps")


def derived_access_limits():
    functions = []
    expected = {}
    for cap, stride in ((2, 3), (7, 2), (8, 4), (17, 7), (257, 2)):
        length = 1 + max(i * stride + stride - 1 for i in range(cap))
        for size in (length, length - 1):
            for write in (False, True):
                name = f"p_{cap}_{size}_{int(write)}"
                target = f"[u64; {size}]"
                index = f"i * {stride} + {stride - 1}"
                result = f"replace(b, {index}, x)" if write else f"x +% b[{index}]"
                functions.append(f"""
fn {name}(a: [u64; up_to {cap}], b: {target}, i: u64) -> (result: {target if write else 'u64'}) {{
    let x: u64 = a[i];
    return {result};
}}
""")
                expected[name] = [None, [0] if size == length else None]
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "derived_limits.mncs"
        path.write_text("mncs 0.19;\nmodule proofs.derived_limits;\n" + "".join(functions))
        check("derived_limits", expected, {}, source=path)


derived_access_limits()
print("Verified ten exact read/update lengths and ten one-short controls")

# The later b[1] check is weaker than the variable-length witness and
# must not replace it in the proof of the scaled access.
check("view_witness",
      dict(floor=[None, [0]], short=[None, None], sibling=[None, None],
           lookup=[None, None, [1], [0, 1]], under=[None, None, None],
           skipped=[None, None], wrapped=[None, None]),
      dict(ok=4, scaled=11, missing=None, edge=None, foreign=None, tiny=None,
           bypass=None, wrap=None))
print("Verified 17 view obligations, two results and six retained traps")


def view_limits():
    # Enumerate all actual lengths and all possible masked operands.
    # The first access must succeed before it can justify the second.
    functions = []
    expected = {}
    for floor in range(8):
        for mask in range(8):
            name = f"window_{floor}_{mask}"
            safe = all((j & mask) < length for length in range(12)
                       for i in range(4) if floor + (i & 3) < length
                       for j in range(8))
            expected[name] = [None, [0] if safe else None]
            functions.append(f"""
fn {name}(a: [u64; up_to 11], i: u64, j: u64) -> (result: u64) {{
    let x: u64 = a[{floor} + (i & 3)];
    return x +% a[j & {mask}];
}}
""")
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "view_limits.mncs"
        path.write_text("mncs 0.19;\nmodule proofs.view_limits;\n" + "".join(functions))
        check("view_limits", expected, {}, source=path)


view_limits()
print("Verified 64 view range pairs against every possible length and masked operand")

check("access_product",
      dict(scaled=[None, [0]], stride=[None, [0]], offset=[None, [0]],
           zero=[None, None], wrapped=[None, None], update=[None, [0]],
           sibling=[None, None]),
      dict(ok=8, reverse=6, shifted=8, changed=19, empty=None,
           large="integer mul overflow", collapse=None, overflow=None, foreign=None))
print("Verified 14 product access obligations, four results and five retained traps")


def product_limits():
    # With no wrap and a positive multiplier the product is at least i.
    # At multiplier zero, length one and index one refute the implication.
    functions, expected = [], {}
    for floor in range(4):
        for mask in range(4):
            for side in ("left", "right"):
                name = f"stride_{floor}_{mask}_{side}"
                safe = all(i < length for length in range(17) for i in range(17)
                           for k in range(4) if i * (floor + (k & mask)) < length)
                expected[name] = [None, [0] if safe else None]
                factor = f"({floor} + (k & {mask}))"
                product = f"{factor} * i" if side == "left" else f"i * {factor}"
                functions.append(f"""
fn {name}(a: [u64; up_to 16], i: u64, k: u64) -> (result: u64) {{
    let x: u64 = a[{product}];
    return x +% a[i];
}}
""")
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "product_limits.mncs"
        source.write_text("mncs 0.19;\nmodule proofs.product_limits;\n" + "".join(functions))
        check("product_limits", expected, {}, source=source)


product_limits()
print("Verified 32 stride intervals in both operand orders against concrete access pairs")
