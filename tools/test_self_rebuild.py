"""Negative controls for the Gen-10 fixed point. No installed compiler required."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import gen9
import bootstrap_gen10
import bootstrap_sources
import rebuild_decimal as driver


def historical_buffered_builder(data):
    """Recover the pinned pre-streaming builder for historical receipt checks."""
    with tempfile.TemporaryDirectory() as tmp:
        builder = Path(tmp) / "tools/build_full_image.py"
        builder.parent.mkdir()
        builder.write_bytes(data)
        subprocess.run(["git", "apply", "--unidiff-zero",
                        gen9.CHECKOUT.with_name("stream-export-parent.patch")], cwd=tmp, check=True)
        data = builder.read_bytes()
    streaming = (b'        with artifact.open("xb") as stream:\n'
                 b'            gen9.write_artifact(product, stream.write, sort_keys=True)')
    if data.count(streaming) != 1:
        raise ValueError("expected exactly one streaming image writer")
    return data.replace(streaming, b"        artifact.write_bytes(gen9.artifact_bytes(product, sort_keys=True))")


class ColdConstruction(unittest.TestCase):
    def test_compact_image_wire(self):
        import build_full_image as image
        import native_vm_artifact as artifact

        for extra in ({}, {"valid": True}):
            name = dict(bytes=[195, 169, 0, 255], len=2, **extra)
            wire = json.dumps(dict(disc=3, payload=name))
            result = json.loads(wire, object_hook=image.decode_image_record)
            self.assertEqual(result["$v"], 3)
            self.assertEqual(result["$p"]["bytes"], bytes(name["bytes"]))
            if extra:
                self.assertEqual(artifact._semantic_id_str(result["$p"]), "é")
        def cons(head, tail=None):
            return dict(disc=1, payload=dict(head=head, tail=tail))

        chunks = cons(dict(bytes=[195, 0], len=1), cons(dict(bytes=[169, 0], len=1)))
        entry = dict(key=dict(valid=True, bytes=[65, 0], len=1), chunks=chunks, full_len=2)
        wire = json.dumps(dict(long_identities=cons(entry)))
        for hook in (gen9.decode, image.decode_image_record):
            record = json.loads(wire, object_hook=hook)
            self.assertEqual(artifact._decode_long_identity_map(record), {"A": "é"})

        other = dict(bytes=[1], len=1, tag=4)
        self.assertEqual(image.decode_image_record(other.copy()), other)
        for invalid in (-1, 256):
            with self.assertRaises(ValueError):
                image.decode_image_record(dict(bytes=[invalid], len=1))

    def test_image_parameter_order(self):
        import build_full_image as image
        from parameter_transport import filtered, flist

        node = {"disc": 0}
        for number in reversed(range(5)):
            item = dict(bytes=[number, 0], len=1)
            node = dict(disc=1, payload=dict(head=item, tail=node))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "wire"
            path.write_text(json.dumps(dict(value=node)))
            packed = gen9.read_wire(path, decode_record=image.decode_image_record)
        selected = filtered(packed, [False, True, False, False, True])
        self.assertEqual([v["bytes"] for v in flist(selected)], [bytes([1, 0]), bytes([4, 0])])
        self.assertEqual(len(flist(packed)), 5)
        with self.assertRaises(ValueError):
            filtered(packed, [True])

    def test_stream_product_export(self):
        import build_full_image as image
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "input"
            for size in (0, 131071, 131072, 131073, 1048593):
                data = (bytes(range(256)) * (size // 256 + 1))[:size]
                source.write_bytes(data)
                output = Path(tmp) / str(size)
                with patch.object(Path, "read_bytes", side_effect=AssertionError):
                    self.assertEqual(image.transfer_digest(source), gen9.digest(data))
                    self.assertEqual(image.transfer_digest(source, output), gen9.digest(data))
                    source.write_bytes(b"replacement")
                    with self.assertRaises(FileExistsError):
                        image.transfer_digest(source, output)
                self.assertEqual(output.read_bytes(), data)

    def test_block_local_fields_and_stream_compatibility(self):
        import build_full_image as image

        evidence = gen9.SUBNORMAL.parent
        prior = json.loads((evidence / "rotating-writers.json").read_bytes())
        replay = json.loads((evidence / "block-fields.json").read_bytes())
        for path, digest in replay["inputs"].items():
            data = (gen9.ROOT / path).read_bytes()
            if path == "tools/build_full_image.py":
                data = historical_buffered_builder(data)
            self.assertEqual(gen9.digest(data), digest, path)
        std = gen9.ROOT / "bootstrap/stdlib"
        parent = dict(image.closure(std, True))
        current = image.source_adapter_closure(std)
        self.assertEqual([k for k, v in current if parent[k] != v], ["12_full_image.mncs"])
        bootstrap_sources.pin(current, replay["builder"]["closure"], "block fields")
        paged = json.loads((evidence / "paged-source-image.json").read_bytes())
        bootstrap_sources.pin(current, paged["closure"], "paged source image")
        self.assertEqual(paged["parent"], gen9.PAGED_SHA256)
        self.assertEqual(paged["target"], image.SOURCE_TARGET)
        self.assertIs(paged["raw"], True)
        self.assertEqual(paged["sha256"], "92d6bfb29e3a3cf99253d543ed9bfca0b23c9d8c506ddad0ce3e10ca91602935")
        self.assertEqual(replay["builder"]["parent"], gen9.PROVIDER_STACK_SHA256)
        expected = json.loads((evidence / "constructor-operands.json").read_bytes())
        self.assertEqual(replay["qualification"], expected["qualification"])
        for key in ("vm_revision", "cli_sha256", "process_module_sha256"):
            self.assertEqual(replay[key], prior[key])
        paged = json.loads((evidence / "four-writers.json").read_bytes())["paged"]
        self.assertEqual(replay["paged"], paged)
        cases = replay["stream"]
        self.assertEqual(set(cases), set(prior["stream"]) | {"dynamic", "fifth", "distinct"})
        for name, case in prior["stream"].items():
            for key in ("vm_result", "provider_events", "payload_sha256"):
                self.assertEqual(cases[name][key], case[key], name)
        for name, count, result in (
            ("dynamic", 107, [0, 22, 1723]),
            ("distinct", 117, [0, 22, 1723]),
            ("fifth", 126, [0, 20, 4608]),
        ):
            self.assertEqual(cases[name]["instructions"], count)
            self.assertEqual(cases[name]["vm_result"], result)
            self.assertEqual(cases[name]["provider_events"], result[1])

    def test_rotating_writer_receipt(self):
        evidence = gen9.SUBNORMAL.parent
        prior = json.loads((evidence / "four-writers.json").read_bytes())
        replay = json.loads((evidence / "rotating-writers.json").read_bytes())
        for key in ("vm_revision", "files_sha256", "cli_sha256", "process_module_sha256"):
            self.assertEqual(replay[key], prior[key])
        sources = [(Path(path).name, (gen9.ROOT / path).read_bytes()) for path in replay["inputs"]]
        restored = dict(bootstrap_sources.apply_delta(sources, (evidence / "rotating-parent.patch").read_bytes()))
        for path, pin in replay["inputs"].items():
            self.assertEqual(gen9.digest(restored[Path(path).name]), pin)
        cases = replay["stream"]
        self.assertEqual(set(cases), set(prior["stream"]) | {"stale", "rotate"})
        for name, case in prior["stream"].items():
            for key in ("vm_result", "provider_events", "payload_sha256"):
                self.assertEqual(cases[name][key], case[key])
        for name, outcome, dispatched, count in (
            ("rotate", [0, 22, 1723], 22, 127), ("stale", [7, 21], 20, 116)
        ):
            self.assertEqual(cases[name]["vm_result"], outcome)
            self.assertEqual(cases[name]["provider_events"], dispatched)
            self.assertEqual(cases[name]["instructions"], count)
        self.assertNotEqual(cases["rotate"]["payload_sha256"], cases["stale"]["payload_sha256"])

    def test_cold_range_refuses_changed_renewal_receipt(self):
        import build_cold_ranges as cold

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            proof = work / "full/proof.json"
            proof.parent.mkdir()
            proof.write_bytes(gen9.SUBNORMAL.with_name("cold-provider-stack.json").read_bytes())

            def stale(compiler, vm, std, transport, *, source_transport):
                self.assertTrue(source_transport)
                transport.mkdir()
                (transport / "proof.json").write_bytes(b"{}")

            with patch.object(cold, "verify"), patch.object(cold, "stage_helpers"), patch.object(
                cold.bootstrap_gen9, "renew_transport", side_effect=stale
            ), patch.object(subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "provider transport receipt drift"):
                    cold.build(work / "vm", work)
                run.assert_not_called()

    def test_divmod_transport_lineage(self):
        import bootstrap_gen9 as seed

        data = gen9.DIVMOD.with_name("divmod-transport.json").read_bytes()
        self.assertEqual(gen9.digest(data), "4fdd1fd4a9452136017d66e68a16fa5ede77663c0091d2a6abf7caaef2e3bfe9")
        rows = json.loads(data)
        self.assertEqual(list(rows), list(gen9.TRANSPORT_TOOLS))
        prior = json.loads(gen9.DIVMOD.with_name("transport-renewal.json").read_bytes())
        for name, row in rows.items():
            with self.subTest(name=name):
                self.assertEqual(row["compiler_sha256"], gen9.DIVMOD_SHA256)
                for key in ("artifact_id", "sha256"):
                    self.assertNotEqual(row[key], prior[name][key])
                for key in ("target", "closure", "c_sha256", "elf_sha256"):
                    self.assertEqual(row[key], prior[name][key])
                sources = seed.tool_sources(row, gen9.ROOT / "bootstrap/stdlib")
                self.assertEqual([[k, gen9.digest(v)] for k, v in sources], row["closure"])

    def test_provider_transport_lineage(self):
        import bootstrap_gen9 as seed

        evidence = gen9.SUBNORMAL.parent
        data = (evidence / "provider-transport.json").read_bytes()
        self.assertEqual(gen9.digest(data), "3b51e4d688732fe81186cbebb9b98d765b2a5c2fc74fc8cdf8a10ac1d16c7fcf")
        renewal = json.loads(data)
        prior = json.loads((evidence / "transport-renewal.json").read_bytes())
        self.assertEqual(list(renewal), list(gen9.TRANSPORT_TOOLS))
        for name, row in renewal.items():
            with self.subTest(name=name):
                self.assertEqual(row["compiler_sha256"], gen9.PROVIDER_STACK_SHA256)
                for key in ("artifact_id", "sha256"):
                    self.assertNotEqual(row[key], prior[name][key])
                for key in ("closure", "target", "c_sha256", "elf_sha256"):
                    self.assertEqual(row[key], prior[name][key])
                sources = seed.tool_sources(row, gen9.ROOT / "bootstrap/stdlib")
                self.assertEqual([[k, gen9.digest(v)] for k, v in sources], row["closure"])

    def test_cold_range_inherits_only_source_parents(self):
        import bootstrap_gen9 as seed
        import build_cold_ranges as cold

        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            target = source / "copy"
            for name in seed.SOURCE_PARENTS:
                (source / (name + ".elf")).write_bytes(name.encode())
            (source / "specialization.elf").write_bytes(b"must not be inherited")
            with patch.object(cold, "verify") as verify:
                cold.stage_helpers(source, target)
            self.assertEqual(verify.call_count, 11)
            self.assertEqual({p.stem for p in target.iterdir()}, set(seed.SOURCE_PARENTS))
            for name in seed.SOURCE_PARENTS:
                path = target / (name + ".elf")
                self.assertEqual(path.read_bytes(), name.encode())
                proof = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
                verify.assert_any_call(path, proof["elf_sha256"])

    def test_private_archive_dependencies_and_cleanup(self):
        import bootstrap_gen9 as bootstrap

        destinations = {}

        def emit(destination, name, proof, entry, stem, limit):
            destinations[name] = destination
            if name == "artifact_compact":
                bootstrap.run_tool("artifact_decode", b"request")
            destination.write_bytes(b"private")

        with patch.object(bootstrap, "emit_seed", side_effect=emit), patch.object(
            bootstrap.subprocess, "check_output", return_value=b'{"value": []}'
        ):
            with self.assertRaisesRegex(RuntimeError, "failed consumer"):
                with bootstrap.archive_parents(("artifact_compact",)) as directory:
                    self.assertIsNone(bootstrap._archive_root.get())
                    self.assertEqual(set(destinations), {"artifact_decode", "artifact_compact"})
                    for name, path in destinations.items():
                        self.assertEqual(path, directory / (name + ".elf"))
                        self.assertTrue(path.is_file())
                    raise RuntimeError("failed consumer")
            self.assertFalse(directory.exists())

    def test_private_archives_never_override_active_transport(self):
        import bootstrap_gen9 as bootstrap

        token = bootstrap._renewed.set({})
        try:
            with self.assertRaisesRegex(ValueError, "active transport"):
                with bootstrap.archive_parents(("artifact_compact",)):
                    self.fail("nested archive fallback")
        finally:
            bootstrap._renewed.reset(token)

        with patch.object(bootstrap, "emit_seed", side_effect=ValueError("seed digest mismatch")) as emit:
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                with bootstrap.archive_parents(("artifact_compact",)):
                    self.fail("bad archive accepted")
            self.assertFalse(emit.call_args.args[0].parent.exists())
            self.assertIsNone(bootstrap._archive_root.get())
            for invalid in ((), ("unknown",)):
                with self.assertRaisesRegex(ValueError, "invalid archive helper"):
                    with bootstrap.archive_parents(invalid):
                        self.fail("invalid helper selection")

    def test_private_image_transport_arguments(self):
        import io
        import build_full_image as image

        argv = ["build_full_image.py", "--compiler", "seed", "--stdlib", "std",
                "--output", "out", "--source-parents", "parents"]
        for options, message in (
            (["--transport", "helpers"], "not allowed with argument"),
            (["--archive-parents"], "not allowed with argument"),
            (["--check-project", "--native-project", "vm"], "--source-parents requires --vm"),
        ):
            with patch("sys.argv", argv + options), patch("sys.stderr", new_callable=io.StringIO) as err:
                with self.assertRaises(SystemExit) as failure:
                    image.main()
                self.assertEqual(failure.exception.code, 2)
                self.assertIn(message, err.getvalue())

    def test_private_image_renewal_rejects_incomplete_parents(self):
        import argparse
        import bootstrap_gen9 as seed
        import build_full_image as image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            args = argparse.Namespace(compiler=root / "producer", vm=root / "vm", source_parents=root, archive_parents=False)
            args.compiler.write_bytes(b"producer")
            args.vm.write_bytes(b"vm")
            with patch.object(gen9, "PAGED_SHA256", gen9.digest(b"producer")), patch.object(
                gen9, "check_paged_lineage"
            ), patch.object(seed, "emit_seed", side_effect=AssertionError("archive fallback")):
                with self.assertRaisesRegex(ValueError, "expected pinned VM"):
                    with image.image_transport(args):
                        self.fail("unverified VM accepted")
                receipt = root / "paged.json"
                receipt.write_text(json.dumps({"vm_sha256": gen9.digest(b"vm")}))
                with patch.object(gen9, "PAGED", receipt):
                    for stale in (False, True):
                        if stale:
                            (root / (seed.SOURCE_PARENTS[0] + ".elf")).write_bytes(b"stale")
                        with self.assertRaisesRegex(ValueError, "missing or stale source transport parent"):
                            with image.image_transport(args):
                                self.fail("incomplete transport accepted")
                    with self.assertRaisesRegex(ValueError, "explicit parents require"):
                        seed.renew_transport(args.compiler, args.vm, root, root / "out", parent_directory=root)
            self.assertIsNone(seed._renewed.get())

    def test_private_image_renewal_is_scoped(self):
        import argparse
        import bootstrap_gen9 as seed
        import build_full_image as image

        args = argparse.Namespace(compiler=Path("producer"), vm=Path("vm"), source_parents=Path("parents"), archive_parents=False)
        with patch.object(seed, "renew_transport") as renew, patch.object(
            seed, "_SourceTransport", return_value={"private": True}
        ) as closed:
            with self.assertRaisesRegex(RuntimeError, "failed build"):
                with image.image_transport(args):
                    directory = renew.call_args.args[3]
                    self.assertTrue(directory.parent.is_dir())
                    renew.assert_called_once_with(args.compiler, args.vm, image.ROOT / "bootstrap/stdlib",
                                                   directory, source_transport=True, parent_directory=args.source_parents)
                    closed.assert_called_once_with(directory.resolve(), gen9.TRANSPORT_TOOLS)
                    self.assertIs(seed._renewed.get(), closed.return_value)
                    raise RuntimeError("failed build")
            self.assertIsNone(seed._renewed.get())
            self.assertFalse(directory.parent.exists())

    def test_full_image_requires_selected_transport_before_compilation(self):
        import build_full_image as image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            compiler = root / "compiler"
            compiler.write_bytes(b"test producer")
            output = root / "unused"
            argv = ["build_full_image.py", "--compiler", str(compiler), "--stdlib",
                    str(gen9.ROOT / "bootstrap/stdlib"), "--output", str(output),
                    "--vm", str(root / "vm"), "--transport", str(root)]
            with patch("sys.argv", argv), patch.object(
                gen9, "PROVIDER_STACK_SHA256", gen9.digest(compiler.read_bytes())
            ), patch.object(gen9, "check_provider_stack_lineage") as lineage, patch.object(
                image, "build"
            ) as build:
                with self.assertRaisesRegex(ValueError, "missing or stale source transport parent"):
                    image.main()
                lineage.assert_called_once()
                build.assert_not_called()
            self.assertFalse(output.exists())

    def test_cold_range_handoff_and_outputs(self):
        import bootstrap_gen9 as seed

        evidence = gen9.SUBNORMAL.parent
        receipt = json.loads((evidence / "cold-ranges.json").read_bytes())
        self.assertEqual(receipt["schema"], "mncs.compiler.cold-ranges.v1")
        handoff = {
            "full/proof.json": gen9.digest((evidence / "cold-provider-stack.json").read_bytes()),
            "full/self/stage3.elf": gen9.PROVIDER_STACK_SHA256,
        }
        # The recorded cold handoff includes the original decoder.
        for name in ("artifact_decode", "artifact_digest", "artifact_schema", "artifact_layout", "artifact_type", "artifact_instruction") + seed.SOURCE_PARENTS + seed.SOURCE_EMITTERS + ("c11_cycles", "specialization"):
            proof = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
            handoff[f"fresh/.build/gen9/{name}.elf"] = proof["elf_sha256"]
        self.assertEqual(receipt["handoff"], handoff)
        ranges = json.loads((evidence / "constructor-operands.json").read_bytes())
        files = json.loads((evidence / "four-writers.json").read_bytes())
        self.assertEqual(receipt["outputs"], {
            **{name: ranges[name]["sha256"] for name in ("project", "default", "proven")},
            "project.c": ranges["project"]["translation_unit"],
            "constructor": ranges["constructor"],
            "files": files["files_sha256"],
            "full.c": files["translation_unit_sha256"],
            "qualification.log": ranges["qualification"],
        })

    def test_provider_stack_lineage_and_memory(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_provider_stack_lineage(producer)
        proof = json.loads(gen9.PROVIDER_STACK.read_bytes())
        parent = json.loads(gen9.SUBNORMAL.read_bytes())["stages"][1]
        first, second, third = proof["stages"]
        self.assertEqual(second, third)
        self.assertEqual(first["compiler_sha256"], parent["elf_sha256"])
        sources = bootstrap_gen10.inputs()[3]
        child = driver.provider_stack_sources(sources)
        bootstrap_sources.pin(child, first["closure"], "provider stack")
        self.assertEqual([label for label, raw in child if raw != dict(sources)[label]],
                         ["08_project.mncs"])
        with self.assertRaisesRegex(ValueError, "parent source drift"):
            driver.provider_stack_sources(child)
        report = json.loads(gen9.PROVIDER_STACK.with_name("provider-stack-memory.json").read_bytes())
        self.assertEqual(report["parent"], parent["elf_sha256"])
        self.assertEqual(report["child"], third["elf_sha256"])
        self.assertEqual(report["compiler"]["closure"], parent["closure"])
        previous = json.loads(gen9.SUBNORMAL.with_name("row-index-memory.json").read_bytes())
        self.assertEqual(report["project"]["closure"], previous["project_closure"])
        self.assertEqual(report["project"]["output_sha256"], previous["project"]["output_sha256"])
        for mode, instructions in (("compiler", 86168), ("project", 95596)):
            row = report[mode]
            self.assertEqual((row["error"], row["instructions"]), (0, instructions))
            self.assertTrue(0 < row["child_peak_kib"] < row["parent_peak_kib"])
        for case in ("ok", "cycle", "missing"):
            small, full = (report["cases"][f"{n}-{case}"] for n in (3, 64))
            self.assertEqual(small["output_sha256"], full["output_sha256"])
            self.assertNotEqual(small["input_sha256"], full["input_sha256"])
            for row in (small, full):
                self.assertEqual((row["error"], row["instructions"]),
                                 (0, 7) if case == "ok" else (1, 0))

    def test_provider_stack_rejects_drift(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        proof = json.loads(gen9.PROVIDER_STACK.read_bytes())
        proof["stages"][2]["artifact_id"] = "changed"
        raw = json.dumps(proof).encode()
        with patch.object(gen9, "PROVIDER_STACK") as receipt, patch.object(
                gen9, "PROVIDER_STACK_RECEIPT_SHA256", gen9.digest(raw)):
            receipt.read_bytes.return_value = raw
            with self.assertRaisesRegex(ValueError, "successors"):
                gen9.check_provider_stack_lineage(producer)
        with patch.object(gen9, "PROVIDER_STACK_SEED", gen9.SUBNORMAL), self.assertRaisesRegex(
                ValueError, "unrecognized Gen 10 provider stack"):
            gen9.build([], "", gen9.SUBNORMAL, None, None)

    def test_recovery_needs_no_external_commands(self):
        with patch.object(subprocess, "run", side_effect=AssertionError("external command")):
            self.test_historical_sources_without_repository_history()
            current = bootstrap_gen10.inputs()[3]
            child = driver.binary32_sources(current)
            self.assertEqual(len(child), 15)

    def test_exact_delta_ranges_and_bytes(self):
        sources = [("a", b"one\ntwo\n"), ("b", b"\xff\n")]
        header = b"--- a/a\n+++ b/a\n"
        patch_bytes = header + b"@@ -0,0 +1 @@\n+zero\n@@ -2 +2,0 @@\n-two\n"
        self.assertEqual(bootstrap_sources.apply_delta(sources, patch_bytes),
                         [("a", b"zero\none\n"), sources[1]])
        for bad in (patch_bytes.replace(b"b/a", b"b/b"),
                    patch_bytes.replace(b"+2,0", b"+3,0"),
                    patch_bytes.replace(b"-two", b"-one"),
                    patch_bytes.replace(b"-2 ", b"-2,2 "),
                    patch_bytes.replace(b"-2 ", b"-0 "),
                    patch_bytes + patch_bytes,
                    header + b"@@ -1 +1 @@\n one\n@@ -1 +1 @@\n one\n"):
            with self.subTest(delta=bad), self.assertRaises(ValueError):
                bootstrap_sources.apply_delta(sources, bad)

    def test_cold_receipts(self):
        vm, old, parent, current, expected = bootstrap_gen10.inputs()
        proof = json.loads(gen9.SUBNORMAL.with_name("cold-construction.json").read_bytes())
        self.assertEqual(proof["schema"], "mncs.compiler.cold-construction/1")
        self.assertEqual(proof["vm_sha256"], vm)
        self.assertEqual(proof["patch_sha256"], bootstrap_sources.PATCHES["divmod"])
        first, middle, last = proof["stages"]
        self.assertEqual(first, parent)
        self.assertEqual(last, expected)
        self.assertEqual(middle, bootstrap_gen10.bridge(parent, expected))
        self.assertEqual(len(old), len(current))

    def test_cold_paged_index_chain(self):
        vm, old, parent, current, stages = bootstrap_gen10.paged_inputs()
        proof = json.loads(gen9.PAGED.with_name("cold-paged-index.json").read_bytes())
        self.assertEqual(proof, dict(schema="mncs.compiler.cold-paged-index/1",
            vm_sha256=vm, patch_sha256=bootstrap_sources.PATCHES["divmod"],
            stages=[parent, *stages]))
        self.assertEqual([k for k, data in current if dict(old)[k] != data],
                         ["05_decl.mncs", "07_ssa.mncs"])
        bridge, rebuilt = stages
        self.assertEqual(bridge["compiler_sha256"], parent["elf_sha256"])
        self.assertEqual(rebuilt["compiler_sha256"], gen9.PAGED_SHA256)
        self.assertNotEqual(bridge["artifact_id"], rebuilt["artifact_id"])
        for key in ("elf_sha256", "c_sha256"):
            self.assertEqual(bridge[key], rebuilt[key])

    def test_cold_paged_index_refuses_drift_before_materialization(self):
        with tempfile.TemporaryDirectory() as tmp:
            vm, work = Path(tmp) / "vm", Path(tmp) / "out"
            vm.write_bytes(b"wrong VM")
            with self.assertRaisesRegex(ValueError, "expected pinned VM"):
                bootstrap_gen10.build_paged(vm, work)
            with patch.object(driver, "indexed_sources", side_effect=lambda files: files):
                with self.assertRaisesRegex(ValueError, "paged-index"):
                    bootstrap_gen10.build_paged(vm, work)
            self.assertFalse(work.exists())

    def test_cold_range_source_closures(self):
        import build_cold_ranges as cold

        modules = gen9.ROOT / "bootstrap/ranges"
        evidence = gen9.ROOT / "evidence/gen10-native"
        ranges = json.loads((evidence / "constructor-operands.json").read_bytes())
        files = json.loads((evidence / "four-writers.json").read_bytes())
        self.assertEqual(files["producer_sha256"], gen9.PROVIDER_STACK_SHA256)
        with tempfile.TemporaryDirectory() as tmp:
            std = Path(tmp) / "std"
            cold.stage_library(std, modules)
            cold.check_sources(std, modules, ranges)
            for name in ("hex.mncs", "application.mncs", "utf8_scalar.mncs", "text_utf8.mncs"):
                with self.subTest(name=name):
                    path = std / name
                    data = path.read_bytes()
                    path.write_bytes(data + b"\n")
                    with self.assertRaisesRegex(ValueError, "range project source drift"):
                        cold.check_sources(std, modules, ranges)
                    path.write_bytes(data)
            ranges["proven"]["closure"].reverse()
            with self.assertRaisesRegex(ValueError, "proven source drift"):
                cold.check_sources(std, modules, ranges)

    def test_cold_range_helper_drift_before_execution(self):
        import bootstrap_gen9
        import build_cold_ranges as cold

        with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess, "run") as run:
            root = Path(tmp)
            name = bootstrap_gen9.SOURCE_PARENTS[0] + ".elf"
            (root / name).write_bytes(b"wrong helper")
            with self.assertRaisesRegex(ValueError, "unexpected digest"):
                cold.stage_helpers(root, root / "staged")
            self.assertFalse((root / "staged" / name).stat().st_mode & 0o111)
            with self.assertRaises(FileNotFoundError):
                cold.stage_helpers(root / "missing", root / "absent")
            run.assert_not_called()

    def test_cold_range_receipt_and_vm_drift(self):
        import build_cold_ranges as cold

        with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess, "run") as run:
            work = Path(tmp)
            proof = work / "full/proof.json"
            proof.parent.mkdir()
            proof.write_bytes(b"{}")
            vm = work / "vm"
            vm.write_bytes(b"wrong VM")
            with self.assertRaisesRegex(ValueError, "provider receipt drift"):
                cold.build(vm, work)
            proof.write_bytes(gen9.SUBNORMAL.with_name("cold-provider-stack.json").read_bytes())
            with self.assertRaisesRegex(ValueError, "unexpected digest for vm"):
                cold.build(vm, work)
            self.assertFalse((work / "ranges").exists())
            run.assert_not_called()

    def test_cold_provider_stack_receipt(self):
        vm, old, parent, sources, expected = bootstrap_gen10.inputs(provider_stack=True)
        report = json.loads(gen9.PROVIDER_STACK.with_name("cold-provider-stack.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.cold-construction/1")
        self.assertEqual(report["vm_sha256"], vm)
        self.assertEqual(report["patch_sha256"], bootstrap_sources.PATCHES["divmod"])
        self.assertEqual(report["provider_stack_patch_sha256"], bootstrap_sources.PATCHES["provider-stack"])
        first, middle, last = report["stages"]
        self.assertEqual(first, parent)
        self.assertEqual(middle, bootstrap_gen10.bridge(parent, expected))
        self.assertEqual(last, expected)
        self.assertNotEqual(middle["artifact_id"], last["artifact_id"])
        self.assertEqual(middle["compiler_sha256"], gen9.DIVMOD_SHA256)
        self.assertEqual(last["compiler_sha256"], gen9.PROVIDER_STACK_SHA256)
        self.assertEqual(len(old), len(sources))

    def test_cold_provider_stack_rejects_prior_bridge(self):
        _, _, parent, _, expected = bootstrap_gen10.inputs(provider_stack=True)
        prior = bootstrap_gen10.bridge(parent, bootstrap_gen10.inputs()[4])
        with tempfile.TemporaryDirectory() as tmp, patch.object(gen9, "build", return_value=prior), \
                patch.object(driver, "emit") as emit:
            folder = Path(tmp) / "provider-stack"
            with self.assertRaisesRegex(ValueError, "artifact_id"):
                bootstrap_gen10.stage(folder, None, None, [], bootstrap_gen10.bridge(parent, expected))
            emit.assert_not_called()
            self.assertFalse((folder / "receipt.json").exists())

    def test_cold_stage_rejects_changed_product(self):
        _, _, parent, _, expected = bootstrap_gen10.inputs()
        wrong = dict(expected, artifact_id=parent["artifact_id"])
        with tempfile.TemporaryDirectory() as tmp, patch.object(gen9, "build", return_value=wrong), \
                patch.object(driver, "emit", return_value={}):
            folder = Path(tmp) / "self"
            with self.assertRaisesRegex(ValueError, "artifact_id"):
                bootstrap_gen10.stage(folder, None, None, [], expected)
            self.assertFalse((folder / "receipt.json").exists())

    def test_wrong_vm_leaves_no_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "out"
            with self.assertRaisesRegex(ValueError, "pinned VM"):
                bootstrap_gen10.build(gen9.GEN10, work)
            self.assertFalse(work.exists())

    def test_historical_sources_without_repository_history(self):
        std = gen9.ROOT / "bootstrap/stdlib"
        for path in (gen9.RECEIPT, gen9.GEN10):
            proof = json.loads(path.read_bytes())
            sources = bootstrap_sources.historical(proof, std, gen10=path == gen9.GEN10)
            self.assertEqual(len(sources), 15)
            self.assertEqual([(k, gen9.digest(v)) for k, v in sources],
                             [(r["source_id"], r["sha256"]) for r in proof["sources"]])
        for path in (gen9.DECIMAL, gen9.INTEGER, gen9.DIVMOD, gen9.PAGED):
            sources = driver.sources_for(proof, std, integer=path == gen9.INTEGER,
                                         divmod=path in (gen9.DIVMOD, gen9.PAGED))
            if path == gen9.PAGED:
                sources = driver.indexed_sources(sources)
            bootstrap_sources.pin(sources, json.loads(path.read_bytes())["stages"][0]["closure"], path.name)
        checkout = bootstrap_sources.checkout(std)
        rows = driver.row_index_sources(checkout)
        bootstrap_sources.pin(rows, json.loads(gen9.ROW_INDEX.read_bytes())["stages"][0]["closure"], "rows")
        bootstrap_sources.pin(driver.subnormal_sources(rows),
                              json.loads(gen9.SUBNORMAL.read_bytes())["stages"][0]["closure"], "subnormal")

    def test_invalid_reconstruction_inputs(self):
        with self.assertRaisesRegex(ValueError, "source label"):
            bootstrap_sources.restore([("../outside", b"")], "divmod", [])
        with patch.object(Path, "read_bytes", return_value=b"changed"):
            with self.assertRaisesRegex(ValueError, "patch drift"):
                bootstrap_sources.restore([], "divmod", [])
            with self.assertRaisesRegex(ValueError, "receipt drift"):
                bootstrap_sources.checkout(None)
        with self.assertRaisesRegex(ValueError, "source drift"):
            bootstrap_sources.pin([("a", b"changed")], [["a", gen9.digest(b"")]], "test")




class SelfRebuild(unittest.TestCase):
    def test_subnormal_self_rebuild_with_local_library(self):
        original = json.loads(gen9.SUBNORMAL.read_bytes())
        replay = json.loads(gen9.SUBNORMAL.with_name("subnormal-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.subnormal-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.digest(gen9.SUBNORMAL.read_bytes()))
        self.assertEqual(replay["vm_sha256"], original["vm_sha256"])
        self.assertEqual(replay["stages"], [original["stages"][1]] * 2)

    def test_local_library_recreates_binary32_constructor_inputs(self):
        import build_binary32

        library = gen9.ROOT / "bootstrap/stdlib"
        proof = json.loads(gen9.SUBNORMAL.read_bytes())
        seed, vm = Mock(), Mock()
        seed.read_bytes.return_value = b"subnormal"
        vm.read_bytes.return_value = b"vm"
        original = gen9.digest

        def digest(data):
            if data == b"subnormal":
                return gen9.SUBNORMAL_SHA256
            if data == b"vm":
                return proof["vm_sha256"]
            return original(data)

        with patch.object(gen9, "digest", side_effect=digest):
            files = build_binary32.closure(seed, vm, library, library)
        baseline = json.loads(gen9.SUBNORMAL.with_name("binary32-chains.json").read_bytes())
        self.assertEqual([[k, original(v)] for k, v in files], baseline["constructor"]["closure"])

    def test_bootstrap_library_covers_all_pinned_inputs(self):
        import bootstrap_gen9 as bootstrap

        library = gen9.ROOT / "bootstrap/stdlib"
        required = {}
        for row in json.loads(gen9.SUBNORMAL.read_bytes())["stages"][1]["closure"][:3]:
            required[row[0][3:]] = row[1]
        for name in gen9.TRANSPORT_TOOLS:
            proof = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
            sources = bootstrap.tool_sources(proof, library)
            self.assertEqual([[k, gen9.digest(data)] for k, data in sources], proof["closure"])
            for label, digest in proof["closure"]:
                path = label[3:]
                if not (gen9.ROOT / "src/compiler" / path).exists():
                    self.assertEqual(required.setdefault(path, digest), digest)
        self.assertEqual(len(required), 7)
        self.assertEqual(required, {p.name: gen9.digest(p.read_bytes()) for p in library.glob("*.mncs")})

    def test_source_transport_is_closed_and_scoped(self):
        import bootstrap_gen9 as bootstrap

        self.assertEqual(len(set(bootstrap.SOURCE_PARENTS)), 11)
        self.assertNotIn("artifact_type", bootstrap.SOURCE_PARENTS)
        self.assertNotIn("artifact_instruction", bootstrap.SOURCE_PARENTS)
        self.assertNotIn("artifact_layout", bootstrap.SOURCE_PARENTS)
        self.assertNotIn("artifact_schema", bootstrap.SOURCE_PARENTS)
        self.assertNotIn("artifact_digest", bootstrap.SOURCE_PARENTS)
        self.assertNotIn("artifact_decode", bootstrap.SOURCE_PARENTS)
        self.assertEqual(len(set(bootstrap.SOURCE_EMITTERS)), 11)
        self.assertTrue(set(bootstrap.SOURCE_PARENTS).isdisjoint(bootstrap.SOURCE_EMITTERS))
        self.assertTrue(set(bootstrap.SOURCE_PARENTS + bootstrap.SOURCE_EMITTERS) <= set(gen9.TRANSPORT_TOOLS))
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            bootstrap, "emit_seed", side_effect=AssertionError("archive fallback")
        ):
            directory = Path(tmp)
            first = directory / (gen9.TRANSPORT_TOOLS[0] + ".elf")
            with self.assertRaisesRegex(ValueError, "missing or stale"):
                with bootstrap.use_transport(directory):
                    self.fail("empty transport accepted")
            first.write_bytes(b"stale")
            with self.assertRaisesRegex(ValueError, "missing or stale"):
                with bootstrap.use_transport(directory):
                    self.fail("stale transport accepted")
            with patch.object(bootstrap, "TRANSPORT_TOOLS", ("project_input",)):
                path = directory / "project_input.elf"
                path.write_bytes(b"fixture")
                digest = json.loads(gen9.RECEIPT.with_name("project_input.json").read_bytes())["elf_sha256"]
                real = gen9.digest
                with patch.object(bootstrap, "digest", side_effect=lambda b: digest if b == b"fixture" else real(b)):
                    with self.assertRaisesRegex(ValueError, "unbuilt helper"):
                        with bootstrap.use_transport(directory):
                            del bootstrap._renewed.get()["project_input"]
                            bootstrap.run_tool("project_input", b"")
                    self.assertIsNone(bootstrap._renewed.get())
                    with self.assertRaisesRegex(ValueError, "renewed project_input digest mismatch"):
                        with bootstrap.use_transport(directory):
                            path.write_bytes(b"changed")
                            bootstrap.run_tool("project_input", b"")
                    self.assertIsNone(bootstrap._renewed.get())

    def test_artifact_table_wire_round_trip(self):
        import bootstrap_gen9 as bootstrap
        import rebuild_artifact_tables as recovery

        records = {
            "artifact_schema": {bytes.fromhex(k): v for k, v in bootstrap._schema_bootstrap().items()},
            "artifact_layout": {bytes.fromhex(k): list(v.encode("ascii"))
                                for k, v in bootstrap._layout_bootstrap().items()},
        }
        plans = bootstrap._plan_bootstrap()
        records["artifact_type"] = {
            key: dict(data=list(data), source_slot=src, result_slot=dst, copies=count, error=0)
            for key, (data, src, dst, count) in plans["artifact_type"].items()
        }
        records["artifact_instruction"] = {
            key: dict(plan._asdict(), slots=list(plan.slots), error=0)
            for key, plan in plans["artifact_instruction"].items()
        }
        products = recovery.pinned_products(records)
        for name, data in products.items():
            self.assertEqual(data, (gen9.ROOT / "bootstrap" / (name + ".json")).read_bytes())
        records["artifact_instruction"].popitem()
        with self.assertRaisesRegex(ValueError, "recovered catalogue drift"):
            recovery.pinned_products(records)

    def test_table_recovery_rejects_noncanonical_input(self):
        import rebuild_artifact_tables as recovery
        import native_vm_artifact as artifact

        reply = dict.fromkeys(artifact._Plan._fields, 0)
        reply["error"] = 0
        request = artifact._PLAN_REQUEST.pack(1, False, 0, False, 0, False, 0) + bytes(8)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            recovery.plan_row("artifact_instruction", request + b"x", reply)
        with self.assertRaisesRegex(ValueError, "noncanonical"):
            recovery.plan_row("artifact_instruction", request[:8] + bytes([2]) + request[9:], reply)
        with self.assertRaisesRegex(ValueError, "rejected bootstrap"):
            recovery.plan_row("artifact_instruction", request, dict(reply, error=1))
        with tempfile.TemporaryDirectory() as tmp:
            existing = Path(tmp) / "output"
            existing.write_bytes(b"preserve")
            with self.assertRaises(FileExistsError):
                recovery.recover(None, None, None, existing)
            self.assertEqual(existing.read_bytes(), b"preserve")

    def test_bootstrap_plans_are_exact_and_private(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        plans = bootstrap._plan_bootstrap()
        self.assertEqual({k: len(v) for k, v in plans.items()},
                         {"artifact_type": 787, "artifact_instruction": 115})
        renewed = bootstrap._SourceTransport(None, names=())
        request = next(iter(plans["artifact_type"]))

        def probe(*args):
            self.assertEqual(artifact._encoding(request), plans["artifact_type"][request])
            self.assertEqual(artifact._instruction_plan(1).route, 1)
            with self.assertRaisesRegex(ValueError, "unrecognized bootstrap type"):
                artifact._encoding(request + b"\x00")
            artifact._instruction_plan(1, capability=b"x")

        with patch.object(bootstrap, "_prime_emitters", side_effect=probe), patch.object(
            artifact, "_live_encoding", return_value="live"
        ) as encode, patch.object(artifact, "_live_instruction_plan", return_value="live") as plan:
            with self.assertRaisesRegex(ValueError, "unrecognized bootstrap instruction"):
                bootstrap._prime_source(None, None, None, None, renewed)
            self.assertIsNone(artifact._bootstrap_plans.get())
            encode.assert_not_called()
            plan.assert_not_called()
            self.assertEqual(artifact._encoding(request), "live")
            self.assertEqual(artifact._instruction_plan(1), "live")

    def test_bootstrap_plan_disagreement_stops_renewal(self):
        import bootstrap_gen9 as bootstrap

        for name, rows in bootstrap._plan_bootstrap().items():
            with self.subTest(name=name), patch.object(bootstrap, "run_tool", return_value={"error": 1}):
                with self.assertRaisesRegex(ValueError, "rebuilt " + name + " disagrees"):
                    bootstrap._verify_plans({name: rows})

    def test_bootstrap_schema_is_exact_and_scoped(self):
        import bootstrap_gen9 as bootstrap

        pages = bootstrap._schema_bootstrap()
        self.assertEqual(len(pages), 13)
        request = bytes.fromhex(next(iter(pages)))
        renewed = bootstrap._SourceTransport(None, names=())
        token = bootstrap._renewed.set(renewed)
        try:
            def probe(*args):
                for key, expected in pages.items():
                    self.assertEqual(bootstrap.run_tool("artifact_schema", bytes.fromhex(key)), expected)
                with self.assertRaisesRegex(ValueError, "unbuilt helper"):
                    bootstrap.run_tool("artifact_order", request)
                bootstrap.run_tool("artifact_schema", request + b"\x00")

            with patch.object(bootstrap, "_prime_emitters", side_effect=probe), patch.object(
                bootstrap, "emit_seed", side_effect=AssertionError("archive fallback")
            ):
                with self.assertRaisesRegex(ValueError, "unrecognized bootstrap schema"):
                    bootstrap._prime_source(None, None, None, None, renewed)
                self.assertIsNone(renewed.schema_pages)
                with self.assertRaisesRegex(ValueError, "unbuilt helper"):
                    bootstrap.run_tool("artifact_schema", request)
        finally:
            bootstrap._renewed.reset(token)

    def test_bootstrap_layout_is_scoped_and_bypasses_live_cache(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact
        import struct

        pages = bootstrap._layout_bootstrap()
        self.assertEqual(len(pages), 7)
        renewed = bootstrap._SourceTransport(None, names=())

        def probe(*args):
            for key, expected in pages.items():
                request = struct.unpack("<Q??", bytes.fromhex(key))
                self.assertEqual(artifact._artifact_layout(*request), expected.encode("ascii"))
            artifact._artifact_layout(1, True, True)

        with patch.object(bootstrap, "_prime_emitters", side_effect=probe), patch.object(
            bootstrap, "run_tool", return_value=list(b"live")
        ) as run:
            artifact._live_layout.cache_clear()
            try:
                self.assertEqual(artifact._artifact_layout(1, True, True), b"live")
                with self.assertRaisesRegex(ValueError, "unrecognized bootstrap layout"):
                    bootstrap._prime_source(None, None, None, None, renewed)
                self.assertIsNone(artifact._layout_pages.get())
                self.assertEqual(artifact._artifact_layout(1, True, False), b"live")
                self.assertEqual(run.call_count, 2)
            finally:
                artifact._live_layout.cache_clear()

    def test_layout_replay_rejects_disagreement(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        renewed = bootstrap._SourceTransport(None, names=())
        schemas = bootstrap._schema_bootstrap()
        layouts = bootstrap._layout_bootstrap()
        last = list(layouts)[-1]

        def replay(name, request):
            self.assertIsNone(artifact._layout_pages.get())
            if name == "artifact_schema":
                return schemas[request.hex()]
            self.assertEqual(name, "artifact_layout")
            return layouts[request.hex()].encode("ascii") if request.hex() != last else b"changed"

        with patch.object(bootstrap, "_prime_emitters"), patch.object(
            bootstrap, "run_tool", side_effect=replay
        ) as run:
            with self.assertRaisesRegex(ValueError, "rebuilt layout helper disagrees"):
                bootstrap._prime_source(None, None, None, None, renewed)
            self.assertEqual(run.call_count, len(schemas) + len(layouts))

    def test_schema_replay_rejects_disagreement(self):
        import bootstrap_gen9 as bootstrap

        renewed = bootstrap._SourceTransport(None, names=())
        pages = bootstrap._schema_bootstrap()
        last = list(pages)[-1]

        def replay(name, request):
            self.assertEqual(name, "artifact_schema")
            self.assertIsNone(renewed.schema_pages)
            return pages[request.hex()] if request.hex() != last else {"ok": False}

        with patch.object(bootstrap, "_prime_emitters"), patch.object(
            bootstrap, "run_tool", side_effect=replay
        ) as run:
            with self.assertRaisesRegex(ValueError, "disagrees with bootstrap catalogue"):
                bootstrap._prime_source(None, None, None, None, renewed)
            self.assertEqual(run.call_count, len(pages))

    def test_digest_priming_catalogues_and_handoff(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact
        import mncs_c11_backend as c11

        for load in (c11._declaration_bootstrap, c11._registration_bootstrap,
                     c11._body_bootstrap, c11._constant_bootstrap, c11._rule_bootstrap,
                     c11._integer_bootstrap, c11._scalar_bootstrap):
            self.assertTrue(load())

        renewed = {}
        seen = []

        def compile_helper(sources, target, seed, vm, output, **kwargs):
            seen.append((output.stem, type(artifact._digest_sink())))
            if len(seen) > 2:
                self.assertIn("artifact_digest", renewed)
            return {}, {}

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            bootstrap, "tool_sources", return_value=[]
        ), patch.object(gen9, "build", side_effect=compile_helper), patch.object(bootstrap, "render_seed"):
            bootstrap._prime_emitters(None, None, None, Path(tmp), renewed)
        self.assertEqual(seen[:2], [("c11_schedule", artifact._SnapshotDigest),
                                    ("artifact_digest", artifact._SnapshotDigest)])
        self.assertEqual(seen[2:], [(name, artifact._NativeDigest)
                                    for name in (*bootstrap.SOURCE_EMITTERS[1:], "artifact_schema", "artifact_layout",
                                                 "artifact_type", "artifact_instruction")])
        self.assertFalse(artifact._snapshot_hash.get())

    def test_cold_cycles_reject_unknown_graph_and_restore_dispatch(self):
        import bootstrap_gen9 as bootstrap
        import mncs_c11_backend as c11

        self.assertNotIn("c11_cycles", bootstrap.COLD_PARENTS)
        def unexpected(*args):
            c11._recursive_roots({"node": {"node"}}, ["node"])

        with patch.object(bootstrap_gen10, "paged_inputs", side_effect=unexpected):
            with self.assertRaisesRegex(ValueError, "unexpected cold nominal graph"):
                bootstrap_gen10.build_paged(None, None)
        self.assertIsNone(c11._bootstrap_cycles.get())

    def test_cold_cycles_require_independent_replay(self):
        import mncs_c11_backend as c11

        cycles = bootstrap_gen10.ColdCycles()
        with self.assertRaisesRegex(ValueError, "captured graph"):
            cycles.verify()
        graph = {"r": {"r"}, "s": set()}
        roots = ["r", "s"]
        pin = gen9.digest(b'[[["r",["r"]],["s",[]]],["r","s"]]')
        with patch.object(bootstrap_gen10, "COLD_GRAPH", pin), patch.object(
            bootstrap_gen10, "COLD_NONRECURSIVE", {1}
        ):
            token = c11._bootstrap_cycles.set(cycles)
            try:
                for altered, order in ((graph, roots[::-1]), ({"r": set(), "s": set()}, roots)):
                    with self.assertRaisesRegex(ValueError, "unexpected cold nominal graph"):
                        c11._recursive_roots(altered, order)
                actual = c11._recursive_roots(graph, roots)
                self.assertEqual(actual, {"r"})
                actual.clear()
                with self.assertRaisesRegex(ValueError, "live solver"):
                    cycles.verify()
            finally:
                c11._bootstrap_cycles.reset(token)
        with patch.object(c11, "_recursive_roots", return_value=set()):
            with self.assertRaisesRegex(ValueError, "rebuilt cycle solver disagrees"):
                cycles.verify()
        with patch.object(c11, "_recursive_roots", return_value={"r"}) as solver:
            cycles.verify()
            solver.assert_called_once_with({"r": ["r"], "s": []}, ("r", "s"))

    def test_cold_successors_refuse_incomplete_divmod_transport(self):
        import bootstrap_gen9 as bootstrap
        import mncs_c11_backend as c11
        from contextlib import ExitStack

        transport = bootstrap._SourceTransport
        for paged, provider in ((True, False), (False, False), (False, True)):
            with self.subTest(paged=paged, provider=provider), tempfile.TemporaryDirectory() as tmp, ExitStack() as stack:
                work = Path(tmp)
                initial = transport(work, ())
                initial.cold_digest = work / "temporary.elf"
                initial.cold_digest.touch()

                def load(root, names):
                    if root == work / "helpers":
                        return initial
                    self.assertEqual(root, work.resolve() / "renewed")
                    self.assertEqual(names, gen9.TRANSPORT_TOOLS)
                    return transport(root, names)

                def incomplete(seed, vm, std, directory, active):
                    self.assertIs(active, initial)
                    self.assertIsNone(c11._bootstrap_cycles.get())
                    self.assertEqual(seed, work / "divmod/stage3.elf")
                    self.assertFalse(initial.cold_digest)
                    # Even if every helper name remains in memory, require
                    # fresh files in the new directory before stage two.
                    active.update({name: work / "helpers" / (name + ".elf")
                                   for name in gen9.TRANSPORT_TOOLS})

                for name in ("_materialize_helper", "_prime_source", "_prime_helper", "_verify_plans"):
                    stack.enter_context(patch.object(bootstrap, name))
                stack.enter_context(patch.object(bootstrap, "_SourceTransport", side_effect=load))
                stack.enter_context(patch.object(bootstrap, "_renew_tools", side_effect=incomplete))
                stack.enter_context(patch.object(bootstrap_gen10, "materialize", return_value=work / "gen9.elf"))
                stack.enter_context(patch.object(bootstrap_gen10, "verify_specializations"))
                stack.enter_context(patch.object(bootstrap_gen10.ColdCycles, "verify"))
                stage = stack.enter_context(patch.object(bootstrap_gen10, "stage"))
                with self.assertRaisesRegex(ValueError, "missing or stale source transport parent"):
                    bootstrap_gen10._build(work / "vm", work, paged=paged, provider_stack=provider)
                self.assertEqual([call.args[0] for call in stage.call_args_list], [work / "divmod"])
                self.assertIsNone(bootstrap._renewed.get())
                self.assertIsNone(c11._bootstrap_cycles.get())

    def test_all_cold_variants_require_source_priming(self):
        import bootstrap_gen9 as bootstrap
        import mncs_c11_backend as c11
        import native_vm_artifact as artifact

        for label, build in (("paged", bootstrap_gen10.build_paged),
                             ("subnormal", bootstrap_gen10.build),
                             ("provider", lambda vm, work: bootstrap_gen10.build(vm, work, True))):
            with self.subTest(label=label), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                with patch.object(bootstrap_gen10, "materialize", return_value=work / "gen9.elf"), patch.object(
                    bootstrap, "_materialize_helper"
                ) as materialize, patch.object(bootstrap, "_SourceTransport", return_value={}), patch.object(
                    bootstrap, "_prime_source", side_effect=ValueError("priming refused")
                ) as prime, patch.object(bootstrap_gen10, "stage") as stage:
                    with self.assertRaisesRegex(ValueError, "priming refused"):
                        build(work / "vm", work)
                    self.assertEqual([c.args[0] for c in materialize.call_args_list],
                                     list(bootstrap.COLD_PARENTS))
                    prime.assert_called_once_with(work / "gen9.elf", work / "vm",
                        gen9.ROOT / "bootstrap/stdlib", work / "helpers", {}, cold=True)
                    stage.assert_not_called()
                self.assertIsNone(bootstrap._renewed.get())
                self.assertIsNone(bootstrap._archive_root.get())
                self.assertIsNone(artifact._bootstrap_specializations.get())
                self.assertIsNone(c11._bootstrap_cycles.get())

    def test_cold_specializations_ignore_cached_live_answers(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        self.assertNotIn("specialization", bootstrap.COLD_PARENTS)
        rows = bootstrap_gen10.COLD_SPECIALIZATIONS
        self.assertEqual(set(rows), {(64,), (1024,), (1024, 1024), (4096, 1024)})
        artifact._live_specialization.cache_clear()
        self.addCleanup(artifact._live_specialization.cache_clear)
        wrong = dict(suffix=list(b"wrong"), canonical=[], spellings=[])
        with patch.object(bootstrap, "run_tool", return_value=wrong) as run:
            self.assertEqual(artifact._specialization((65,))[0], "wrong")
            token = artifact._bootstrap_specializations.set(rows)
            try:
                for values, expected in rows.items():
                    self.assertEqual(artifact._specialization(values), expected)
                for missing in ((65,), (1024, 4096), (64, 64)):
                    with self.assertRaisesRegex(ValueError, "unrecognized bootstrap specialization"):
                        artifact._specialization(missing)
            finally:
                artifact._bootstrap_specializations.reset(token)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(artifact._specialization((64,))[0], "wrong")

    def test_cold_specialization_replay_rejects_stale_executable_output(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        artifact._live_specialization.cache_clear()
        self.addCleanup(artifact._live_specialization.cache_clear)
        suffix, canonical, spellings = bootstrap_gen10.COLD_SPECIALIZATIONS[(64,)]
        row = dict(suffix=list(suffix.encode()), canonical=list(canonical.encode()),
                   spellings=[list(s.encode()) for s in spellings])
        with patch.object(bootstrap, "run_tool", return_value=row) as run:
            self.assertEqual(artifact._specialization((64,))[0], suffix)
            row["spellings"] = []
            with self.assertRaisesRegex(ValueError, "rebuilt specialization helper disagrees"):
                bootstrap_gen10.verify_specializations()
            self.assertEqual(run.call_count, 2)

    def test_binary64_renewal_requires_exact_sequence_requests(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact
        import rebuild_artifact_tables as recovery

        base = bootstrap._plan_bootstrap()["artifact_type"]
        plans = bootstrap._plan_bootstrap(provider=True)
        types = plans["artifact_type"]
        self.assertEqual(len(types), len(base) + 4)
        extra = types.keys() - base.keys()
        self.assertEqual({types[key][3] for key in extra}, {64, 128, 224, 256})
        rows = {}
        for key in extra:
            data, src, dst, copies = types[key]
            self.assertEqual(json.loads(data), {"SequenceConstruct": {
                "element_type": "byte", "length": copies}})
            rows[key] = dict(data=list(data), source_slot=src, result_slot=dst,
                             copies=copies, error=0)
        self.assertEqual(gen9.digest(recovery.encode("artifact_type", rows).encode("ascii")),
                         bootstrap.PROVIDER_TYPE_PIN)
        token = artifact._bootstrap_plans.set(plans)
        try:
            with self.assertRaisesRegex(ValueError, "unrecognized bootstrap type"):
                artifact._encoding(next(iter(extra)) + b"x")
        finally:
            artifact._bootstrap_plans.reset(token)
        with patch.object(bootstrap, "PROVIDER_TYPE_PIN", "0" * 64):
            with self.assertRaisesRegex(ValueError, "provider type catalogue digest mismatch"):
                bootstrap._plan_bootstrap(provider=True)
            self.assertEqual(bootstrap._plan_bootstrap()["artifact_type"], base)
        with self.assertRaisesRegex(ValueError, "conflicting type catalogues"):
            bootstrap._plan_bootstrap(cold=True, provider=True)

    def test_provider_recovery_requires_verified_producer(self):
        import rebuild_artifact_tables as recovery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            seed = root / "seed"
            seed.write_bytes(b"unrecognized")
            with self.assertRaisesRegex(ValueError, "expected subnormal or provider-stack"):
                recovery.recover_provider_types(seed, root / "vm", root, root / "out")
            self.assertFalse((root / "out").exists())

    def test_cold_type_extension_is_separate_and_pinned(self):
        import bootstrap_gen9 as bootstrap
        import rebuild_artifact_tables as recovery

        self.assertNotIn("artifact_type", bootstrap.COLD_PARENTS)
        base = bootstrap._plan_bootstrap()["artifact_type"]
        cold = bootstrap._plan_bootstrap(cold=True)["artifact_type"]
        self.assertEqual({k: cold[k] for k in base}, base)
        rows = {
            k: dict(data=list(data), source_slot=src, result_slot=dst, copies=count, error=0)
            for k, (data, src, dst, count) in cold.items() if k not in base
        }
        self.assertEqual(len(rows), 1388)
        self.assertEqual(gen9.digest(recovery.encode("artifact_type", rows).encode("ascii")),
                         bootstrap.COLD_TYPE_PIN)
        with patch.object(bootstrap, "COLD_TYPE_PIN", "0" * 64):
            with self.assertRaisesRegex(ValueError, "cold type catalogue digest mismatch"):
                bootstrap._plan_bootstrap(cold=True)
            self.assertEqual(bootstrap._plan_bootstrap()["artifact_type"], base)

    def test_cold_type_recovery_rejects_wrong_producer_before_output(self):
        import rebuild_artifact_tables as recovery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "seed").write_bytes(b"wrong")
            with self.assertRaisesRegex(ValueError, "expected Gen 9 compiler"):
                recovery.recover_cold_types(root / "seed", root / "vm", root, root / "out")
            self.assertFalse((root / "out").exists())

    def test_cold_digest_requires_admission_and_restores_snapshot(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        self.assertNotIn("artifact_digest", bootstrap.COLD_PARENTS)
        proof = json.loads(gen9.PAGED.with_name("cold-digest.json").read_bytes())
        self.assertEqual(proof["elf_sha256"], bootstrap.COLD_DIGEST_ELF)
        renewed = bootstrap._SourceTransport(Path("."), ())

        def reject(sources, target, seed, vm, output, **kwargs):
            self.assertTrue(artifact._snapshot_hash.get())
            self.assertTrue(kwargs["retain_ssa"])
            self.assertIn(b"digest: digest[0..32]", sources[-1][1])
            self.assertEqual(target, proof["target"])
            return {"artifact_id": "wrong"}, {}

        with patch.object(gen9, "build", side_effect=reject), patch.object(
            bootstrap, "render_seed"
        ) as render:
            with self.assertRaisesRegex(ValueError, "cold digest admission drift"):
                bootstrap._cold_digest(None, None, gen9.ROOT / "bootstrap/stdlib", Path("."), renewed)
            render.assert_not_called()
        self.assertFalse(artifact._snapshot_hash.get())
        self.assertIsNone(renewed.cold_digest)
        self.assertFalse(renewed)

    def test_cold_digest_pin_cannot_admit_normal_transport(self):
        import bootstrap_gen9 as bootstrap

        with tempfile.TemporaryDirectory() as tmp:
            renewed = bootstrap._SourceTransport(Path(tmp), ())
            path = Path(tmp) / "temporary"
            path.write_bytes(b"stand-in")
            renewed["artifact_digest"] = path
            token = bootstrap._renewed.set(renewed)
            try:
                with patch.object(bootstrap, "COLD_DIGEST_ELF", gen9.digest(path.read_bytes())), patch.object(
                    subprocess, "check_output", return_value=b'{"value":1}'
                ) as execute:
                    with self.assertRaisesRegex(ValueError, "digest mismatch"):
                        bootstrap.run_tool("artifact_digest", b"")
                    renewed.cold_digest = path
                    self.assertEqual(bootstrap.run_tool("artifact_digest", b""), 1)
                    path.write_bytes(b"changed")
                    with self.assertRaisesRegex(ValueError, "digest mismatch"):
                        bootstrap.run_tool("artifact_digest", b"")
                    self.assertEqual(execute.call_count, 1)
            finally:
                bootstrap._renewed.reset(token)

    def test_cold_source_order_and_exact_type_dispatch(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        self.assertEqual(len(set(bootstrap.COLD_PARENTS)), 23)
        self.assertTrue(set(bootstrap.COLD_PARENTS).isdisjoint(bootstrap.COLD_SOURCE))
        renewed = bootstrap._SourceTransport(Path("."), ())
        seen = []

        def compile_helper(sources, target, seed, vm, output, **kwargs):
            self.assertFalse(kwargs["gen10"])
            self.assertTrue(kwargs["retain_ssa"])
            self.assertEqual(list(renewed), seen)
            self.assertEqual(len(artifact._bootstrap_plans.get()["artifact_type"]), 2175)
            self.assertTrue(artifact._bootstrap_plans.get()["artifact_instruction"])
            with self.assertRaisesRegex(ValueError, "unrecognized bootstrap type"):
                artifact._encoding(b"outside catalogue")
            seen.append(output.stem)
            return {}, {}

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            bootstrap, "tool_sources", return_value=[]
        ), patch.object(bootstrap, "_cold_digest"), patch.object(gen9, "build", side_effect=compile_helper), patch.object(
            bootstrap, "render_seed"
        ), patch.object(bootstrap, "run_tool", return_value={}):
            with self.assertRaisesRegex(ValueError, "rebuilt schema helper disagrees"):
                bootstrap._prime_source(None, None, None, Path(tmp), renewed, cold=True)
        self.assertEqual(seen, ["artifact_schema", "artifact_layout", "artifact_instruction"])
        self.assertIsNone(renewed.schema_pages)
        self.assertIsNone(artifact._bootstrap_plans.get())
        self.assertIsNone(artifact._layout_pages.get())

    def test_digest_priming_restores_streaming_on_failure(self):
        import bootstrap_gen9 as bootstrap
        import native_vm_artifact as artifact

        seen = []

        def compile_helper(sources, target, seed, vm, output, **kwargs):
            seen.append((output.stem, artifact._snapshot_hash.get()))
            if output.stem == "artifact_digest":
                raise ValueError("admission refused")
            return {}, {}

        renewed = {}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            bootstrap, "tool_sources", return_value=[]
        ), patch.object(gen9, "build", side_effect=compile_helper), patch.object(bootstrap, "render_seed"):
            with self.assertRaisesRegex(ValueError, "admission refused"):
                bootstrap._prime_emitters(None, None, None, Path(tmp), renewed)
        self.assertEqual(seen, [("c11_schedule", True), ("artifact_digest", True)])
        self.assertEqual(list(renewed), ["c11_schedule"])
        self.assertFalse(artifact._snapshot_hash.get())

    def test_source_transport_switches_to_rebuilt_decoder(self):
        import bootstrap_gen9 as bootstrap

        module = {"functions": []}
        calls = []

        def build(sources, target, seed, vm, artifact, *, gen10, retain_ssa):
            artifact.write_bytes(b"admitted")
            return ({}, module) if retain_ssa else {}

        def render(path, name, proof, entry, stem, raw, *, projections, module):
            self.assertFalse(projections)
            calls.append((name, raw, module))

        with tempfile.TemporaryDirectory() as tmp, patch.object(
            bootstrap, "tool_sources", return_value=[]
        ), patch.object(gen9, "build", side_effect=build), patch.object(
            bootstrap, "render_seed", side_effect=render
        ):
            work = Path(tmp)
            bootstrap._renew_tools(None, None, None, work, bootstrap._SourceTransport(work, names=()))
        first = ("specialization", "c11_cycles", "artifact_decode")
        self.assertEqual(calls[:3], [(name, None, module) for name in first])
        self.assertEqual(calls[3:], [(name, b"admitted", None)
                                    for name in gen9.TRANSPORT_TOOLS if name not in first])

    def test_source_transport_renewal(self):
        proof = json.loads(gen9.SUBNORMAL.with_name("subnormal-transport.json").read_bytes())
        self.assertEqual(set(proof), set(gen9.TRANSPORT_TOOLS))
        for name, result in proof.items():
            with self.subTest(name=name):
                reference = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
                self.assertEqual(result["compiler_sha256"], gen9.SUBNORMAL_SHA256)
                for field in ("target", "closure", "c_sha256", "elf_sha256"):
                    self.assertEqual(result[field], reference[field])

    def check_magnitude_replay(self, name, parent, runs, traps, after, before_count, cases=12):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / f"binary32-{parent}.json").read_bytes()
        old = json.loads(prior)
        report = json.loads((folder / f"binary32-{name}.json").read_bytes())
        self.assertEqual(report["schema"], f"mncs.compiler.binary32-{name}/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        self.assertEqual(report["regression"], old["regression"])
        self.assertEqual(report["constructor"]["closure"][:-1], old["constructor"]["closure"][:-1])
        checker = gen9.ROOT / f"tools/native_image/check_binary32_{name}.py"
        self.assertEqual(report["checker"], gen9.digest(checker.read_bytes()))
        for key, build, guards in (("native", report, after), ("baseline", old, before_count)):
            self.assertEqual(report[key]["compiler_sha256"], build["constructor"]["sha256"])
            rows = report[key]["cases"]
            self.assertEqual(len(rows), cases)
            self.assertEqual([sum(row[k] for row in rows.values())
                              for k in ("runs", "traps", "guards")], [runs, traps, guards])
        for name, row in report["native"]["cases"].items():
            before = report["baseline"]["cases"][name]
            self.assertEqual(row, dict(before, guards=before["expected_guards"]))
            self.assertLessEqual(row["guards"], before["guards"])
        return report

    def test_binary32_chained_bounds(self):
        report = self.check_magnitude_replay("chains", "intervals", 6176, 3174, 57, 69, cases=17)
        rows = report["native"]["cases"]
        for name in ("late", "early", "reverse", "false-edge", "positive", "negative"):
            self.assertEqual(rows[name]["guards"], 2)
        for name in ("unbounded", "fork"):
            self.assertEqual(rows[name]["guards"], 3)
        for name in ("diff-<=-<=", "diff-==-<=", "diff-<=-=="):
            self.assertEqual(rows[name]["guards"], 5)

    def test_binary32_interval_bounds(self):
        report = self.check_magnitude_replay("intervals", "powers", 3888, 1674, 30, 38)
        rows = report["native"]["cases"]
        for name in ("one-sided", "opposite", "siblings", "unequal", "weak", "zero"):
            self.assertEqual(rows[name]["guards"], 3)
        for name in ("closed", "reverse", "swapped", "early", "positive", "negative"):
            self.assertEqual(rows[name]["guards"], 2)

    def test_binary32_power_bounds(self):
        report = self.check_magnitude_replay("powers", "literals", 168, 60, 18, 24)
        for op in ("add", "sub"):
            self.assertEqual(report["native"]["cases"]["tie-" + op]["traps"], 4)
            self.assertEqual(report["native"]["cases"]["small-" + op]["traps"], 3)

    def test_binary32_literal_evidence(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-pairs.json").read_bytes()
        report = json.loads((folder / "binary32-literals.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-literals/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        self.assertEqual(report["regression"], json.loads(prior)["regression"])
        for key, path in (("patch", "bootstrap/binary32-literals.patch"),
                          ("checker", "tools/native_image/check_binary32_literals.py")):
            self.assertEqual(report[key], gen9.digest((gen9.ROOT / path).read_bytes()))
        current = report["native"]
        self.assertEqual(current["compiler_sha256"], report["constructor"]["sha256"])
        self.assertEqual(len(current["refused"]), 7)
        rows = current["cases"]
        self.assertEqual(len(rows), 13)
        for body, row in rows.items():
            self.assertEqual(row["runs"], 12)
            self.assertEqual(row["guards"], 2 if "a /" in body and "2.0" not in body else 1)
            if "-0.0" in body and "a /" in body:
                self.assertEqual(row["traps"], 12)
            elif "0.5" in body and "a /" in body:
                self.assertEqual(row["traps"], 5)
            else:
                self.assertEqual(row["traps"], 3)
        self.assertNotEqual(rows["return -0.0;"]["results"], rows["return 0.0;"]["results"])

    def test_binary32_successful_pairs(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-differences.json").read_bytes()
        report = json.loads((folder / "binary32-pairs.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-pairs/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        root = gen9.ROOT / "tools/native_image"
        for name in ("check_binary32_signed.py", "pair_cases.py", "check_binary32.py"):
            self.assertEqual(report["checkers"][name], gen9.digest((root / name).read_bytes()))
        old, new = json.loads(prior)["constructor"], report["constructor"]
        self.assertEqual(new["closure"][:-1], old["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs", "35abcb047e51ec9ae01836994788104ed364de1675a110ccfa4888476f12003e"])
        self.assertEqual(new["parent"], old["parent"])
        self.assertEqual(report["baseline"]["compiler_sha256"], old["sha256"])
        self.assertEqual(report["native"]["compiler_sha256"], new["sha256"])
        before, after = report["baseline"]["cases"], report["native"]["cases"]
        self.assertEqual(after.keys(), before.keys())
        self.assertEqual(len(after), 42)
        for key, row in after.items():
            self.assertEqual(row["runs"], 785)
            for field in ("results", "traps", "runs"):
                self.assertEqual(row[field], before[key][field], key)
            self.assertLessEqual(row["guards"], before[key]["guards"], key)
        for first in range(4):
            for second in range(4):
                for swap in range(2):
                    key = f"pair-{first}{second}{swap}"
                    safe = first == second and (not swap or first != 3)
                    self.assertEqual(after[key]["guards"], 3 if safe else 4, key)
        for name in ("copy", "signed_zero", "divisor-0", "divisor-1"):
            self.assertEqual(after[name]["guards"], 3, name)
        for name in ("siblings", "reverse_arm", "different_value", "underflow", "divisor-2", "divisor-3"):
            self.assertEqual(after[name]["guards"], 4, name)
        previous = json.loads(prior)["regression"]
        for field in ("runs", "traps", "results_sha256"):
            self.assertEqual(report["regression"][field], previous[field])
        self.assertLess(report["regression"]["guards"], previous["guards"])

    def test_ordered_binary32_differences(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-orders.json").read_bytes()
        report = json.loads((folder / "binary32-differences.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-differences/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        root = gen9.ROOT / "tools/native_image"
        self.assertEqual(report["checkers"]["check_binary32_signed.py"],
                         "ff984681b809e6fc515e7829dcb52e7c7496d992d6761363aca07bba9b9aacab")
        self.assertEqual(report["checkers"]["difference_cases.py"], gen9.digest((root / "difference_cases.py").read_bytes()))
        old, new = json.loads(prior)["constructor"], report["constructor"]
        self.assertEqual(new["closure"][:-1], old["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs", "d2679f6aa4903bd117f30c5dd1c548ba611775d1ca876a119c268c1c9c118e7f"])
        self.assertEqual(new["parent"], old["parent"])
        self.assertEqual(report["baseline"]["compiler_sha256"], old["sha256"])
        self.assertEqual(report["native"]["compiler_sha256"], new["sha256"])
        before, after = report["baseline"]["cases"], report["native"]["cases"]
        self.assertEqual(after.keys(), before.keys())
        self.assertEqual(len(after), 28)
        for key, row in after.items():
            self.assertEqual(row["runs"], 785)
            for field in ("results", "traps", "runs"):
                self.assertEqual(row[field], before[key][field], key)
            self.assertLessEqual(row["guards"], before[key]["guards"], key)
        for i in range(16):
            self.assertEqual(after[f"difference-{i:04b}"]["guards"], 3 + ((i >> 1) & 1))
        for key, guards in {"equal": 2, "two_weak": 2, "equal_zero": 3, "strict_zero": 3,
                            "other_arm": 4, "unsafe_reciprocal": 4, "rounded_product": 5,
                            "unordered": 4}.items():
            self.assertEqual(after[key]["guards"], guards, key)
        for i in range(4):
            self.assertEqual(after[f"combine-{i:02b}"]["guards"], 3)
        self.assertEqual(report["regression"], json.loads(prior)["regression"])

    def test_binary32_order_proofs(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-products.json").read_bytes()
        report = json.loads((folder / "binary32-orders.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-orders/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        root = gen9.ROOT / "tools/native_image"
        self.assertEqual(report["checkers"]["check_binary32_signed.py"],
                         "34db718fac04ab18d477461364eebb4f03597ab3f6c8902819e53a3982a79b05")
        self.assertEqual(report["checkers"]["order_cases.py"], gen9.digest((root / "order_cases.py").read_bytes()))
        old, new = json.loads(prior)["constructor"], report["constructor"]
        self.assertEqual(new["closure"][:-1], old["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs", "9e4b4e0c996577835489bfcb192ca66a12c2701977740a3e2524542df5fa81c9"])
        self.assertEqual(new["parent"], old["parent"])
        self.assertEqual(report["baseline"]["compiler_sha256"], old["sha256"])
        self.assertEqual(report["native"]["compiler_sha256"], new["sha256"])
        before, after = report["baseline"]["cases"], report["native"]["cases"]
        self.assertEqual(len(after), 27)
        self.assertEqual(after.keys(), before.keys())
        for key, row in after.items():
            self.assertEqual(row["runs"], 680)
            for field in ("results", "traps", "runs"):
                self.assertEqual(row[field], before[key][field], key)
            self.assertLessEqual(row["guards"], before[key]["guards"], key)
        for neg in (0, 1):
            for strict in (0, 1):
                for swap in (0, 1):
                    for invert in (0, 1):
                        key = f"order-{neg}{strict}{swap}{invert}"
                        self.assertEqual(after[key]["guards"], 3 - strict, key)
        for key in ("positive_weak", "negative_weak", "order_first", "strict_factor"):
            self.assertEqual(after[key]["guards"], 2, key)
        for key in ("weak_factor", "reverse", "no_sign", "other_arm", "equal_zero", "not_equal", "rounded_zero"):
            self.assertEqual(after[key]["guards"], 3, key)
        for key in ("runs", "traps", "results_sha256"):
            self.assertEqual(report["regression"][key], json.loads(prior)["regression"][key])

    def test_binary32_product_proofs(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-signed.json").read_bytes()
        report = json.loads((folder / "binary32-products.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-products/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        root = gen9.ROOT / "tools/native_image"
        self.assertEqual(report["checkers"]["check_binary32_signed.py"],
                         "93d0e55028201e33c2e2198734241270c3ca288714e08b03b60caf9f9ecf00df")
        self.assertEqual(report["checkers"]["product_cases.py"], gen9.digest((root / "product_cases.py").read_bytes()))
        old, new = json.loads(prior)["constructor"], report["constructor"]
        self.assertEqual(new["closure"][:-1], old["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs", "334207028c35f5f032aaf99c53c6f1bf02e13c34ebe3f5bddeab6e4da175a2e6"])
        self.assertEqual(new["parent"], old["parent"])
        self.assertEqual(report["baseline"]["compiler_sha256"], old["sha256"])
        self.assertEqual(report["native"]["compiler_sha256"], new["sha256"])
        before, after = report["baseline"]["cases"], report["native"]["cases"]
        self.assertEqual(len(after), 25)
        self.assertEqual(after.keys(), before.keys())
        for key, row in after.items():
            self.assertEqual(row["runs"], 680)
            for field in ("results", "traps", "runs"):
                self.assertEqual(row[field], before[key][field], key)
            self.assertLessEqual(row["guards"], before[key]["guards"], key)
        for left in (0, 1):
            for right in (0, 1):
                self.assertEqual(after[f"divisor-{left}-{right}"]["guards"], 4)
                for sub in (0, 1):
                    key = f"product-{left}-{right}-{sub}"
                    self.assertEqual(after[key]["guards"], 3 + (right != sub), key)
        for key in ("tiny_square", "tiny_pair", "squares", "large_square", "negative_square"):
            self.assertEqual(after[key]["guards"], 4, key)
        for key in ("squares_add", "tiny_divisor", "nonzero-0", "nonzero-1"):
            self.assertEqual(after[key]["guards"], 5, key)
        for key in ("preserved-0", "preserved-1", "bounded_square", "bounded_negative"):
            self.assertEqual(after[key]["guards"], 3, key)
        for key in ("runs", "traps", "results_sha256"):
            self.assertEqual(report["regression"][key], json.loads(prior)["regression"][key])

    def test_binary32_signed_intervals(self):
        folder = gen9.SUBNORMAL.parent
        prior = (folder / "binary32-predicates.json").read_bytes()
        previous = json.loads(prior)["constructor"]
        report = json.loads((folder / "binary32-signed.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-signed/1")
        self.assertEqual(report["prior_sha256"], gen9.digest(prior))
        self.assertEqual(report["checker_sha256"], "0228a7772518915e2ef1e27f54c5c45591b0ddd164728151063b59e85f1fcc5c")
        new = report["constructor"]
        self.assertEqual(new["closure"][:-1], previous["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs", "c0a119deaef367a586ab1de277a362e6c500e14b67adae091e3dec31fa7cc7c0"])
        self.assertEqual(new["parent"], previous["parent"])
        self.assertEqual(report["baseline"]["compiler_sha256"], previous["sha256"])
        self.assertEqual(report["native"]["compiler_sha256"], new["sha256"])
        before, after = report["baseline"]["cases"], report["native"]["cases"]
        self.assertEqual(len(after), 43)
        self.assertEqual(after.keys(), before.keys())
        for key, row in after.items():
            self.assertEqual(row["runs"], 460)
            for field in ("results", "traps", "runs"):
                self.assertEqual(row[field], before[key][field], key)
            self.assertLessEqual(row["guards"], before[key]["guards"], key)
        # For a division on one side of -1, the arm reached by zero
        # needs the guard. Test both comparison orders and both arms.
        import operator
        for name in ("eq", "ne", "lt", "le", "gt", "ge"):
            for swap in (0, 1):
                zero_arm = getattr(operator, name)(-1, 0) if swap else getattr(operator, name)(0, -1)
                for arm in (0, 1):
                    key = f"{name}-{swap}-{arm}"
                    self.assertEqual(after[key]["guards"], 3 + int(arm == zero_arm), key)
        for left in (0, 1):
            for right in (0, 1):
                for sub in (0, 1):
                    key = f"sign-{left}-{right}-{sub}"
                    self.assertEqual(after[key]["guards"], 2 + int((left == right) != sub), key)
        for key in ("bounded", "reverse", "positive_reverse", "symmetric", "symmetric_reverse",
                    "flip", "mirror", "cancel"):
            self.assertEqual(after[key]["guards"], 3, key)
        for key in ("underflow", "one_side", "flip_open"):
            self.assertEqual(after[key]["guards"], 4, key)
        matrix = json.loads((folder / "binary32-flow.json").read_bytes())["native"]["matrix"]
        for key in ("runs", "traps", "results_sha256"):
            self.assertEqual(report["regression"][key], matrix[key])
        self.assertLessEqual(report["regression"]["guards"], matrix["guards"])

    def test_binary32_predicate_proofs(self):
        folder = gen9.SUBNORMAL.parent
        prior = json.loads((folder / "binary32-flow.json").read_bytes())
        report = json.loads((folder / "binary32-predicates.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-predicates/1")
        old, new = prior["constructor"], report["constructor"]
        self.assertEqual(old["parent"], new["parent"])
        self.assertEqual(old["closure"][:-1], new["closure"][:-1])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs",
                         "baf58a7ff95ee89253663e61091fa2387f74c0e7aa083fc2d3e97b8d18fdf15e"])
        self.assertEqual(report["checker_sha256"],
                         gen9.digest((gen9.ROOT / "tools/native_image/check_binary32_predicates.py").read_bytes()))
        before, after = report["baseline"], report["native"]
        self.assertEqual(before["compiler_sha256"], old["sha256"])
        self.assertEqual(after["compiler_sha256"], new["sha256"])
        self.assertEqual(report["regression_sha256"], gen9.digest(gen9.SUBNORMAL.with_name("binary32-flow.json").read_bytes()))
        self.assertEqual(before["cases"].keys(), after["cases"].keys())
        self.assertEqual(len(after["cases"]), 64)
        for key, row in after["cases"].items():
            base = before["cases"][key]
            self.assertEqual(row["runs"], 424)
            for field in ("results", "runs", "traps"):
                self.assertEqual(row[field], base[field], key)
            self.assertLessEqual(row["guards"], base["guards"], key)
        for key, count in (("bounded", 3), ("tiny", 3), ("zero_over_nonzero", 2),
                           ("one_sided", 4), ("unrelated", 3), ("both", 3),
                           ("underflow", 4), ("stale_bool", 3), ("local_bool", 3),
                           ("negative_zero", 3), ("negative_bound", 3), ("sibling", 3),
                           ("sum", 3), ("reversed", 3)):
            self.assertEqual(after["cases"][key]["guards"], count, key)
        # Normalized predicates whose true arms exclude zero or imply b >= 1.
        reverse = dict(eq="eq", ne="ne", lt="gt", le="ge", gt="lt", ge="le")
        for name, flipped in reverse.items():
            for unit, safe in enumerate(({"ne", "lt", "gt"}, {"eq", "gt", "ge"})):
                for swap in (0, 1):
                    safe_arm = int((flipped if swap else name) in safe)
                    for arm in (0, 1):
                        key = f"{name}-{unit}-{swap}-{arm}"
                        self.assertEqual(after["cases"][key]["guards"],
                                         2 + unit + int(arm != safe_arm), key)

    def test_binary32_control_flow(self):
        folder = gen9.SUBNORMAL.parent
        previous = json.loads((folder / "binary32-ranges.json").read_bytes())
        report = json.loads((folder / "binary32-flow.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.binary32-flow/1")
        before, after = previous["constructor"], report["constructor"]
        for key in ("target", "parent", "raw"):
            self.assertEqual(before[key], after[key])
        self.assertEqual(before["closure"][:-1], after["closure"][:-1])
        self.assertEqual(after["closure"][-1], ["17_binary32.mncs",
                         "33f7b34620e502b5e19372d79d3667201899e4806b9e691e10498ef401267032"])
        self.assertEqual(report["checker_sha256"],
                         "2d6bf16ead8808ac6a2c77dc15f08cb609334a5df1f7297cca8abcb49b1617a9")
        native = report["native"]
        self.assertEqual(native["compiler_sha256"], after["sha256"])
        for name in ("cases", "matrix", "refused"):
            self.assertEqual(native[name], previous["native"][name])
        cases = native["branches"]
        self.assertEqual(set(cases), {"minimum", "ordered_div", "guarded", "nested",
                                      "pass_unit", "boolean", "pass_bool", "both_sides", "wide"})
        self.assertEqual(cases["pass_unit"]["guards"], 3)
        self.assertEqual(cases["minimum"]["guards"], 2)
        self.assertGreater(cases["ordered_div"]["traps"], cases["minimum"]["traps"])
        for row in cases.values():
            self.assertEqual(row["runs"], 424)
            self.assertGreater(row["traps"], 0)
            self.assertLess(row["traps"], row["runs"])

    def test_binary32_magnitude_proofs(self):
        folder = gen9.SUBNORMAL.parent
        historic = json.loads((folder / "binary32.json").read_bytes())
        evidence = json.loads((folder / "binary32-ranges.json").read_bytes())
        old, new = historic["constructor"], evidence["constructor"]
        self.assertEqual(old["closure"][:-1], new["closure"][:-1])
        self.assertEqual(old["parent"], new["parent"])
        self.assertEqual(new["closure"][-1], ["17_binary32.mncs",
                         "2071d88135f64c13194ad95a36cd3ee5067e1299a75d409de17d194fcf997e31"])
        self.assertEqual(evidence["checker_sha256"],
                         "428cf30cd7399ebb486935155802de4f42f82e765510e9eec2bd7af5176a39fb")
        base, candidate = evidence["baseline"], evidence["native"]
        self.assertEqual(base["compiler_sha256"], old["sha256"])
        self.assertEqual(candidate["compiler_sha256"], new["sha256"])
        self.assertEqual(base["cases"].keys(), candidate["cases"].keys())
        self.assertEqual(len(candidate["cases"]), 26)
        for key, case in candidate["cases"].items():
            before = base["cases"][key]
            for field in ("runs", "traps", "source"):
                self.assertEqual(case[field], before[field], key)
            self.assertEqual(case["runs"], 424)
            self.assertLessEqual(case["guards"], before["guards"], key)
        for name, count in (("power127", 3), ("power128", 4), ("prior_overflow", 3),
                            ("unit_divisor", 3), ("zero_divisor", 3), ("cancel", 2)):
            self.assertEqual(candidate["cases"][name]["guards"], count, name)
        self.assertEqual(candidate["matrix"]["runs"], 800)
        self.assertEqual(candidate["matrix"]["traps"], 220)
        self.assertEqual(candidate["matrix"]["results_sha256"], base["matrix"]["results_sha256"])
        self.assertLess(candidate["matrix"]["guards"], base["matrix"]["guards"])
        runtime = evidence["runtime"]
        self.assertEqual(runtime["vm_sha256"], historic["typed"]["runtime"]["vm_sha256"])
        self.assertEqual(len(runtime["cases"]), 20)
        for op in ("add", "sub", "mul", "div", "eq", "ne", "lt", "le", "gt", "ge"):
            for ty in ("f32", "f64"):
                row = runtime["cases"][ty if op == "add" else ty + "-" + op]
                self.assertEqual(row["agrees"], type(row["observed"]) is type(row["expected"])
                                 and row["observed"] == row["expected"])
                if ty == "f32":
                    for run in (base, candidate):
                        self.assertEqual(run["cases"][op]["differential_word"], int(row["expected"]))
                else:
                    self.assertTrue(row["agrees"])

    def test_binary32_candidate(self):
        folder = gen9.SUBNORMAL.parent
        proof = json.loads((folder / "binary32-rebuild.json").read_bytes())
        evidence = json.loads((folder / "binary32.json").read_bytes())
        self.assertEqual(proof["schema"], "mncs.compiler.binary32-rebuild/1")
        self.assertEqual(proof["base"], gen9.digest(gen9.SUBNORMAL.read_bytes()))
        parent = json.loads(gen9.SUBNORMAL.read_bytes())["stages"][1]
        first, second, third = proof["stages"]
        self.assertEqual(first["compiler_sha256"], gen9.SUBNORMAL_SHA256)
        self.assertEqual(second["compiler_sha256"], first["elf_sha256"])
        self.assertEqual(second, third)
        for field in ("target", "closure", "elf_sha256", "c_sha256"):
            self.assertEqual(first[field], second[field])
        self.assertEqual(first["target"], parent["target"])
        before, after = parent["closure"], first["closure"]
        self.assertEqual([n for n, _ in before], [n for n, _ in after])
        self.assertEqual([n for (n, a), (_, b) in zip(before, after) if a != b],
                         ["05_decl.mncs", "05_decl_prove.mncs", "07_ssa.mncs",
                          "08_project.mncs", "09_vm_emit.mncs"])
        with self.assertRaisesRegex(ValueError, "parent source drift"):
            driver.binary32_sources([])
        self.assertEqual(evidence["patch_sha256"],
                         gen9.digest((gen9.ROOT / "bootstrap/binary32.patch").read_bytes()))
        typed = evidence["typed"]
        self.assertEqual(typed["compiler_sha256"], first["elf_sha256"])
        self.assertEqual(len(typed["cases"]), 28)
        self.assertEqual(sum(x["ok"] for x in typed["cases"].values()), 20)
        runtime = typed["runtime"]
        self.assertEqual(runtime["vm_sha256"], proof["vm_sha256"])
        for ty, expected in [("f32", 0x4b800000), ("f64", 0x4170000010000000)]:
            row = runtime["cases"][ty]
            self.assertEqual(row["expected"], expected)
            self.assertEqual(row["agrees"], row["observed"] == expected)
        constructor = evidence["constructor"]
        self.assertEqual(constructor["parent"], gen9.SUBNORMAL_SHA256)
        self.assertEqual(dict(constructor["closure"])["17_binary32.mncs"],
                         "2431a2c0e394aa656d89dfa11e674c3aba451235d1d33ed0d560dd9ace58a4fb")
        native = evidence["native"]
        self.assertEqual(native["compiler_sha256"], constructor["sha256"])
        self.assertEqual(sum(x["runs"] for x in native["cases"].values()), 5512)
        self.assertEqual(native["refused"], 5)

    def test_subnormal_successor_preserves_parent(self):
        lexer = (gen9.ROOT / "src/compiler/decl_lex.mncs").read_bytes()
        parent = [("04_decl_lex.mncs", lexer), ("other", lexer)]
        child = driver.subnormal_sources(parent)
        self.assertEqual(child[1], parent[1])
        fragment = (gen9.ROOT / "bootstrap/subnormal.mncs.inc").read_bytes()
        self.assertEqual(child[0][1].count(fragment), 1)
        self.assertEqual(child[0][1].replace(fragment, b""), parent[0][1])
        for invalid in ([], parent + parent, child):
            with self.assertRaises(ValueError):
                driver.subnormal_sources(invalid)


    def test_subnormal_requires_row_index_and_matching_successors(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_subnormal_lineage(producer)
        proof = json.loads(gen9.SUBNORMAL.read_bytes())
        first, second, third = proof["stages"]
        self.assertEqual(second, third)
        self.assertEqual(second["compiler_sha256"], gen9.SUBNORMAL_SHA256)
        self.assertNotEqual(first["artifact_id"], second["artifact_id"])
        with patch.object(gen9, "SUBNORMAL", gen9.ROW_INDEX), self.assertRaisesRegex(
            ValueError, "subnormal rebuild receipt drift"
        ):
            gen9.check_subnormal_lineage(producer)
        third["artifact_id"] = first["artifact_id"]
        tampered = json.dumps(proof).encode()
        with patch.object(gen9, "SUBNORMAL") as receipt, patch.object(
            gen9, "SUBNORMAL_RECEIPT_SHA256", gen9.digest(tampered)
        ), self.assertRaisesRegex(ValueError, "inconsistent Gen 10 subnormal successors"):
            receipt.read_bytes.return_value = tampered
            gen9.check_subnormal_lineage(producer)
        with patch.object(gen9, "SUBNORMAL_SEED", gen9.ROW_INDEX), self.assertRaisesRegex(
            ValueError, "unrecognized Gen 10 subnormal compiler"
        ):
            gen9.build([], "", gen9.ROW_INDEX, None, None)

    def test_row_index_requires_checkout_and_matching_successors(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_row_index_lineage(producer)
        proof = json.loads(gen9.ROW_INDEX.read_bytes())
        first, second, third = proof["stages"]
        self.assertEqual(first, json.loads(gen9.ROW_INDEX.with_name("row-index-memory.json").read_bytes())["child"])
        self.assertEqual(second, third)
        self.assertEqual(second["compiler_sha256"], gen9.ROW_INDEX_SHA256)
        self.assertNotEqual(first["artifact_id"], second["artifact_id"])
        with patch.object(gen9, "ROW_INDEX", gen9.CHECKOUT), self.assertRaisesRegex(
            ValueError, "row-index rebuild receipt drift"
        ):
            gen9.check_row_index_lineage(producer)
        third["artifact_id"] = first["artifact_id"]
        tampered = json.dumps(proof).encode()
        with patch.object(gen9, "ROW_INDEX") as receipt, patch.object(
            gen9, "ROW_INDEX_RECEIPT_SHA256", gen9.digest(tampered)
        ), self.assertRaisesRegex(ValueError, "inconsistent Gen 10 row-index successors"):
            receipt.read_bytes.return_value = tampered
            gen9.check_row_index_lineage(producer)
        with patch.object(gen9, "ROW_INDEX_SEED", gen9.CHECKOUT), self.assertRaisesRegex(
            ValueError, "unrecognized Gen 10 row-index compiler"
        ):
            gen9.build([], "", gen9.CHECKOUT, None, None)

    def test_row_index_memory_inputs(self):
        data = json.loads(gen9.CHECKOUT.with_name("row-index-memory.json").read_bytes())
        parent = json.loads(gen9.CHECKOUT.read_bytes())["stages"][1]
        child = data["child"]
        self.assertEqual(child["compiler_sha256"], parent["elf_sha256"])
        self.assertEqual(child["target"], parent["target"])
        self.assertEqual(data["fragment_sha256"],
                         gen9.digest((gen9.ROOT / "bootstrap/nominal_rows.mncs.inc").read_bytes()))
        changed = [a[0] for a, b in zip(child["closure"], parent["closure"], strict=True) if a != b]
        self.assertEqual(changed, ["05_decl.mncs"])
        project = json.loads(gen9.CHECKOUT.with_name("constructor-captures.json").read_bytes())
        self.assertEqual(data["project_closure"], project["closure"])
        self.assertEqual(data["project_target"], project["project"]["target"])
        for key in ("compiler", "project"):
            self.assertLess(data[key]["child_peak_kib"], data[key]["parent_peak_kib"])
            self.assertGreater(data[key]["bytes"], 0)

    def test_row_index_source_pins(self):
        name = "05_decl.mncs"
        data = (gen9.ROOT / "src/compiler/decl.mncs").read_bytes()
        proof = json.loads(gen9.CHECKOUT.read_bytes())
        self.assertEqual(dict(proof["stages"][1]["closure"])[name], gen9.digest(data))
        # Isolate the replaced module without requiring a stdlib checkout.
        with patch.object(gen9, "CHECKOUT") as receipt:
            receipt.read_bytes.return_value = json.dumps(
                {"stages": [None, {"closure": [[name, gen9.digest(data)]]}]}
            ).encode()
            updated = driver.row_index_sources([(name, data)])
            self.assertEqual(updated[0][0], name)
            self.assertEqual(updated[0][1].count(b"record NB64Rows {"), 1)
            self.assertEqual(updated[0][1].count(b"fn build_nb64("), 1)
            with self.assertRaisesRegex(ValueError, "parent source drift"):
                driver.row_index_sources(updated)
            with patch.object(gen9, "ROOT") as root:
                (root / "bootstrap/nominal_rows.mncs.inc").read_bytes.return_value = b""
                with self.assertRaisesRegex(ValueError, "successor source drift"):
                    driver.row_index_sources([(name, data)])

    def test_checkout_reads_live_modules_without_history(self):
        seed, vm = Mock(), Mock()
        proof = json.loads(gen9.PAGED.read_bytes())
        seed.read_bytes.return_value = b"seed"
        vm.read_bytes.return_value = b"vm"
        proof["vm_sha256"] = gen9.digest(b"vm")
        with tempfile.TemporaryDirectory() as directory, patch.object(
            gen9, "PAGED_SHA256", gen9.digest(b"seed")
        ), patch.object(gen9, "PAGED") as paged, patch.object(
            gen9, "check_paged_lineage"
        ) as lineage, patch.object(driver, "sources_for", side_effect=AssertionError):
            paged.read_bytes.return_value = json.dumps(proof).encode()
            std = Path(directory)
            labels = [k for k, _ in proof["stages"][1]["closure"]]
            for label in labels[:3]:
                (std / label[3:]).write_bytes(label.encode())
            _, sources, _ = driver.self_inputs(seed, vm, std, checkout=True)
            lineage.assert_called_once()
            self.assertEqual([name for name, _ in sources], labels)
            self.assertEqual(sources[0][1], labels[0].encode())
            self.assertEqual(sources[-2][1], (gen9.ROOT / "src/compiler/vm_emit.mncs").read_bytes())

    def test_only_pinned_transport_can_skip_archive(self):
        import bootstrap_gen9 as bootstrap
        with tempfile.TemporaryDirectory() as directory, patch.object(
            bootstrap, "ROOT", Path(directory)
        ):
            exe = Path(directory) / "tool"
            exe.write_bytes(b"installed")
            proof = {"elf_sha256": gen9.digest(exe.read_bytes()), "sha256": "missing"}
            bootstrap.emit_seed(exe, "project_input", proof, "", "", 4)
            with self.assertRaises(FileNotFoundError):
                bootstrap.emit_seed(exe, "compiler", proof, "", "", 4)
            exe.write_bytes(b"changed")
            with self.assertRaises(FileNotFoundError):
                bootstrap.emit_seed(exe, "project_input", proof, "", "", 4)

    @patch("builtins.print", new=lambda *args, **kwargs: None)
    def test_checkout_requires_both_successive_producers(self):
        proof = json.loads(gen9.PAGED.read_bytes())
        expected = proof["stages"][1]
        output = {"elf_sha256": "child", "c_sha256": "source"}
        first = dict(closure=[], artifact_id="parent", target=expected["target"], compiler_sha256=gen9.PAGED_SHA256)
        second = dict(first, compiler_sha256="child", artifact_id="stable")
        for drift in (False, True):
            with self.subTest(drift=drift), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp) / "build"
                third = dict(second, artifact_id="changed") if drift else second.copy()
                with patch.object(driver, "self_inputs", return_value=(proof, [], expected)), patch.object(
                    gen9, "build", return_value=first.copy()
                ), patch.object(driver, "build_child", side_effect=[second.copy(), third]) as child, patch.object(
                    driver, "emit", return_value=output
                ), patch.object(driver.subprocess, "check_output", return_value="gcc"):
                    if drift:
                        with self.assertRaisesRegex(ValueError, "successor receipt mismatch"):
                            driver.rebuild(Path("seed"), None, None, work, checkout=True)
                    else:
                        driver.rebuild(Path("seed"), None, None, work, checkout=True)
                    self.assertEqual([call.args[0] for call in child.call_args_list],
                                     [work / "first/stage3.elf", work / "second/stage3.elf"])
                    self.assertEqual((work / "proof.json").exists(), not drift)

    def test_cold_cycle_uses_only_checked_c(self):
        import gzip
        import bootstrap_gen9 as bootstrap

        with tempfile.TemporaryDirectory() as tmp, patch.object(bootstrap, "ROOT", Path(tmp)):
            folder = Path(tmp) / "bootstrap"
            folder.mkdir()
            for name in bootstrap.C_SEEDS:
                target = folder / (name + ".elf")
                archive = folder / (name + ".c.gz")
                proof = {"c_sha256": gen9.digest(b"source"), "elf_sha256": gen9.digest(b"exe")}
                archive.write_bytes(gzip.compress(b"changed"))
                with self.assertRaisesRegex(ValueError, "seed digest mismatch"):
                    bootstrap.emit_seed(target, name, proof, "", name, 1)
                archive.write_bytes(gzip.compress(b"source"))
                with patch.object(bootstrap.subprocess, "run") as gcc:
                    def compile_source(args, **kwargs):
                        self.assertEqual(Path(args[args.index("-o") - 1]).read_bytes(), b"source")
                        Path(args[args.index("-o") + 1]).write_bytes(b"wrong")
                    gcc.side_effect = compile_source
                    with self.assertRaisesRegex(ValueError, "qualified ELF"):
                        bootstrap.emit_seed(target, name, proof, "", name, 1)
                self.assertFalse(target.exists())

    def test_renewal_uses_live_backend_and_scopes_children(self):
        import bootstrap_gen9 as bootstrap

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "out"
            seed, vm = Mock(), Mock()
            seed.read_bytes.return_value = b"seed"
            vm.read_bytes.return_value = b"vm"
            proof = json.loads(gen9.PAGED.read_bytes())
            proof["vm_sha256"] = gen9.digest(b"vm")
            calls = []

            def build(sources, target, seed, vm, artifact, **kwargs):
                artifact.write_bytes(b"{}")
                return {}

            def render(path, name, proof, entry, stem, raw, *, projections, module=None):
                self.assertIsNone(module)
                self.assertFalse(projections)
                self.assertEqual(list(bootstrap._renewed.get()), calls)
                calls.append(name)
                path.write_bytes(b"changed")
                if len(calls) == 2:
                    bootstrap.run_tool("specialization", b"")

            with patch.object(gen9, "PAGED_SHA256", gen9.digest(b"seed")), patch.object(
                gen9, "PAGED"
            ) as receipt, patch.object(gen9, "check_paged_lineage"), patch.object(
                bootstrap, "tool_sources", return_value=[]
            ), patch.object(gen9, "build", side_effect=build), patch.object(
                bootstrap, "render_seed", side_effect=render
            ), patch.object(bootstrap, "emit_seed", side_effect=AssertionError("parent fallback")):
                receipt.read_bytes.return_value = json.dumps(proof).encode()
                with self.assertRaisesRegex(ValueError, "renewed specialization digest mismatch"):
                    bootstrap.renew_transport(seed, vm, Path(tmp), work)
            self.assertEqual(calls, ["specialization", "c11_cycles"])
            self.assertIsNone(bootstrap._renewed.get())
            self.assertFalse((work / "proof.json").exists())

    def test_transport_rejects_stale_sources_and_unqualified_parent(self):
        import bootstrap_gen9 as bootstrap

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "probe.mncs"
            source.write_bytes(b"stale")
            proof = {"closure": [["00_probe.mncs", gen9.digest(b"expected")]]}
            with self.assertRaisesRegex(ValueError, "stale transport source"):
                bootstrap.tool_sources(proof, root)
            with self.assertRaisesRegex(ValueError, "paged-index producer"):
                bootstrap.renew_transport(source, source, root, root / "out")
            self.assertFalse((root / "out").exists())

    def test_checkout_lineage_requires_exact_successor(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_checkout_lineage(producer)
        proof = json.loads(gen9.CHECKOUT.read_bytes())
        first, second, third = proof["stages"]
        self.assertEqual(second, third)
        self.assertEqual(first["elf_sha256"], gen9.CHECKOUT_SHA256)
        self.assertEqual(first["compiler_sha256"], gen9.PAGED_SHA256)
        replay = json.loads(gen9.CHECKOUT.with_name("checkout-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.checkout-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.CHECKOUT_RECEIPT_SHA256)
        self.assertEqual(replay["vm_sha256"], proof["vm_sha256"])
        self.assertEqual(replay["stages"], [third, third])
        with patch.object(gen9, "CHECKOUT", gen9.PAGED), self.assertRaisesRegex(
            ValueError, "checkout rebuild receipt drift"
        ):
            gen9.check_checkout_lineage(producer)
        with patch.object(gen9, "CHECKOUT_SEED", gen9.PAGED), self.assertRaisesRegex(
            ValueError, "unrecognized Gen 10 checkout"
        ):
            gen9.build([], "", gen9.PAGED, None, None)

    def test_pinned_checkout_rejects_source_drift_before_emission(self):
        seed, vm = Mock(), Mock()
        seed.read_bytes.return_value = b"compiler"
        vm.read_bytes.return_value = b"vm"
        proof = json.loads(gen9.CHECKOUT.read_bytes())
        proof["vm_sha256"] = gen9.digest(b"vm")
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            gen9, "CHECKOUT_SHA256", gen9.digest(b"compiler")
        ), patch.object(gen9, "CHECKOUT") as receipt, patch.object(gen9, "check_checkout_lineage"):
            receipt.read_bytes.return_value = json.dumps(proof).encode()
            std = Path(tmp)
            for label, _ in proof["stages"][1]["closure"][:3]:
                (std / label[3:]).write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checkout self-rebuild source drift"):
                driver.rebuild(seed, vm, std, std / "out", self_rebuild=True)
            self.assertFalse((std / "out").exists())

    def test_changed_child_cannot_compile_or_publish(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(gen9, "_compile_snapshot") as compile:
            folder = Path(tmp)
            child = folder / "stage3.elf"
            child.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "rebuild child changed"):
                driver.build_child(child, [], "entry", None, folder, gen9.digest(b"original"))
            compile.assert_not_called()
            self.assertFalse((folder / "compiler.json").exists())

    def test_retained_ssa_requires_admission_and_matching_fingerprint(self):
        def run(argv, **kwargs):
            argv[2].write_text('{"value":{}}')

        product = {"artifact_id": "id", "callables": [{"semantic": "entry"}],
                   "source": {"selected_ssa_fingerprint": gen9.digest(b"original")}}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            gen9, "project_snapshot", return_value=(b"snapshot", [])
        ), patch.object(gen9.subprocess, "run", side_effect=run), patch.object(
            gen9, "package_native_vm_artifact", return_value=(product, {})
        ), patch.object(gen9, "artifact_digest", return_value=gen9.digest(b"changed")), patch.object(
            gen9.subprocess, "check_output"
        ) as admit, patch.object(gen9, "write_artifact", side_effect=lambda value, write, **kw: write(b"artifact")):
            output = Path(tmp) / "artifact.json"
            for identity, error in (("wrong", "did not admit"), ("id", "retained SSA")):
                admit.return_value = json.dumps({"status": "admitted", "artifact_id": identity})
                with self.assertRaisesRegex(ValueError, error):
                    gen9._compile_snapshot([("source", b"source")], "entry", b"compiler",
                                           "vm", output, "producer", None, retain_ssa=True)
                self.assertFalse(output.exists())

    def test_staged_artifact_integrity_and_exclusive_publication(self):
        def run(argv, **kwargs):
            argv[2].write_text('{"value":{}}')

        def serialize(value, write, *, sort_keys):
            self.assertTrue(sort_keys)
            write(b"first")
            write(b"second")

        def admit(argv, **kwargs):
            self.assertEqual(argv[-1].read_bytes(), b"firstsecond")
            if mutate:
                argv[-1].write_bytes(b"changed")
            return b'{"status":"admitted","artifact_id":"id"}'

        product = {"artifact_id": "id", "callables": [{"semantic": "entry"}]}
        with tempfile.TemporaryDirectory() as tmp, patch.object(
            gen9, "project_snapshot", return_value=(b"snapshot", [])
        ), patch.object(gen9.subprocess, "run", side_effect=run), patch.object(
            gen9, "package_native_vm_artifact", return_value=product
        ), patch.object(gen9, "write_artifact", side_effect=serialize), patch.object(
            gen9.subprocess, "check_output", side_effect=admit
        ):
            output = Path(tmp) / "artifact.json"
            args = ([("source", b"source")], "entry", b"compiler", "vm", output, "producer", None)
            mutate = True
            with self.assertRaisesRegex(ValueError, "changed during admission"):
                gen9._compile_snapshot(*args)
            self.assertFalse(output.exists())
            mutate = False
            receipt = gen9._compile_snapshot(*args)
            self.assertEqual(receipt["sha256"], gen9.digest(b"firstsecond"))
            output.write_bytes(b"existing")
            with self.assertRaises(FileExistsError):
                gen9._compile_snapshot(*args)
            self.assertEqual(output.read_bytes(), b"existing")

    def test_child_admission_precedes_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            child = folder / "stage3.elf"
            child.write_bytes(b"compiled")
            def run(argv, **kwargs):
                argv[2].write_text('{"value":{}}')
            product = {"artifact_id": "expected", "callables": [{"semantic": "entry"}]}
            with patch.object(gen9, "project_snapshot", return_value=(b"snapshot", [])), patch.object(
                gen9.subprocess, "run", side_effect=run
            ), patch.object(gen9, "package_native_vm_artifact", return_value=product), patch.object(
                gen9, "write_artifact", side_effect=lambda value, write, **kw: write(b"artifact")
            ), patch.object(gen9.subprocess, "check_output", return_value=b'{"status":"admitted","artifact_id":"wrong"}'):
                with self.assertRaisesRegex(ValueError, "did not admit"):
                    driver.build_child(child, [("source", b"source")], "entry", None, folder,
                                       gen9.digest(b"compiled"))
                self.assertFalse((folder / "compiler.json").exists())

    def test_checkout_constructor_adapter_pins(self):
        current = json.loads(gen9.CHECKOUT.with_name("constructor-gaps.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-128.json").read_bytes())
        self.assertEqual(current["vm_source"], prior["vm_source"])
        changed = [a[0] for a, b in zip(current["closure"], prior["closure"], strict=True)
                   if a != b]
        self.assertEqual(changed, ["29_emit.mncs"])
        self.assertEqual(current["closure"][29][1], current["emitter"]["closure"][-1][1])
        for result in (current, current["files"], current["emitter"]):
            self.assertEqual(result["parent"], gen9.CHECKOUT_SHA256)
        tools = gen9.ROOT / "tools"
        for path, pin in (
            ("native_image/link_standalone.sh", current["translation_unit"]),
            ("source_export/pins/translations", current["files"]["translation_unit"]),
            ("source_export/pins/objects", current["files"]["object_sha256"]),
        ):
            self.assertRegex(pin, r"^[0-9a-f]{64}$")
            self.assertIn(pin, (tools / path).read_text())

    def test_native_range_profiles_keep_distinct_targets_and_pins(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-ranges.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-gaps.json").read_bytes())
        self.assertEqual(report["parent"], gen9.CHECKOUT_SHA256)
        self.assertEqual(report["files"], prior["files"]["linked_sha256"])
        self.assertEqual(report["vm_source"], prior["vm_source"])
        self.assertEqual(report["closure"][:-2], prior["closure"][:-2])
        self.assertEqual(report["emitter_closure"][:-1], prior["emitter"]["closure"][:-1])
        self.assertEqual(report["closure"][-2][1], report["emitter_closure"][-1][1])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        for stage in ("project", "emitter"):
            base, proven = report["default"][stage], report["proven"][stage]
            self.assertEqual(proven["target"], base["target"] + "_proven")
            self.assertNotEqual(base["sha256"], proven["sha256"])
            if stage == "project":
                for profile in (base, proven):
                    self.assertIn(profile["translation_unit"], linker)
        cases = {case["name"]: case for case in report["cases"]}
        self.assertEqual(cases["chain"]["baseline_bytes"], 0)
        self.assertEqual(cases["tail"]["proven_bytes"] - cases["chain"]["proven_bytes"], 14)
        self.assertGreater(cases["tail"]["traps"], 0)
        self.assertEqual(cases["affine"]["traps"], 0)
        for name in ("boundary", "short_data", "overflow", "zero_divisor", "opaque_call"):
            self.assertGreater(cases[name]["traps"], 0)

    def test_digest_dual_replay_receipt(self):
        import hashlib
        report = json.loads(gen9.CHECKOUT.with_name("checkout-test-digest.json").read_bytes())
        tools = gen9.ROOT / "tools"
        self.assertEqual(report["driver_sha256"], hashlib.sha256(
            (tools / "test_vm_test_digest_app.py").read_bytes()).hexdigest())
        self.assertEqual(report["producer"]["vm_runner_source_sha256"], hashlib.sha256(
            (tools / "native_app_vm_runner.rs").read_bytes()).hexdigest())
        self.assertEqual(set(report["sources"]), {
            "mncs.test.digest", "mncs.test.assertions", "mncs.test.suite",
            "mncs.std.application.v1", "mncs.core.sequences.v1"})
        self.assertEqual(report["calls"], 7)
        self.assertEqual(sum(chunk["bytes"] for chunk in report["chunks"]),
                         report["application"]["artifact_bytes"])
        self.assertEqual([case["case_index"] for case in report["cases"]], [0, 1, 2])
        for case in report["cases"]:
            self.assertEqual(case["output_sha256"], case["stage0_output_sha256"])
            self.assertEqual(case["effect_operations"], ["structured_read", "structured_write"])
            self.assertEqual(case["effect_outcomes"], ["completed", "completed"])
        cli = report["native_cli_replay"]
        self.assertEqual(len(set(cli["output_sha256"])), 3)
        self.assertEqual((cli["missing_grant_exit"], cli["occupied_destination_exit"],
                          cli["invalid_request_exit"]), (2, 3, 4))

    def test_checkout_narrow_divmod_traps_and_signed_remainders(self):
        import hashlib
        report = json.loads(gen9.CHECKOUT.with_name("checkout-narrow-divmod.json").read_bytes())
        qualified = json.loads(gen9.CHECKOUT.with_name("checkout-qualification.json").read_bytes())
        for field in ("compiler", "vm", "host"):
            self.assertEqual(report[field], qualified[field])
        driver = (gen9.ROOT / "tools/check_divmod.py").read_bytes()
        self.assertEqual(report["driver"], hashlib.sha256(driver).hexdigest())
        self.assertEqual(len(report["cases"]), 4)
        for row, (ty, op) in zip(report["cases"], (("u32", "/"), ("i32", "/"),
                                                    ("u32", "%"), ("i32", "%")), strict=True):
            self.assertTrue(row["unguarded"])
            self.assertEqual(row["type"], ty)
            maximum = 4294967295 if ty == "u32" else 2147483647
            self.assertEqual(row["expression"], f"{maximum} {op} span == 1")
            first, *rest = row["checks"]
            instruction = "div" if op == "/" else "mod"
            self.assertEqual(first, [0, {"kind": "program_failure", "mode": "runtime-failure",
                                        "detail": f"integer {instruction} overflow or no value"}])
            expected = [[1, False], [2, op == "%"], [maximum, op == "/"]]
            if ty == "i32":
                expected.extend([[-1, False], [-2, op == "%"], [-2147483648, False]])
            self.assertEqual(rest, expected)

    def test_binary64_combined_project(self):
        staged = json.loads(gen9.CHECKOUT.with_name("constructor-binary64.json").read_bytes())
        report = json.loads(gen9.CHECKOUT.with_name("constructor-binary64-project.json").read_bytes())
        project = report["project"]
        self.assertEqual(project["parent"], gen9.CHECKOUT_SHA256)
        self.assertEqual(project["target"], "mncs:0.2:function:mncs.compiler.binary64_source.v1::construct_project")
        self.assertEqual(project["closure"], staged["source"]["closure"] + staged["emitter"]["closure"][2:]
                         + [["31_binary64_source.mncs", report["inputs"]["tools/native_image/binary64_source.mncs"]]])
        self.assertIn(project["translation_unit"], (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text())
        cases = [row for key, row in staged["cases"].items()
                 if key not in ("diamond_safe", "diamond_unknown", "swapped")]
        self.assertEqual(len(cases), 81)
        self.assertEqual(report["results"], dict(cases=len(cases), wrong_pins=len(cases),
            runs=sum(row["runs"] for row in cases), traps=sum(row["traps"] for row in cases),
            raw_parity=True, extra_rejections=7))

    def test_stream_image_closure(self):
        import build_full_image
        std = gen9.ROOT / "bootstrap/stdlib"
        original = dict(build_full_image.closure(std))
        stream = dict(build_full_image.closure(std, True))
        pins = {
            "05_decl.mncs": "eb3a74de4848ca27c0e7e330f74c6d1828241b3c113d2874200b68f6a684b038",
            "12_full_image.mncs": "280cf88ee4c09c33049ca226fc2ea7aa107e7490b1d7d43362c8dec313a7e23b",
            "09_vm_emit.mncs": "438be63385a7484b911515236e14ab601fed0dd358dbae5f725790030a2679db",
        }
        self.assertEqual({k: gen9.digest(stream[k]) for k in original if original[k] != stream[k]}, pins)

    def test_binary64_constructor_profiles_and_guards(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-binary64.json").read_bytes())
        combined = json.loads(gen9.CHECKOUT.with_name("constructor-binary64-project.json").read_bytes())
        # Preserve the exact historical two-stage receipt, including its builder.
        self.assertEqual(combined["inputs"]["evidence/gen10-native/constructor-binary64.json"],
                         gen9.digest(gen9.CHECKOUT.with_name("constructor-binary64.json").read_bytes()))
        self.assertIn("tools/build_full_image.py", combined["inputs"])
        current = json.loads(gen9.CHECKOUT.with_name("constructor-row-index.json").read_bytes())
        successor = json.loads(gen9.CHECKOUT.with_name("binary64-magnitude.json").read_bytes())

        # Recover both inputs retired by the raw_source migration. They are
        # historical data only and never run or installed by this test.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            checker = "tools/native_image/check_binary64.py"
            (root / checker).parent.mkdir(parents=True)
            (root / checker).write_bytes((gen9.ROOT / checker).read_bytes())
            subprocess.run(["git", "apply", "--unidiff-zero",
                            gen9.CHECKOUT.with_name("binary64-check-parent.patch")],
                           cwd=root, check=True)
            historical = {path: (root / path).read_bytes()
                          for path in (checker, "tools/compile_sources.sh")}

        def magnitude_input(path):
            if path in historical:
                return historical[path]
            data = (gen9.ROOT / path).read_bytes()
            if path == "tools/build_full_image.py":
                # Restore the builder used by the entry-only and cold range receipts.
                data = historical_buffered_builder(data)
                begin = data.index(b"def source_adapter_closure(")
                end = data.index(b"def main():", begin)
                data = data[:begin] + data[end:]
                begin = data.index(b"        if args.sources and not args.binary64:")
                end = data.index(b"    if args.prove_ranges:", begin)
                data = data[:begin] + b"        files = closure(args.stdlib, args.sources)\n" + data[end:]
                for edit in (b"from bootstrap_gen9 import use_transport\n",
                             b'    parser.add_argument("--transport", type=Path, help="require a complete verified source-built helper directory")\n',
                             b"use_transport(args.transport), "):
                    self.assertEqual(data.count(edit), 1)
                    data = data.replace(edit, b"")
                self.assertEqual(gen9.digest(data), "ab664465fcdc14f8cebf8bcb0b29d7b8492a235c4edcad4dd3f0cc38b2bce387")
                # The historical builder predates the stream result overlay.
                overlay = (b'        from bootstrap_sources import apply_delta\n'
                           b'        files = apply_delta(files, (ROOT / "bootstrap/gen10/stream-intent.patch").read_bytes())\n'
                           b'        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-literals.patch").read_bytes())\n'
                           b'        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-slots.patch").read_bytes())\n'
                           b'        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-frame.patch").read_bytes())\n'
                           b'        files = apply_delta(files, (ROOT / "bootstrap/gen10/compact-fields.patch").read_bytes())\n')
                self.assertEqual(data.count(overlay), 1)
                data = data.replace(overlay, b"")
                start = data.index(b"    if gen9.digest(binary) == gen9.PROVIDER_STACK_SHA256:")
                end = data.index(b"    elif gen9.digest(binary) == gen9.SUBNORMAL_SHA256:", start)
                data = data[:start] + data[end:].replace(b"    elif ", b"    if ", 1)
            return data

        for path, pin in successor["inputs"].items():
            self.assertEqual(gen9.digest(magnitude_input(path)), pin, path)
        # Recover all historical source bytes before checking the original
        # pins. This also works from a shallow checkout without parent commits.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pins = {**report["inputs"], **combined["inputs"], **current["inputs"]}
            for path in pins:
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(magnitude_input(path))
            subprocess.run(["git", "apply", "--unidiff-zero",
                            gen9.CHECKOUT.with_name("binary64-parent.patch")], cwd=root, check=True)
            for path, pin in pins.items():
                self.assertEqual(gen9.digest((root / path).read_bytes()), pin, path)
            builder = (root / "tools/build_full_image.py").read_bytes()
            old_emitter = (root / "tools/native_image/binary64.mncs").read_bytes()
        # Remove the row-index producer branch for the earlier combined build.
        start = builder.index(b"    if gen9.digest(binary) == gen9.ROW_INDEX_SHA256:")
        stop = builder.index(b"    elif gen9.digest(binary) == gen9.CHECKOUT_SHA256:", start)
        prior = builder[:start] + builder[stop:].replace(b"    elif ", b"    if ", 1)
        self.assertEqual(gen9.digest(prior), combined["inputs"]["tools/build_full_image.py"])
        memory = json.loads(gen9.CHECKOUT.with_name("row-index-memory.json").read_bytes())
        self.assertEqual(current["parent"], gen9.ROW_INDEX_SHA256)
        self.assertEqual(current["closure"], memory["project_closure"])
        self.assertEqual(current["wire_sha256"], memory["project"]["output_sha256"])
        self.assertEqual(current["target"], memory["project_target"])
        self.assertEqual(current["counts"]["instruction_count"], 95596)
        files = report["source"]
        default = report["default"]
        emitter = report["emitter"]
        self.assertEqual(default["closure"], files["closure"])
        self.assertNotEqual(default["files"], files["files"])
        self.assertTrue(files["target"].endswith("::compile_binary64"))
        self.assertTrue(default["target"].endswith("::compile_sources"))
        self.assertTrue(emitter["target"].endswith("binary64.v1::emit"))
        for stage in (files, default, emitter):
            self.assertEqual(stage["parent"], gen9.CHECKOUT_SHA256)
        for stage in (files, default):
            for name, key in [("source_export/pins/translations", "translation_unit"),
                              ("source_export/pins/objects", "file_object")]:
                self.assertIn(stage[key], (gen9.ROOT / "tools" / name).read_text())
        for name in ("full_image", "source_image"):
            path = gen9.ROOT / "src/compiler" / (name + ".mncs")
            pin, = [v for k, v in files["closure"] if k[3:] == path.name]
            self.assertEqual(gen9.digest(path.read_bytes()), pin)
        self.assertEqual(emitter["closure"][-1], ["30_binary64.mncs",
                         gen9.digest(old_emitter)])
        child = successor["emitter"]
        self.assertEqual(child["parent"], gen9.SUBNORMAL_SHA256)
        self.assertEqual(successor["checkout"]["parent"], gen9.CHECKOUT_SHA256)
        self.assertEqual(child["sha256"], successor["checkout"]["sha256"])
        self.assertEqual(child["closure"], successor["checkout"]["closure"])
        self.assertEqual(child["closure"][-1], ["30_binary64.mncs",
                         successor["inputs"]["tools/native_image/binary64.mncs"]])
        self.assertEqual({k: v["guards"] for k, v in successor["cases"].items()},
                         dict(unit_scale=3, unit_divisor=3, large_product=2, large_quotient=3,
                              unit_product=3, unrelated_ratio=4))
        cases = report["cases"]
        self.assertFalse(cases.keys() & successor["cases"].keys())
        rows = dict(list(cases.items())[:3])
        rows.update(successor["cases"])
        rows.update(cases)
        self.assertEqual(gen9.digest((json.dumps(rows, indent=2) + "\n").encode()),
                         successor["direct_and_raw"])
        self.assertEqual(sum(v["runs"] for v in rows.values()), 12641)
        self.assertEqual(sum(v["traps"] for v in rows.values()), 2675)
        project = successor["project"]
        self.assertEqual(project["parent"], child["parent"])
        self.assertEqual(project["target"], combined["project"]["target"])
        self.assertIn(project["translation_unit"], (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text())
        self.assertEqual(project["closure"][-len(child["closure"])+1:-1], child["closure"][2:])
        self.assertEqual(project["closure"][-1], ["31_binary64_source.mncs",
                         successor["inputs"]["tools/native_image/binary64_source.mncs"]])
        replay = [v for k, v in rows.items() if k not in ("diamond_safe", "diamond_unknown", "swapped")]
        self.assertEqual(successor["results"], dict(cases=len(replay), wrong_pins=len(replay),
            runs=sum(v["runs"] for v in replay), traps=sum(v["traps"] for v in replay),
            raw_parity=True, extra_rejections=7))
        matrix = {}
        for predicate in range(6):
            for reverse in (0, 1):
                for yes in (0, 1):
                    for negative in (0, 1):
                        key = f"guard_{predicate}_{reverse}_{yes}" + ("_negative" if negative else "")
                        if predicate < 2:
                            safe = yes == (predicate == 0)
                        else:
                            safe = yes == ((predicate >= 4) ^ reverse ^ negative)
                        matrix[key] = 1 if safe else 2
                        self.assertEqual(cases[key]["runs"], 80)
        self.assertEqual({k: v["guards"] for k, v in cases.items()},
                         dict(add=3, sub=3, mul=3, div=3, half=1, scale=1, cancel=1,
                              chain=3, ratio=2, reciprocal=2, constant=0,
                              equal=2, unequal=2, less=2, at_most=2, greater=2, at_least=2,
                              minimum=2, guarded=1, reversed=1, eager=2, foreign=3, tiny=2,
                              invert=1, computed=3, lazy=1, fallthrough=1, unguarded_join=2,
                              guarded_join=2, branch_foreign=3, lazy_overflow=2, branch_bool=2,
                              nested=2, diamond_safe=1, diamond_unknown=2, swapped=1, **matrix))
        self.assertEqual(sum(v["runs"] for v in cases.values()), 10961)
        self.assertEqual(sum(v["traps"] for v in cases.values()), 2010)
        for key in ("lazy", "fallthrough", "diamond_safe", "swapped"):
            self.assertEqual((cases[key]["runs"], cases[key]["traps"]), (80, 3))
        for key in ("eager", "unguarded_join", "diamond_unknown"):
            self.assertEqual((cases[key]["runs"], cases[key]["traps"]), (80, 7))
        self.assertIn("compact pair passed", report["default_regression"])

    def test_native_surviving_operands(self):
        folder = gen9.SUBNORMAL.parent
        report = json.loads((folder / "constructor-operands.json").read_bytes())
        prior = json.loads((folder / "constructor-intervals.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.constructor-operands/1")
        self.assertEqual(set(report["inputs"]), {
            "tools/native_image/emit.mncs", "tools/native_image/check_ranges.py",
            "tests/fixtures/native_operands.mncs", "evidence/gen10-native/constructor-intervals.json",
        })
        for key in ("files", "returns"):
            self.assertEqual(report[key], prior[key])
        self.assertEqual(report["default"]["closure"], report["proven"]["closure"])
        pins = {
            "05_decl.mncs": "eb3a74de4848ca27c0e7e330f74c6d1828241b3c113d2874200b68f6a684b038",
            "12_full_image.mncs": "280cf88ee4c09c33049ca226fc2ea7aa107e7490b1d7d43362c8dec313a7e23b",
            "09_vm_emit.mncs": "438be63385a7484b911515236e14ab601fed0dd358dbae5f725790030a2679db",
            "29_emit.mncs": report["inputs"]["tools/native_image/emit.mncs"],
        }
        for kind in ("default", "proven", "project"):
            self.assertEqual(report[kind]["parent"], gen9.PROVIDER_STACK_SHA256)
            self.assertEqual(report[kind]["target"], prior[kind]["target"])
            self.assertEqual(report[kind]["closure"], [[label, pins.get(label, pin)]
                                                      for label, pin in prior[kind]["closure"]])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)
        self.assertEqual(report["sweeps"], ["threshold comparisons 1340", *prior["sweeps"][1:]])
        controls = dict(div_survivor=(14, 24), mod_survivor=(14, 24), div_numerator=(0, 47),
                        div_stronger=(0, 48), sub_index=(20, 560), sub_variable=(20, 623),
                        sub_limit=(0, 560), sub_wrap=(0, 560), sub_clamp=(0, 560), sub_floor=(14, 120),
                        add_left=(14, 72), add_right=(14, 72), add_limit=(0, 96), add_clamp=(0, 72),
                        add_wrap=(0, 72), double_bound=(13, 208), mul_left=(13, 294), mul_right=(13, 294),
                        mul_limit=(0, 368), mul_zero=(0, 247), square_bound=(13, 464),
                        square_wrap=(0, 464), square_clamp=(0, 464), div_branch=(14, 24), div_join=(0, 24))
        for name, (saved, traps) in controls.items():
            rows = [r for r in report["cases"] if r["name"] == name]
            self.assertEqual([r["profile"] for r in rows], [0, 1], name)
            for row in rows:
                self.assertEqual((row["runs"], row["traps"]), (704, traps), name)
                self.assertEqual(row["baseline"] - row["proven"], saved, name)
        self.assertEqual([r for r in report["cases"] if r["name"] not in controls], prior["cases"])

    def test_native_successor_intervals(self):
        folder = gen9.SUBNORMAL.parent
        report = json.loads((folder / "constructor-intervals.json").read_bytes())
        self.assertEqual(report["schema"], "mncs.compiler.constructor-intervals/1")
        captures = json.loads((folder / "constructor-captures.json").read_bytes())
        self.assertEqual(report["files"], captures["files"])
        self.assertEqual(report["default"]["closure"], report["proven"]["closure"])
        for kind, key in (("project", "closure"), ("proven", "emitter_closure")):
            stage = report[kind]
            self.assertEqual(stage["parent"], gen9.PROVIDER_STACK_SHA256)
            self.assertEqual(stage["closure"], [[label, report["inputs"]["tools/native_image/emit.mncs"]
                                               if label == "29_emit.mncs" else pin]
                                              for label, pin in captures[key]])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)
        self.assertEqual(report["sweeps"], ["threshold comparisons 1260", "branch comparisons 1296",
                                            "branch comparisons 1296", "divisor comparisons 756",
                                            "residue comparisons 1292"])
        controls = dict(equal=(20, 0), not_equal=(20, 0), equal_limit=(0, 20),
                        intersection=(20, 0), exclude_low=(14, 0), exclude_high=(14, 0),
                        hole=(0, 20), joined_eq=(0, 408), checked_sub=(20, 462),
                        saturating_sub=(20, 0), wrapping_sub=(0, 428), checked_add=(14, 60),
                        saturating_add=(14, 0), wrapping_add=(0, 60), checked_mul=(14, 242),
                        saturating_mul=(14, 0), wrapping_mul=(0, 20), self_sub=(34, 0))
        for name, (saved, traps) in controls.items():
            rows = [r for r in report["cases"] if r["name"] == name]
            self.assertEqual([r["profile"] for r in rows], [0] if name == "exclude_high" else [0, 1])
            for row in rows:
                self.assertEqual((row["runs"], row["traps"]), (528, traps), name)
                self.assertEqual(row["baseline"] - row["proven"], saved, name)
        prior = json.loads((folder / "constructor-residues.json").read_bytes())["cases"]
        # Only the second check changes. The checked subtraction can still fail.
        for row in prior:
            if row["name"] in ("under", "unknown_arm"):
                row["proven"] -= 20
        self.assertEqual([r for r in report["cases"] if r["name"] not in controls], prior)

    def test_native_remainder_quotient_budget(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-residues.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-divisors.json").read_bytes())
        for key in ("parent", "files", "vm_source"):
            self.assertEqual(report[key], prior[key])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)
        source = json.loads(gen9.CHECKOUT.with_name("constructor-binary64.json").read_bytes())["source"]["closure"]
        edges = json.loads(gen9.CHECKOUT.with_name("constructor-edges.json").read_bytes())
        for key in ("closure", "emitter_closure"):
            expected = edges[key]
            if key == "closure":
                expected[:len(source)] = source
            self.assertEqual(report[key], [[name, report["inputs"]["tools/native_image/emit.mncs"]]
                                           if name == "29_emit.mncs" else [name, pin]
                                           for name, pin in expected])
        self.assertEqual(report["residue_comparisons"], 323 * 4)
        self.assertEqual(report["additional_comparisons"], prior["additional_comparisons"] + 323 * 4)
        controls = dict(offset=(62, 0), short=(42, 84), under=(28, 84), buckets=(34, 0),
                        small=(14, 79), maximum=(20, 0), wide=(0, 90))
        self.assertEqual([r for r in report["cases"] if r["name"] not in controls], prior["cases"])
        for name, (saved, traps) in controls.items():
            rows = [r for r in report["cases"] if r["name"] == name]
            profiles = [0] if name in ("maximum", "wide") else [0, 1]
            self.assertEqual([r["profile"] for r in rows], profiles)
            for row in rows:
                self.assertEqual(row["baseline"] - row["proven"], saved)
                self.assertEqual((row["runs"], row["traps"]), (353, traps))

    def test_native_divisor_guards_and_successor_bounds(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-divisors.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-edges.json").read_bytes())
        for field in ("parent", "files", "vm_source"):
            self.assertEqual(report[field], prior[field])
        current = json.loads(gen9.CHECKOUT.with_name("constructor-residues.json").read_bytes())
        self.assertEqual(current["prior_replay"], report["qualification"])
        self.assertEqual(current["returns"], report["returns"])
        latest = json.loads(gen9.CHECKOUT.with_name("constructor-literals.json").read_bytes())
        self.assertEqual(set(latest["inputs"]), {
            "tools/native_image/emit.mncs", "tools/native_image/check_returns.py",
            "tests/fixtures/native_literal_gap.mncs", "evidence/gen10-native/constructor-residues.json",
        })
        self.assertEqual(latest["before"], current["inputs"]["tools/native_image/emit.mncs"])
        captures = json.loads(gen9.CHECKOUT.with_name("constructor-captures.json").read_bytes())
        self.assertEqual(set(captures["inputs"]), {
            "tools/native_image/emit.mncs", "tools/native_image/check_returns.py",
            "tests/fixtures/native_capture_gap.mncs", "evidence/gen10-native/constructor-literals.json",
        })
        self.assertEqual(captures["before"], latest["inputs"]["tools/native_image/emit.mncs"])
        intervals = json.loads(gen9.CHECKOUT.with_name("constructor-intervals.json").read_bytes())
        self.assertEqual(set(intervals["inputs"]), {
            "tools/native_image/emit.mncs", "tools/native_image/check_ranges.py",
            "tests/fixtures/native_intervals.mncs", "evidence/gen10-native/constructor-captures.json",
        })
        operands = json.loads(gen9.CHECKOUT.with_name("constructor-operands.json").read_bytes())
        for path, expected in {**report["inputs"], **current["inputs"], **latest["inputs"],
                               **captures["inputs"], **intervals["inputs"], **operands["inputs"]}.items():
            self.assertEqual(gen9.digest((gen9.ROOT / path).read_bytes()), expected)
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)
        self.assertEqual(report["divisor_comparisons"], 756)
        self.assertEqual(report["additional_comparisons"], 1260 + 1728 + 756)
        controls = dict(self_div=(20, 15), self_mod=(20, 15), limited_div=(20, 15),
                        limited_mod=(20, 15), zero_divisor=(20, 90), edge_div=(0, 21),
                        edge_mod=(0, 121), preserved=(48, 0))
        for name, (saved, traps) in controls.items():
            rows = [row for row in report["cases"] if row["name"] == name]
            self.assertCountEqual([row["profile"] for row in rows], [0, 1])
            for row in rows:
                self.assertEqual(row["baseline"] - row["proven"], saved)
                self.assertEqual((row["runs"], row["traps"]), (353, traps))

    def test_literal_gap_preserves_live_snapshots_and_range_qualification(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-literals.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-residues.json").read_bytes())
        for key in ("parent", "files", "vm_source", "qualification"):
            self.assertEqual(report[key], prior[key])
        for key in ("closure", "emitter_closure"):
            expected = [
                [name, report["inputs"]["tools/native_image/emit.mncs"] if name == "29_emit.mncs" else pin]
                for name, pin in prior[key]
            ]
            self.assertEqual(report[key], expected)
        self.assertEqual(report["prior_returns"], prior["returns"])
        self.assertEqual(report["formats"], ["standard", "compact"])
        self.assertEqual(report["literal_gap"]["comparisons_per_execution"], 737)
        self.assertEqual(report["literal_gap"]["short_inputs"], 16)
        self.assertEqual(report["literal_full"]["refused"], [True, True])
        self.assertEqual(report["literal_gap"]["elf"],
                         "fb494a9b6783f6b820ee9a382a9ada8e462f3b9e4a664cbf12274c1b8ad747de")
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)

    def test_nested_capture_gap_and_live_frame_refusal(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-captures.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-literals.json").read_bytes())
        for key in ("parent", "files", "vm_source", "qualification", "formats"):
            self.assertEqual(report[key], prior[key])
        self.assertEqual(report["prior_returns"], prior["returns"])
        self.assertEqual(report["baseline"], prior["default"])
        self.assertEqual(report["stdlib"], "00f7dc8e89f3f207f3badaa07b3035a5c66ef206")
        changes = {
            "29_emit.mncs": report["inputs"]["tools/native_image/emit.mncs"],
            "01_utf8_scalar.mncs": "4c2f325ecbf30625ac5d2fb4f1e37339aa521aace60190fea18a4e23eba1f775",
            "02_text_utf8.mncs": "e4bf88a93f6851b3fdb3a4a5a82f3476422b64443bd127955735fba6cc5a6c25",
        }
        for key in ("closure", "emitter_closure"):
            expected = [[name, changes.get(name, pin)] for name, pin in prior[key]]
            self.assertEqual(report[key], expected)
        for case in ("capture_record", "capture_rows"):
            self.assertEqual(report[case]["refused"], [False, False])
            self.assertEqual(report[case]["comparisons_per_execution"], 737)
            self.assertEqual(report[case]["short_inputs"], 16)
        self.assertEqual(report["capture_full"]["refused"], [True, True])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        self.assertIn(report["project"]["translation_unit"], linker)

    def test_forward_range_transfer_pins_and_controls(self):
        report = json.loads(gen9.CHECKOUT.with_name("constructor-edges.json").read_bytes())
        prior = json.loads(gen9.CHECKOUT.with_name("constructor-ranges.json").read_bytes())
        for field in ("parent", "files", "vm_source"):
            self.assertEqual(report[field], prior[field])
        for key in ("closure", "emitter_closure"):
            changed = [a[0] for a, b in zip(report[key], prior[key], strict=True) if a != b]
            self.assertEqual(changed, ["29_emit.mncs"])
        self.assertEqual(report["closure"][29], report["emitter_closure"][-1])
        linker = (gen9.ROOT / "tools/native_image/link_standalone.sh").read_text()
        for mode in ("default", "proven"):
            self.assertIn(report[mode]["project"]["translation_unit"], linker)
            for stage in ("project", "emitter"):
                self.assertEqual(report[mode][stage]["target"], prior[mode][stage]["target"])
        self.assertEqual(report["branch_comparisons"], 1728)
        for name, saved in dict(guarded=20, reversed=20, floor_guard=14,
                                across=20, inclusive=0, rejoined=0).items():
            rows = [c for c in report["cases"] if c["name"] == name]
            self.assertCountEqual([c["profile"] for c in rows], ["wide", "compact"])
            for c in rows:
                self.assertEqual(c["baseline_bytes"] - c["proven_bytes"], saved)
                if saved == 0 or name == "across":
                    self.assertGreater(c["traps"], 0)

    def test_renewal_matches_all_pinned_transport_outputs(self):
        renewal = json.loads(gen9.CHECKOUT.with_name("transport-renewal.json").read_bytes())
        self.assertEqual(set(renewal), set(gen9.TRANSPORT_TOOLS))
        qualification = json.loads(gen9.CHECKOUT.with_name("checkout-qualification.json").read_bytes())
        self.assertEqual(qualification["compiler"], gen9.CHECKOUT_SHA256)
        self.assertEqual(set(qualification["renewed_helpers"]), set(renewal))
        for name, result in renewal.items():
            with self.subTest(name=name):
                reference = json.loads(gen9.RECEIPT.with_name(name + ".json").read_bytes())
                self.assertEqual(result["compiler_sha256"], gen9.PAGED_SHA256)
                for field in ("target", "closure", "c_sha256", "elf_sha256"):
                    self.assertEqual(result[field], reference[field])
        for name in ("discovery.json", "function_span.json"):
            paged = json.loads(gen9.PAGED.with_name(name).read_bytes())
            child = json.loads(gen9.CHECKOUT.with_name("checkout-" + name).read_bytes())
            self.assertEqual(paged["compiler_sha256"], gen9.PAGED_SHA256)
            self.assertEqual(child["compiler_sha256"], gen9.CHECKOUT_SHA256)
            for field in ("target", "closure", "elf_sha256"):
                self.assertEqual(child[field], paged[field])

    def test_published_fixed_point(self):
        original = json.loads(gen9.DIVMOD.read_bytes())
        replay = json.loads(gen9.DIVMOD.with_name("divmod-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.divmod-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.DIVMOD_RECEIPT_SHA256)
        self.assertEqual(gen9.digest(gen9.DIVMOD.read_bytes()), replay["base"])
        self.assertEqual(replay["vm_sha256"], original["vm_sha256"])
        self.assertEqual(replay["stages"], [original["stages"][1]] * 2)
        for stage in replay["stages"]:
            self.assertEqual(stage["compiler_sha256"], gen9.DIVMOD_SHA256)
            self.assertEqual(stage["elf_sha256"], gen9.DIVMOD_SHA256)

    def test_paged_index_lineage_and_fixed_point(self):
        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_paged_lineage(producer)
        parent = json.loads(gen9.DIVMOD.read_bytes())["stages"][1]
        proof = json.loads(gen9.PAGED.read_bytes())
        first, second = proof["stages"]
        self.assertEqual(first["compiler_sha256"], gen9.DIVMOD_SHA256)
        self.assertEqual(proof["base"], gen9.DIVMOD_RECEIPT_SHA256)
        self.assertEqual([name for name, _ in first["closure"]],
                         [name for name, _ in parent["closure"]])
        self.assertEqual([name for name, digest in first["closure"]
                          if dict(parent["closure"])[name] != digest],
                         ["05_decl.mncs", "07_ssa.mncs"])
        replay = json.loads(gen9.PAGED.with_name("paged-index-self-rebuild.json").read_bytes())
        self.assertEqual(replay["schema"], "mncs.compiler.paged-index-self-rebuild/1")
        self.assertEqual(replay["base"], gen9.PAGED_RECEIPT_SHA256)
        self.assertEqual(replay["vm_sha256"], proof["vm_sha256"])
        self.assertEqual(replay["stages"], [second, second])

    def test_paged_index_cannot_substitute_parent(self):
        with patch.object(gen9, "PAGED", gen9.DIVMOD):
            with self.assertRaisesRegex(ValueError, "paged-index rebuild receipt drift"):
                producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
                gen9.check_paged_lineage(producer)
        with patch.object(gen9, "PAGED_SEED", gen9.DIVMOD):
            with self.assertRaisesRegex(ValueError, "unrecognized Gen 10 paged-index"):
                gen9.build([], "", gen9.DIVMOD, None, None)

    def test_untrusted_producer(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            seed = root / "compiler"
            seed.write_bytes(b"unknown")
            with self.assertRaisesRegex(ValueError, "expected pinned Gen 10"):
                driver.rebuild(seed, root / "vm", root, root / "work", self_rebuild=True)
            self.assertFalse((root / "work").exists())

    def test_vm_and_closure_before_build(self):
        seed, vm = Mock(), Mock()
        seed.read_bytes.return_value = b"test seed"
        vm.read_bytes.return_value = b"wrong vm"
        with patch.object(gen9, "check_rebuild"), patch.object(
            gen9, "DIVMOD_SHA256", gen9.digest(b"test seed")
        ), patch.object(driver, "sources_for", return_value=[("different", b"")]) as sources:
            with self.assertRaisesRegex(ValueError, "expected pinned VM"):
                driver.self_inputs(seed, vm, None)
            sources.assert_not_called()
            proof = json.loads(gen9.DIVMOD.read_bytes())
            proof["vm_sha256"] = gen9.digest(b"wrong vm")
            with patch.object(gen9, "DIVMOD") as receipt:
                receipt.read_bytes.return_value = json.dumps(proof).encode()
                with self.assertRaisesRegex(ValueError, "source drift"):
                    driver.self_inputs(seed, vm, None)

    @patch("builtins.print", new=lambda *args, **kwargs: None)
    def test_stage_drift_prevents_publication(self):
        proof = json.loads(gen9.DIVMOD.read_bytes())
        expected = proof["stages"][1]
        emitted = {k: expected[k] for k in ("c_sha256", "elf_sha256")}
        artifact = {k: v for k, v in expected.items() if k not in emitted}
        for field in expected:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                work = Path(directory) / "work"
                product, binary = artifact.copy(), emitted.copy()
                (binary if field in binary else product)[field] = "drift"
                with patch.object(driver, "self_inputs", return_value=(proof, [], expected)), \
                     patch.object(gen9, "build", side_effect=[artifact.copy(), product]) as build, \
                     patch.object(driver, "emit", side_effect=[emitted, binary]) as emit, \
                     self.assertRaisesRegex(ValueError, "drift"):
                    driver.rebuild(Path("seed"), None, None, work, self_rebuild=True)
                self.assertEqual(build.call_args_list[1].args[2], work / "first/stage3.elf")
                self.assertEqual(emit.call_count, 2 if field in emitted else 1)
                self.assertFalse((work / "second/receipt.json").exists())
                self.assertFalse((work / "proof.json").exists())


if __name__ == "__main__":
    unittest.main()
