"""Build the bounded Linux AMD64 binary32 source constructor."""
import argparse
import json
from pathlib import Path

import build_full_image as image
import bootstrap_sources
import gen9
from bootstrap_gen9 import use_transport
import rebuild_decimal as rebuild


def closure(seed, vm, std, library):
    _, parent, _ = rebuild.self_inputs(seed, vm, std)
    files = rebuild.binary32_sources(parent)[:-1]
    for label in ("10_encoding", "10_sha256", "11_image_fields", "12_full_image",
                  "13_artifact_digest", "14_project_wire", "15_scalar_ops", "16_elf64_leaf"):
        base = library if label.startswith("10_") else gen9.ROOT / "src/compiler"
        files.append((label + ".mncs", (base / (label[3:] + ".mncs")).read_bytes()))
    files.append(("17_binary32.mncs", (gen9.ROOT / "tools/native_image/binary32.mncs").read_bytes()))
    patch = gen9.ROOT / "bootstrap/binary32-literals.patch"
    return bootstrap_sources.apply_delta(files, patch.read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("seed", "vm", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("std", "library"):
        parser.add_argument("--" + name, type=Path, default=gen9.ROOT / "bootstrap/stdlib")
    parser.add_argument("--transport-dir", type=Path)
    parser.add_argument("--cc", default="clang")
    parser.set_defaults(raw=True, check_project=False, export_c=None)
    args = parser.parse_args()
    files = closure(args.seed, args.vm, args.std, args.library)
    parent = args.seed.read_bytes()
    if gen9.digest(parent) != gen9.SUBNORMAL_SHA256:
        raise ValueError("expected verified subnormal parent")
    target = "mncs:0.2:function:mncs.compiler.binary32.v1::compile"
    with use_transport(args.transport_dir):
        print(json.dumps(image.build(args, files, target, parent, gen9.SUBNORMAL_SHA256)))
