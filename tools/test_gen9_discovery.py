"""Native discovery and selected-product controls. No reference compiler entry."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen9_discovery as frontend
from gen9_provider import Gen9Provider, ProviderError

ROOT = frontend.ROOT
VM = Path(os.environ.get("MNCS_VM", ROOT.parent / "mncs-vm/target/release/mncs-vm"))
STD = Path(os.environ.get("MNCS_STDLIB_ROOT", ROOT.parent / "mncs-stdlib")) / "library/std"


@unittest.skipUnless(frontend.SEED.is_file() and VM.is_file(), "Gen 9 and VM required")
class Discovery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exe = frontend.materialize(VM, STD)

    def test_cross_page_and_trivia(self):
        prefix = b"mncs 0.18; module tests.check; use mncs.test.assertions; // test fake() {}\n"
        raw = prefix.ljust(1022) + b"test x() -> (r:u64) {return 42;} /* test y() */"
        inventory, lowered = frontend.discover(raw, self.exe)
        self.assertEqual(lowered, raw.replace(b"test x", b"fn   x"))
        self.assertEqual(inventory["imports"], ["mncs.test.assertions"])
        self.assertEqual([item["name"] for item in inventory["declarations"]], ["x"])
        self.assertEqual(inventory["declarations"][0]["body"], raw.index(b"return"))

    def test_bounds_and_malformed_tests(self):
        for tail in (b"test x(a:u64) {}", b"test x() {", b"test x() {} test x() {}", b"\xff"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                frontend.discover(b"mncs 0.18; module a; "+tail, self.exe)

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
