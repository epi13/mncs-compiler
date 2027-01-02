"""Lower verified acyclic Gen-10 scalar decision functions to portable Go."""

from pathlib import Path
import argparse, json, tempfile
import gen9
from mncs_c11_backend import decode_dag_ssa_module

U64 = {"integer": {"bits": {"I": 64}, "signed": False}}


def emit(fn):
    ids = {}

    def declare(item):
        ty = item["ty"]
        if ty != U64 and ty != "bool":
            raise ValueError("unsupported scalar")
        ids[item["identity"]] = (
            "v" + str(len(ids)),
            "bool" if ty == "bool" else "uint64",
        )

    for arg in fn["inputs"]:
        declare(arg)
    if (
        any(i["ty"] != U64 for i in fn["inputs"] + fn["outputs"])
        or len(fn["outputs"]) != 1
    ):
        raise ValueError("ABI")
    args = ", ".join(name + " " + ty for name, ty in ids.values())
    blocks = {b["identity"]: b for b in fn["blocks"]}
    labels = {k: "b" + str(i) for i, k in enumerate(blocks)}

    def var(i):
        return ids[i][0]

    lines = [
        "// Code generated from verified MNCS. DO NOT EDIT.",
        "package main",
        "func mncsStep(" + args + ") uint64 {",
    ]
    for b in blocks.values():
        for o in b["parameters"] + [
            o for ins in b["instructions"] for o in ins["outputs"]
        ]:
            declare(o)
            name, ty = ids[o["identity"]]
            lines.extend([f"var {name} {ty}", "_ = " + name])

    def branch(t, prefix=""):
        dest = t[prefix + "target"]
        vs = [var(x["identity"]) for x in blocks[dest]["parameters"]]
        src = [var(x) for x in t[prefix + "arguments"]]
        if len(vs) != len(src):
            raise ValueError("branch arity")
        if vs:
            lines.append(",".join(vs) + "=" + ",".join(src))
        lines.append("goto " + labels[dest])

    lines.append("goto b0")
    for key, b in blocks.items():
        if b["path"] != "normal":
            continue
        lines.append(labels[key] + ":")
        for ins in b["instructions"]:
            (out,) = ins["outputs"]
            ((op, data),) = ins["kind"].items()
            operands = list(map(var, ins["inputs"]))
            if ins["effects"] or ins["capability_uses"]:
                raise ValueError("effectful operation")
            if op == "Constant":
                expr = str(int(data["value"]["I"]))
            elif op == "IntegerCompare":
                symbol = {
                    "eq": "==",
                    "ne": "!=",
                    "lt": "<",
                    "gt": ">",
                    "le": "<=",
                    "ge": ">=",
                }[data["predicate"]]
                expr = symbol.join(operands)
            elif op == "BooleanOp":
                expr = {"or": "||", "and": "&&"}[data["operator"]].join(operands)
            else:
                raise ValueError(op)
            lines.append(var(out["identity"]) + "=" + expr)
        ((op, t),) = b["terminator"].items()
        if op == "Branch":
            branch(t)
        elif op == "ConditionalBranch":
            lines.append("if " + var(t["condition"]) + "{")
            branch(t, "then_")
            lines.append("}")
            branch(t, "else_")
        elif op == "Return":
            lines.append("return " + var(t["values"][0]))
        else:
            raise ValueError(op)
    return "\n".join(lines + ["}", ""])


def find_function(mod, target):
    fn_by_id = {}
    for fn in mod.get("functions", []):
        if "identity" in fn:
            fn_by_id[fn["identity"]] = fn
        if "semantic_identity" in fn:
            fn_by_id[fn["semantic_identity"]] = fn
    return fn_by_id[target]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm", required=True, type=Path)
    parser.add_argument(
        "--compiler",
        type=Path,
        default=Path(__file__).resolve().parents[1] / ".build/gen10/stage3.elf",
    )
    parser.add_argument("--target", required=True)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("source", type=Path)
    a = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        artifact = Path(tmp) / "program.json"
        gen9.build(
            [(a.source.name, a.source.read_bytes())],
            a.target,
            a.compiler.resolve(),
            a.vm.resolve(),
            artifact,
        )
        mod = decode_dag_ssa_module(json.loads(artifact.read_bytes()))
        code = emit(find_function(mod, a.target))
        with a.output.open("x") as f:
            f.write(code)
