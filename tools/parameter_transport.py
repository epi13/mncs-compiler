"""Bind verified VmEmitResult operands to the MNCS parameter liveness pass."""
import struct
import subprocess

from native_vm_artifact import _WireItems, flist


def filtered(node, keep):
    if isinstance(node, _WireItems):
        # Packed spines store the last argument first.
        return _WireItems(item for item, live in zip(node, reversed(keep), strict=True) if live)
    rows = []
    for live in keep:
        if live:
            rows.append(node)
        node = node["$p"]["tail"]
    for row in reversed(rows):
        node = {"$v": row["$v"], "$p": {"head": row["$p"]["head"], "tail": node}}
    return node


def project_parameters(value, executable, request):
    removed = 0
    for function in flist(value["functions"]):
        blocks = flist(function["blocks"])
        params = {b["id"]: [p["id"] for p in flist(b["parameters"])] for b in blocks}
        if len(params) != len(blocks):
            raise ValueError("duplicate block")
        # Preserve function ABI, implicit failure transfers and iteration roles.
        fixed = {0}
        for loop in flist(function["bounded_iterations"]):
            fixed.update(v for k, v in loop.items() if k.endswith("_block"))
        roots, edges, transfers = set(), [], []
        for block in blocks:
            if block["has_failure_target"]:
                fixed.add(block["failure_target"])
            if block["is_error_path"]:
                fixed.add(block["id"])
            for inst in flist(block["instructions"]):
                roots.update(x["value"] for x in flist(inst["inputs"]))
            term = block["terminator"]
            data = term["$p"]
            if term["$v"] == 0:
                roots.add(data["value"])
            elif term["$v"] == 2:
                roots.add(data["condition"])
            elif term["$v"] not in (1, 3):
                raise ValueError("unknown terminator")
            for prefix in {0: (), 1: ("",), 2: ("then_", "else_"), 3: ()}[term["$v"]]:
                target, key = data[prefix + "target"], prefix + "arguments"
                args = [a["value"] for a in flist(data[key])]
                edges.extend(zip(params[target], args, strict=True))
                transfers.append((data, key, target))
        for block in fixed:
            roots.update(params[block])
        # Oversized functions keep the original verified graph unchanged.
        if (not edges or len(edges) > 4096 or len(roots) > 4096
                or any(x >= 8192 for x in roots)
                or any(max(dst, src) >= 8192 for dst, src in edges)
                or any(x >= 8192 for row in params.values() for x in row)):
            continue
        words = [len(roots), *sorted(roots), len(edges), *(dst*8192+src for dst, src in edges)]
        request.write_bytes(struct.pack(f"<{len(words)}Q", *words))
        mask = subprocess.check_output([executable, request], timeout=30)
        if not mask:
            continue  # propagation budget exhausted
        if len(mask) != 1024:
            raise ValueError("invalid parameter mask")
        def live(x):
            return bool(mask[x//8] & (1 << (x%8)))
        if not all(map(live, roots)) or any(live(dst) and not live(src) for dst, src in edges):
            raise ValueError("incomplete dependency closure")
        keep = {b: list(map(live, ids)) for b, ids in params.items()}
        for block in blocks:
            row = keep[block["id"]]
            removed += row.count(False)
            block["parameters"] = filtered(block["parameters"], row)
        for data, key, target in transfers:
            data[key] = filtered(data[key], keep[target])
    return removed
