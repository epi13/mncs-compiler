"""Continue the isolated provider-stack build through a working range constructor."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

import bootstrap_gen9
import bootstrap_sources
import build_full_image as image
import gen9


def verify(path, expected):
    if gen9.digest(path.read_bytes()) != expected:
        raise ValueError(f"unexpected digest for {path.name}")


def check_sources(std, vm_sources, ranges):
    # Pin the complete ordered closures before invoking the self-built compiler.
    project = image.project_closure(std, vm_sources)
    bootstrap_sources.pin(project, ranges["project"]["closure"], "range project")
    emitter = image.emitter_closure(std, vm_sources)
    for name in ("default", "proven"):
        bootstrap_sources.pin(emitter, ranges[name]["closure"], name)
    # FILES was qualified with the earlier compiler bootstrap library.
    sources = image.closure(gen9.ROOT / "bootstrap/stdlib", True)
    expected = [row[:] for row in ranges["project"]["closure"][:len(sources)]]
    for i in (1, 2):
        expected[i][1] = json.loads(gen9.PROVIDER_STACK.read_bytes())["stages"][1]["closure"][i][1]
    bootstrap_sources.pin(sources, expected, "source adapter")
    for name, expected in ranges["inputs"].items():
        verify(gen9.ROOT / name, expected)


def stage_library(std, modules):
    shutil.copytree(gen9.ROOT / "bootstrap/stdlib", std)
    for name in ("application.mncs", "hex.mncs"):
        shutil.copyfile(modules / "std" / name, std / name)
    files = [(name, (std / name).read_bytes()) for name in ("utf8_scalar.mncs", "text_utf8.mncs")]
    for name, data in bootstrap_sources.apply_delta(files, (modules / "utf8.patch").read_bytes()):
        (std / name).write_bytes(data)


def stage_helpers(source, target):
    # Check the copies before executing any tool. Never run scripts from a
    # previously created work directory or import its unlisted executables.
    target.mkdir(parents=True)
    for name in bootstrap_gen9.SOURCE_PARENTS:
        helper = name + ".elf"
        proof = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
        shutil.copyfile(source / helper, target / helper)
        verify(target / helper, proof["elf_sha256"])
        (target / helper).chmod(0o500)


def build(vm, work):
    evidence = gen9.ROOT / "evidence/gen10-native"
    cold = (evidence / "cold-provider-stack.json").read_bytes()
    ranges = json.loads((evidence / "constructor-operands.json").read_bytes())
    files = json.loads((evidence / "four-writers.json").read_bytes())
    proof = work / "full/proof.json"
    if proof.read_bytes() != cold:
        raise ValueError("cold provider receipt drift")
    compiler = work / "full/self/stage3.elf"
    verify(vm, json.loads(cold)["vm_sha256"])
    verify(compiler, gen9.PROVIDER_STACK_SHA256)
    out = work / "ranges"
    out.mkdir()
    std = out / "std"
    modules = gen9.ROOT / "bootstrap/ranges"
    stage_library(std, modules)
    check_sources(std, modules, ranges)
    stage_helpers(work / "fresh/.build/gen9", gen9.ROOT / ".build/gen9")
    # Rebuild every helper before constructing any application artifact.
    transport = out / "transport"
    bootstrap_gen9.renew_transport(compiler, vm, gen9.ROOT / "bootstrap/stdlib",
                                  transport, source_transport=True)
    if (transport / "proof.json").read_bytes() != (evidence / "provider-transport.json").read_bytes():
        raise ValueError("provider transport receipt drift")
    python = [sys.executable, "-B", "-s"]

    def stage(name, *options):
        target = out / name
        library = gen9.ROOT / "bootstrap/stdlib" if name == "source" else std
        cmd = [*python, "tools/build_full_image.py", "--compiler", compiler, "--vm", vm,
               "--transport", transport, "--stdlib", library, "--raw", "--output", target, *options]
        row = json.loads(subprocess.check_output(cmd))
        if name == "source":
            if row["artifact"] != files["source_builder"] or row["parent"] != files["producer_sha256"]:
                raise ValueError("source adapter identity drift")
            verify(out / "full.c", files["translation_unit_sha256"])
        elif row != ranges[name]:
            raise ValueError(f"{name} build drift")
        verify(target, row["sha256"])
        print(name, row["artifact"], flush=True)

    stage("project", "--native-project", modules, "--prove-ranges", "--export-c", out / "project.c")
    verify(out / "project.c", ranges["project"]["translation_unit"])
    constructor = out / "constructor"
    subprocess.run(["bash", "tools/native_image/link_standalone.sh", out, constructor], check=True)
    verify(constructor, ranges["constructor"])
    stage("default", "--native-emitter", modules)
    stage("proven", "--native-emitter", modules, "--prove-ranges")
    stage("source", "--sources", "--cc", "clang", "--export-c", out / "full.c")
    adapter = out / "files"
    subprocess.run(["clang", "-std=c11", "-O1", "-DMNCS_PROFILE_DISPATCH", "-I", out,
                    "tools/source_files.c", "-o", adapter, "-lm"], check=True)
    verify(adapter, files["files_sha256"])
    log = out / "qualification.log"
    with log.open("xb") as stream:
        subprocess.run([*python, "tools/native_image/check_ranges.py", adapter, out / "default",
                        out / "proven", "--constructor", constructor], check=True, stdout=stream)
    verify(log, ranges["qualification"])
    print("verified", ranges["qualification"], flush=True)


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve(strict=True), Path(sys.argv[2]).resolve(strict=True))
