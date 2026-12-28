"""Replay the Commons scalar selection sites on verified LLVM IR only."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def inspect(ssa, backend):
    selected = json.dumps(ssa, ensure_ascii=False, separators=(",", ":")).encode()
    require(backend["input"]["representation"] == "selected_ssa"
            and backend["input"]["fingerprint"] == digest(selected), "wrong SSA input")
    raw = bytes.fromhex(backend["bytes_hex"])
    require(backend["status"] == "PASS" and backend["artifact_kind"] == "llvm_ir"
            and digest(raw) == backend["bytes_sha256"], "invalid LLVM artifact")
    # Parse, verify and round-trip first. Comments and strings cannot supply sites.
    bitcode = subprocess.check_output(["llvm-as", "-o", "-"], input=raw)
    ir = subprocess.check_output(["llvm-dis", "-o", "-"], input=bitcode).decode()
    requests = [o for o in ssa["obligations"] if ":machine-intent:" in o["identity"]]
    promises = [p for p in backend["promise_decisions"] if p["promise"] == "branchless_realization"]
    require(requests and all(":realization-branchless:" in o["requirement"]
            and o["status"] == "UNKNOWN" for o in requests), "unexpected source intent")
    require(all(not p["permitted"] for p in promises), "unverified lowering promise")
    sites = []
    for function in ssa["functions"]:
        # Reconstruct scalar slot order independently from SSA definitions.
        slots = {}
        def bind(values):
            for value in values:
                key = value["identity"]
                require(key not in slots, "ambiguous SSA definition")
                slots[key] = len(slots)
        bind(function["inputs"])
        for index, block in enumerate(function["blocks"]):
            bind(block["parameters"])
            for inst in block["instructions"]:
                bind(inst["outputs"])
                if "Select" not in inst["kind"]:
                    continue
                subject = inst["semantic_identity"]
                module, name, label, _ = subject.removeprefix("mncs:0.2:operation:").split("::")
                require(function["semantic_identity"] == f"mncs:0.2:function:{module}::{name}"
                        and block["semantic_identity"] == f"mncs:0.2:block:{module}::{name}::{label}",
                        "misplaced select")
                symbol = "mncs_" + module.replace(".", "_") + "__" + name.replace("_", "__")
                body, = re.findall(r"^define void @" + re.escape(symbol) + r"\(.*?^\}", ir, re.M | re.S)
                part, = re.findall(rf"^b{index}:.*?(?=^b[0-9]+:|^\}})", body, re.M | re.S)
                condition, yes, no = (slots[k] for k in inst["inputs"])
                result, = inst["outputs"]
                dest = slots[result["identity"]]
                ty = result["ty"]
                width = 32 if ty == "bool" or "finite" in ty else ty["integer"]["bits"]
                require(width in (32, 64), "unsupported scalar width")
                # A contiguous instruction sequence rules out a control-flow
                # split between loading the candidates and writing the result.
                pattern = (
                    rf"^  (%selc\d+_v{condition}) = load i32, ptr %v{condition}_slot, align 4\n"
                    rf"  (%selt\d+_v{yes}) = load i{width}, ptr %v{yes}_slot, align {width//8}\n"
                    rf"  (%self\d+_v{no}) = load i{width}, ptr %v{no}_slot, align {width//8}\n"
                    r"  (%selb\d+) = icmp ne i32 \1, 0\n"
                    rf"  (%sel\d+) = select i1 \4, i{width} \2, i{width} \3\n"
                    rf"  store i{width} \5, ptr %v{dest}_slot, align {width//8}$"
                )
                matches = re.findall(pattern, part, re.M)
                require(len(matches) == 1, "selection mismatch " + subject)
                sites.append(dict(subject=subject, symbol=symbol, block=index,
                                  slots=[condition, yes, no, dest], width=width, predicate=matches[0][3]))
    require(Counter(s["subject"] for s in sites) == Counter(o["subject"] for o in requests)
            == Counter(p["subject"] for p in promises), "incomplete selection coverage")
    return dict(llvmSelection="PASS", machineCode="UNKNOWN", constantTime="UNKNOWN",
                llvmSha256=digest(raw), ssaSha256=digest(selected), sites=sites)


def main(cli, source):
    with tempfile.TemporaryDirectory() as directory:
        subprocess.run([cli, "compile", source, "--target", "mncs-llvm-ir", "--emit",
                        "ssa,backend", "--output-dir", directory, "--quiet"],
                       stdout=subprocess.DEVNULL, check=True, timeout=180)
        ssa, backend = [json.loads((Path(directory) / (name + ".json")).read_bytes())
                        for name in ("ssa", "backend")]
    report = inspect(ssa, backend)
    require(len(report["sites"]) == 3, "expected three Commons requests")
    raw = bytes.fromhex(backend["bytes_hex"])
    # Valid IR with a fresh digest but inverted predicate or swapped candidates,
    # and equivalent branch/phi control flow that violates the IR request.
    for pattern, replacement in [
        (rb"icmp ne i32 (%selc\w+), 0", rb"icmp eq i32 \1, 0"),
        (rb"(select i1 %selb\d+, )(i64 %selt\w+), (i64 %self\w+)", rb"\1\3, \2"),
        (rb"(%sel\d+) = select i1 (%selb\d+), i64 (%selt\w+), i64 (%self\w+)",
         rb"br i1 \2, label %take_yes, label %take_no\ntake_yes:\n  br label %join_sel\n"
         rb"take_no:\n  br label %join_sel\njoin_sel:\n  \1 = phi i64 [ \3, %take_yes ], [ \4, %take_no ]"),
    ]:
        changed, count = re.subn(pattern, replacement, raw, count=1)
        require(count == 1, "missing mutation site")
        try:
            inspect(ssa, dict(backend, bytes_hex=changed.hex(), bytes_sha256=digest(changed)))
        except ValueError as error:
            require(str(error).startswith("selection mismatch "), str(error))
        else:
            raise ValueError("accepted corrupted selection")
    print(json.dumps(dict(report, sourceSha256=digest(Path(source).read_bytes())), indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
