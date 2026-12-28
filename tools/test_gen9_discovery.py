"""Native discovery and selected-product controls. No reference compiler entry."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen9_discovery as frontend
from gen9_provider import Gen9Provider, ProviderError

ROOT = frontend.ROOT
VM = Path(os.environ.get("MNCS_VM", ROOT.parent / "mncs-vm/target/release/mncs-vm"))
STD = Path(os.environ.get("MNCS_STDLIB_ROOT", ROOT.parent / "mncs-stdlib")) / "library/std"


class PagedScanners(unittest.TestCase):
    def test_untrusted_paged_parent_never_falls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            seed = Path(tmp) / "paged-index.elf"
            seed.write_bytes(b"not a compiler")
            with patch.object(frontend.gen9, "PAGED_SEED", seed), patch.object(
                frontend.gen9, "build", side_effect=AssertionError
            ), self.assertRaisesRegex(ValueError, "Gen 10 scanner producer"):
                frontend.materialize(VM, STD, seed=seed)

    @unittest.skipUnless(frontend.gen9.PAGED_SEED.is_file() and VM.is_file() and STD.is_dir(),
                         "paged-index compiler, VM and standard library required")
    def test_current_scanners_use_separate_gen10_executables(self):
        with patch.object(frontend, "SCANNER_SEED", None), patch.object(
            frontend, "SEED", frontend.gen9.PAGED_SEED
        ):
            for name, binary in (("discovery", "discover"), ("function_span", "function_span")):
                proof = json.loads(frontend.gen9.PAGED.with_name(name + ".json").read_bytes())
                exe = frontend.materialize_scanner(VM, STD, frontend.PROOF.with_name(name + ".json"),
                                                   binary, proof["target"])
                self.assertEqual(exe.parent, frontend.gen9.PAGED_SEED.parent)
                self.assertEqual(frontend.gen9.digest(exe.read_bytes()), proof["elf_sha256"])


@unittest.skipUnless(frontend.SEED.is_file() and VM.is_file(), "Gen 9 and VM required")
class Discovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = frontend.materialize(VM, STD)

    @unittest.skipUnless(frontend.SCANNER_SEED.is_file(), "historical compiler required")
    def test_legacy_scanners_keep_pins_and_strict_framing(self):
        import subprocess

        for name, binary in (("discovery", "discover"), ("function_span", "function_span")):
            receipt = frontend.PROOF.with_name(name + ".json")
            proof = json.loads(receipt.read_bytes())
            exe = frontend.materialize_scanner(VM, STD, receipt, binary, proof["target"],
                                               seed=frontend.SCANNER_SEED)
            self.assertEqual(frontend.gen9.digest(exe.read_bytes()), proof["elf_sha256"])
            if name == "discovery":
                raw = b"mncs 0.18; module a; fn value() -> (r:u64) { return 1; }"
                frontend.scan_pages(raw, exe)
                with self.assertRaises(subprocess.CalledProcessError):
                    frontend.scan_pages(raw, exe, b"\x00")

    def test_cross_page_and_trivia(self):
        prefix = b"mncs 0.18; module tests.check; use mncs.test.assertions; // test fake() {}\n"
        raw = prefix.ljust(1022) + b"test x() -> (r:u64) {return 42;} /* test y() */"
        inventory, lowered = frontend.discover(raw, self.exe)
        self.assertEqual(lowered, raw.replace(b"test x", b"fn   x"))
        self.assertEqual(inventory["imports"], ["mncs.test.assertions"])
        self.assertEqual([item["name"] for item in inventory["declarations"]], ["x"])
        self.assertEqual(inventory["declarations"][0]["body"], raw.index(b"return"))

    def test_source_map_byte_columns_and_forward_anchors(self):
        prefix = b"mncs 0.18; module a; fn first() {}\r\n"
        raw = prefix.ljust(1021) + "/*é*/ fn next_fn() {\n /*π*/ return 1; }".encode()
        locations = {}
        inventory, _ = frontend.discover(raw, self.exe, locations=locations)
        self.assertEqual(len(locations), 4)
        for item in inventory["declarations"]:
            self.assertNotIn("body_pos", item)
            self.assertNotIn("declaration_pos", item)
            for at in (item["start"], item["body"]):
                self.assertEqual(locations[at], dict(offset=at, line=raw.count(b"\n", 0, at) + 1,
                                                     column=at - raw.rfind(b"\n", 0, at)))

    def test_bounds_and_malformed_tests(self):
        for tail in (b"test x(a:u64) {}", b"test x() {", b"test x() {} test x() {}", b"\xff"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                frontend.discover(b"mncs 0.18; module a; "+tail, self.exe)

    def test_native_name_scope_and_cross_page_duplicates(self):
        prefix = b"mncs 0.18; module a; use alpha; "
        raw = prefix.ljust(1017) + b"test alpha() {} fn alphb() {}"
        inventory, _ = frontend.discover(raw, self.exe)
        self.assertEqual([d["name"] for d in inventory["declarations"]], ["alpha", "alphb"])
        with self.assertRaisesRegex(ValueError, "discovery refused"):
            frontend.discover(raw + b" fn alpha() {}", self.exe)

    def test_original_declaration_invalidates_cache(self):
        provider = Gen9Provider(VM, STD)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"input.mncs"
            request = dict(schema_version=provider.request_schema, source=str(source),
                           target="mncs:0.2:function:a::value")
            cache = Path(tmp)/"cache"
            raw = b"mncs 0.18; module a; fn   value() -> (r:u64) {return 42;}"
            source.write_bytes(raw)
            first = provider.emit(request, cache)
            self.assertTrue(provider.emit(request, cache)["cache_reused"])
            source.write_bytes(raw.replace(b"fn  ", b"test"))
            second = provider.emit(request, cache)
            self.assertFalse(second["cache_reused"])
            self.assertNotEqual(first["artifact"]["identity"], second["artifact"]["identity"])
            path = cache / second["artifact"]["address"]
            self.assertNotIn(b"stage0-host-execution-lock", path.read_bytes())
            path.write_bytes(b"broken")
            self.assertFalse(provider.emit(request, cache)["cache_reused"])
            self.assertEqual(json.loads(path.read_bytes())["artifact_id"], second["artifact"]["identity"])
            with self.assertRaises(ProviderError):
                provider.emit(dict(request, target="mncs:0.2:function:a::absent"), cache)

    def test_vm_rejects_wrong_test_identity_then_accepts_original(self):
        import subprocess
        provider = Gen9Provider(VM, STD)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)/"sample.mncs"
            source.write_bytes(b"mncs 0.18; module a; test value() -> (r:u64) {return 42;}")
            result = provider.emit(dict(schema_version=provider.request_schema, source=str(source),
                                        target="mncs:0.2:function:a::value"), Path(tmp)/"cache")
            artifact = Path(result["cache"])/result["artifact"]["address"]
            binding = json.loads(artifact.read_bytes())["callables"][0]["test_binding"]
            ref = {k: v for k, v in binding.items() if k.endswith("_identity")}
            ref["artifact_identity"] = result["artifact"]["identity"]
            def frame(i, signature):
                return json.dumps(dict(schema_version="mncs.vm.session/1", id=i,
                    callable_reference=dict(ref, signature_identity=signature),
                    request=dict(schema_version="0.1", target=dict(module="a", function="value"),
                                 arguments=[], step_budget=100000)))+"\n"
            data = frame(1, ref["signature_identity"]) + frame(2, "sha256:"+"0"*64) + frame(3, ref["signature_identity"])
            output = subprocess.check_output([VM, "serve", "--artifact", artifact], text=True,
                                             input=data, timeout=30)
            ready, accepted, refused, recovered = map(json.loads, output.splitlines())
            self.assertEqual(ready["artifact_id"], ref["artifact_identity"])
            self.assertEqual(accepted["result"]["execution"]["invoked_callable"], ref)
            self.assertFalse(refused["ok"])
            self.assertIn("identity reference mismatch", refused["reason"])
            self.assertEqual(accepted["result"]["record"]["returned"], recovered["result"]["record"]["returned"])

    def test_native_inventory_selection_and_original_spans(self):
        import hashlib
        with tempfile.TemporaryDirectory() as tmp:
            dep, root = Path(tmp)/"dep.mncs", Path(tmp)/"root.mncs"
            dep.write_bytes(b"mncs 0.19; module dep; test value() {}")
            raw = b"mncs 0.19; module root; fn other() {} ".ljust(1016) + b"test value() {" + b" " * 2048 + b"}"
            root.write_bytes(raw)
            paths = [dep, root]
            inventory, sources, selected, test = frontend.selected_snapshot(
                paths, self.exe, "mncs:0.2:function:root::value", offset=62)
            self.assertEqual(selected, 2)
            self.assertEqual(test, inventory[1]["declarations"][1])
            self.assertEqual(test["declaration_sha256"], hashlib.sha256(raw[1016:]).hexdigest())
            self.assertEqual(sources[1], ("63_" + hashlib.sha256(raw).hexdigest() + ".mncs",
                                          raw.replace(b"test value", b"fn   value")))
            for target, index in [("root::other", 1), ("dep::value", 0), ("root::val", 0)]:
                self.assertEqual(frontend.selected_snapshot(
                    paths, self.exe, "mncs:0.2:function:" + target)[2:], (index, None))
            with self.assertRaisesRegex(ValueError, "duplicate module"):
                frontend.snapshot([root, root], self.exe)

    def test_source_map_preserves_empty_entry_and_opaque_names(self):
        from gen9_provider import source_map
        from vm_provider import digest
        raw = b"mncs 0.19; module a; fn f() {} fn g() {} fn unused() {}"
        locations = {}
        root, _ = frontend.discover(raw, self.exe, locations=locations)
        def block(name, instructions):
            return dict(identity=name, instructions=[dict(identity=i) for i in instructions])
        functions = [dict(identity="$fn", blocks=[block("b0", []), block("b1", ["op1"])]),
                     dict(identity="g", blocks=[block("bg", ["$op", "op2"])])]
        bindings = [dict(semantic=d["callable"], function=fn["identity"])
                    for d, fn in zip(root["declarations"], functions)]
        artifact = {"artifact_id": "id", "callables": bindings[::-1],
                    "code": {"mncs-selected-ssa": {"module": {"functions": functions}}}}
        result = source_map(artifact, root, locations)
        self.assertEqual(result.pop("identity"), "sha256:" + digest(result))
        self.assertEqual([row["identity"] for row in result["functions"]], ["$fn", "g"])
        first, entry, other = result["operations"]
        self.assertTrue(first["synthetic"])
        self.assertIsNone(first["source_span"])
        self.assertEqual(entry["identity"], "$op")
        self.assertEqual(entry["correspondence"], "selected-ssa-body-entry")
        self.assertEqual(entry["source_span"]["start"], root["declarations"][1]["body"])
        self.assertIsNone(other["source_span"])
        artifact["callables"].append(bindings[0])
        with self.assertRaisesRegex(ProviderError, "ambiguous"):
            source_map(artifact, root, locations)
