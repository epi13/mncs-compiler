"""Offline transport and independent runtime admission controls."""
from pathlib import Path
import os
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gen9

VM = Path(os.environ.get("MNCS_VM", gen9.ROOT.parent / "mncs-vm/target/release/mncs-vm"))
EXE = gen9.ROOT / ".build/gen9/stage3.elf"
TARGET = "mncs:0.2:function:example.native::value"
SOURCE = b"mncs 0.18; module example.native; fn value() -> (r: u64) { return 42; }"


class NativeTransport(unittest.TestCase):
    def test_compact_wire(self):
        import json
        from native_vm_artifact import flist

        def linked(rows):
            node = {"disc": 0}
            for head in reversed(rows):
                node = {"disc": 1, "payload": {"head": head, "tail": node}}
            return node

        left = linked([{"value": i} for i in range(128)])
        right = linked([{"value": i} for i in (4096, 0, 4095, 0)])
        other = {"disc": 1, "payload": {"head": 5, "tail": left, "more": True}}
        raw = {"nested": linked([left, linked([]), right]), "mixed": other,
               "term": {"disc": 1, "payload": {"value": 9}},
               "bytes": [1, 2, 3], "flag": {"value": False}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wire"
            path.write_text(json.dumps({"value": raw}))
            before = json.loads(path.read_bytes(), object_hook=gen9.decode)["value"]
            after = gen9.read_wire(path)
            self.assertEqual([flist(item) for item in flist(after["nested"])],
                             [flist(item) for item in flist(before["nested"])])
            self.assertEqual(flist(after["mixed"]), flist(before["mixed"]))
            self.assertTrue(after["mixed"]["$p"]["more"])
            self.assertEqual(after["term"], before["term"])
            self.assertEqual(after["bytes"], [1, 2, 3])
            self.assertEqual(flist(after["bytes"]), [])
            self.assertIs(after["flag"]["value"], False)
            self.assertIsNot(after["nested"][0], after["nested"][-1])
            path.write_bytes(path.read_bytes()[:-1])
            with self.assertRaises(json.JSONDecodeError):
                gen9.read_wire(path)

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux bootstrap slots")
    def test_producer_slot(self):
        import fcntl
        import subprocess
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            slot, request, result = root / "slot", root / "probe.py", root / "out"
            slot.touch()
            request.write_text("""import fcntl, os, sys
from pathlib import Path
slot = os.environ["MNCS_BOOTSTRAP_SLOT"]
with open(slot, "rb") as other:
    try:
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        Path(sys.argv[1]).write_text("locked")
    else:
        sys.exit(9)
""")
            with patch.dict(os.environ, MNCS_BOOTSTRAP_SLOT=str(slot)):
                with slot.open("rb") as holder:
                    fcntl.flock(holder, fcntl.LOCK_EX)
                    with self.assertRaisesRegex(TimeoutError, "waiting for MNCS_BOOTSTRAP_SLOT"):
                        gen9._run_compiler(sys.executable, request, result, 0.05)
                    self.assertFalse(result.exists())
                    with patch.object(gen9.time, "monotonic", side_effect=[0, 601]):
                        with self.assertRaisesRegex(TimeoutError, "waiting for MNCS_BOOTSTRAP_SLOT"):
                            gen9._run_compiler(sys.executable, request, result, None)
                with self.assertRaises(subprocess.CalledProcessError):
                    gen9._run_compiler("/bin/false", request, result, 5)
                slow = root / "slow.py"
                slow.write_text("import time; time.sleep(5)")
                with self.assertRaises(subprocess.TimeoutExpired):
                    gen9._run_compiler(sys.executable, slow, result, 0.1)
                gen9._run_compiler(sys.executable, request, result, 5)
                self.assertEqual(result.read_text(), "locked")
                # Keep the child description open after the driver returns.
                held = []

                def inherit(command, *, pass_fds, **kwargs):
                    held.append(os.dup(pass_fds[0]))

                with patch.object(subprocess, "run", side_effect=inherit):
                    gen9._run_compiler(sys.executable, request, result, 5)
                try:
                    with self.assertRaises(TimeoutError):
                        gen9._run_compiler("/bin/true", request, result, 0.05)
                finally:
                    os.close(held[0])
                with slot.open("rb") as after:
                    fcntl.flock(after, fcntl.LOCK_EX | fcntl.LOCK_NB)
            link = root / "link"
            link.symlink_to(slot)
            fifo = root / "fifo"
            os.mkfifo(fifo)
            for invalid in ("slot", root, link, fifo, request, root / "missing"):
                with self.subTest(path=invalid), patch.dict(os.environ, MNCS_BOOTSTRAP_SLOT=str(invalid)):
                    with self.assertRaises((ValueError, OSError)):
                        gen9._run_compiler("/bin/true", request, result, 1)

    @unittest.skipUnless(gen9.GEN10_SEED.is_file(), "Gen 10 ELF required")
    def test_slot_rejection_context_requires_opt_in(self):
        import json
        import subprocess
        root = gen9.ROOT
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "unused.json"
            cmd = [sys.executable, gen9.__file__, "--compiler", gen9.GEN10_SEED,
                   "--vm", VM, "--output", output, "--target",
                   "mncs:0.2:function:mncs.compiler.pressure.slot_equality::same",
                   root / "pressure/repro/ssa-slot-equality.mncs"]
            for enabled in (False, True):
                run = subprocess.run(cmd + (["--source-context"] if enabled else []),
                                     capture_output=True, text=True, timeout=200)
                self.assertEqual(run.returncode, 1, run.stderr)
                self.assertFalse(output.exists())
                lines = run.stderr.splitlines()
                self.assertEqual(len(lines), 1 + enabled, run.stderr)
                self.assertTrue(lines[0].endswith("source_bytes=[138,144)"))
                self.assertNotIn("a == b", lines[0])
                if enabled:
                    context = json.loads(lines[1])
                    self.assertEqual((context["line"], context["byte_column"], context["span"]),
                                     (5, 12, "a == b"))
                    self.assertEqual(context["preceding"].count("[u64; up_to 512]"), 2)
                    self.assertEqual(context["comparison"]["operator"], "==")
                    self.assertEqual(context["comparison"]["operands"], [
                        dict(name=name, declared_type="[u64; up_to 512]") for name in ("a", "b")])

    def test_comparison_declarations_require_direct_bindings(self):
        before = "fn f(x: u32, y: [byte; 8]) -> (ok: bool) { return "
        self.assertEqual(gen9.direct_comparison(before, "y != x"), dict(
            operator="!=", operands=[dict(name="y", declared_type="[byte; 8]"),
                                     dict(name="x", declared_type="u32")]))
        for prefix, span in ((before, "x == z"), (before, "x == y[0]"),
                             (before.replace("y:", "x:"), "x == x"),
                             (before.replace("return", "let x: byte = 0; return"), "x == y"),
                             ("// " + before, "x == y"), (before, "x == y == x")):
            self.assertIsNone(gen9.direct_comparison(prefix, span))
        for prefix, span in ((before, "x" + " " * 251 + "== y + 1"),
                             (before + " " * 512, "x == y")):
            source = (prefix + span).encode()
            context = gen9.rejection_context([("x", source)],
                                             dict(source_start=len(prefix), source_end=len(source)))
            self.assertNotIn("comparison", context)

    def test_rejection_context_is_bounded_and_single_source(self):
        source = "hidden\nfirst\nsecond\nπ == x".encode()
        start = source.index(b"==")
        detail = dict(source_start=start, source_end=len(source))
        sources = [("root", source)]
        self.assertEqual(gen9.rejection_context(sources, detail),
                         dict(line=4, byte_column=4, preceding="first\nsecond\nπ ",
                              span="== x", truncated=False))
        self.assertIsNone(gen9.rejection_context(sources * 2, detail))
        for pair in [(False, 1), (0, True), (-1, 2), (3, 3), (4, 2),
                     (start - 2, start), (0, len(source) + 1)]:
            self.assertIsNone(gen9.rejection_context(
                sources, dict(source_start=pair[0], source_end=pair[1])))
        long = gen9.rejection_context([("x", b"x" * 1024)],
                                      dict(source_start=600, source_end=1024))
        self.assertEqual((len(long["preceding"]), len(long["span"]), long["truncated"]),
                         (512, 256, True))

    def test_divmod_lineage_and_wrong_named_binary(self):
        import json
        from unittest.mock import patch

        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_rebuild(producer, "divmod", gen9.DIVMOD,
                           gen9.DIVMOD_RECEIPT_SHA256, gen9.DIVMOD_SHA256)
        with self.assertRaisesRegex(ValueError, "receipt drift"):
            gen9.check_rebuild(producer, "divmod", gen9.INTEGER,
                               gen9.DIVMOD_RECEIPT_SHA256, gen9.DIVMOD_SHA256)
        with patch.object(gen9, "DIVMOD_SEED", gen9.INTEGER):
            with self.assertRaisesRegex(ValueError, "unrecognized Gen 10 divmod"):
                gen9.build([], TARGET, gen9.INTEGER, VM, gen9.INTEGER)
        current = json.loads(gen9.DIVMOD.read_bytes())["stages"][0]["closure"]
        parent = json.loads(gen9.INTEGER.read_bytes())["stages"][0]["closure"]
        self.assertEqual([name for name, _ in current], [name for name, _ in parent])
        self.assertEqual([name for name, digest in current if dict(parent)[name] != digest],
                         ["04_decl_lex.mncs"])

    def test_integer_successor_is_distinct_from_decimal(self):
        import json
        from unittest.mock import patch

        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_rebuild(producer, "integer", gen9.INTEGER,
                           gen9.INTEGER_RECEIPT_SHA256, gen9.INTEGER_SHA256)
        with self.assertRaisesRegex(ValueError, "lineage"):
            gen9.check_rebuild(producer, "integer", gen9.DECIMAL,
                               gen9.DECIMAL_RECEIPT_SHA256, gen9.INTEGER_SHA256)
        with patch.object(gen9, "INTEGER_SEED", gen9.DECIMAL):
            with self.assertRaisesRegex(ValueError, "unrecognized Gen 10 integer"):
                gen9.build([], TARGET, gen9.DECIMAL, VM, gen9.DECIMAL)

    def test_decimal_lineage_and_tampering(self):
        import json
        from unittest.mock import patch

        producer = json.loads(gen9.RECEIPT.read_bytes())["builds"][2]["compiler"]
        gen9.check_decimal_lineage(producer)
        with self.assertRaisesRegex(ValueError, "lineage"):
            gen9.check_decimal_lineage(dict(producer, elf_sha256="wrong"))
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "changed"
            bad.write_bytes(gen9.DECIMAL.read_bytes() + b" ")
            with patch.object(gen9, "DECIMAL", bad), self.assertRaisesRegex(ValueError, "receipt drift"):
                gen9.check_decimal_lineage(producer)
            with patch.object(gen9, "DECIMAL_SEED", bad), self.assertRaisesRegex(ValueError, "unrecognized"):
                gen9.build([], TARGET, bad, VM, Path(tmp) / "out")

    def test_emitter_location_is_preserved_without_source_disclosure(self):
        wire = dict(ok=False, error_code=1, error_function=0, error_block=0, error_instruction=0)
        prefix = "native vm_emit rejected input: error_code=1 fn=0 blk=0 inst=0"
        for detail, suffix in [
            (None, ""),
            (dict(phase=0, source_start=0, source_end=0), ""),
            (dict(phase=1, source_start=84, source_end=91), " phase=1 source_bytes=[84,91)"),
            (dict(phase=8, source_start=0, source_end=4), " phase=8 source_bytes=[0,4)"),
            (dict(phase=True, source_start=7, source_end=3), ""),
            (dict(phase=1, source_start=False, source_end=4), " phase=1"),
        ]:
            with self.subTest(detail=detail), self.assertRaises(gen9.EmitterRejection) as caught:
                gen9.package_native_vm_artifact(dict(wire, error_detail=detail), b"private")
            self.assertEqual(str(caught.exception), prefix + suffix)

    def test_verified_seed_cache_tracks_content_receipt_and_limit(self):
        import gzip
        from bootstrap_gen9 import _tool_seed
        data = gzip.compress(b"seed")
        expected = gen9.digest(b"seed")
        self.assertEqual(_tool_seed(data, "test", expected, 4), b"seed")
        for changed, digest in [(gzip.compress(b"edit"), expected), (data, gen9.digest(b"edit"))]:
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                _tool_seed(changed, "test", digest, 4)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            _tool_seed(data, "test", expected, 3)

    def test_bounds_and_duplicate_identity(self):
        for sources in ([], [("x", b"")], [("x", SOURCE)] * 2,
                        [("x", b"a" * 1048577)], [(str(i), b"x") for i in range(65)]):
            with self.assertRaises(ValueError):
                gen9.project_bytes(sources, TARGET)

    def test_snapshot_hashes_across_unaligned_sources(self):
        import hashlib
        sizes = [1, 47, 55, 56, 63, 64, 65, 1017, 1023, 1024, 1025, 2049]
        sources = [(str(i), bytes([i]) * n) for i, n in enumerate(sizes)]
        wire, closure = gen9.project_snapshot(sources, TARGET)
        framed = b"".join(len(data).to_bytes(8, "big") + data for _, data in sources)
        self.assertEqual(wire[8:72], hashlib.sha256(framed).hexdigest().encode())
        self.assertEqual(closure, [(key, hashlib.sha256(data).hexdigest()) for key, data in sources])

    def test_project_input_frames_by_source_and_block(self):
        from unittest.mock import patch
        import bootstrap_gen9

        sources = [(str(i), bytes([i]) * (1025 if i == 0 else 1)) for i in range(64)]
        with patch.object(bootstrap_gen9, "run_tool", wraps=bootstrap_gen9.run_tool) as run:
            wire, closure = gen9.project_snapshot(sources, TARGET)
        self.assertEqual(run.call_args_list[0].args[0], "project_input")
        self.assertEqual(closure, [(key, gen9.digest(raw)) for key, raw in sources])
        start = 80 + sum(48 + 2 * len(key.encode()) for key, _ in sources)
        pages = [raw[i:i + 1024] for _, raw in sources for i in range(0, len(raw), 1024)]
        self.assertEqual(wire[start:-537], gen9.u64(65) + b"".join(map(gen9.sequence, pages)))
        self.assertEqual(wire[-537:-529], gen9.u64(63))

    def test_wire_limits_and_stable_layout(self):
        sources = [("a", b"x" * 1025), ("aπ", b"z" * 1024)]
        self.assertEqual(gen9.digest(gen9.project_bytes(sources, TARGET)), "db5027dbc2f6622ae18b04b6c3736f0ddfd8f2ee252f16e9a0afb1815701cc38")
        full = [(str(i), b"x" * 1048576) for i in range(4)]
        self.assertEqual(gen9.digest(gen9.project_bytes(full, TARGET)), "ee9d991c8ce9a0e5b5a57f0aa2ec51c6a62683f982184cbd41771c50552f6346")
        with self.assertRaisesRegex(ValueError, "4096 pages"):
            gen9.project_bytes(full + [("extra", b"x")], TARGET)
        for name in ("", "é" * 257):
            with self.assertRaises(ValueError):
                gen9.project_bytes(sources, name)

    def test_helper_checks_pinned_inputs_before_execution(self):
        from unittest.mock import patch
        import bootstrap_gen9 as bootstrap
        import json

        name = "specialization"
        proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            library = root / "bootstrap/stdlib"
            library.mkdir(parents=True)
            for label, data in bootstrap.tool_sources(proof, gen9.ROOT / "bootstrap/stdlib"):
                (library / label[3:]).write_bytes(data)
            (library / "json_emit.mncs").write_bytes(b"changed")
            with patch.object(bootstrap, "ROOT", root), self.assertRaisesRegex(
                ValueError, "stale transport source: 02_json_emit"
            ):
                bootstrap.run_tool(name, b"")

    def test_helper_rejects_noncanonical_source_labels(self):
        from bootstrap_gen9 import tool_sources
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "probe.mncs").write_bytes(b"source")
            digest = gen9.digest(b"source")
            for bad in ("00_probe.mncs", "01_probe.mncs", "01_../probe.mncs", "01_/probe.mncs"):
                proof = {"closure": [["00_probe.mncs", digest], [bad, digest]]}
                with self.subTest(label=bad), self.assertRaisesRegex(ValueError, "invalid transport source"):
                    tool_sources(proof, root)

    @unittest.skipUnless(gen9.GEN10_SEED.is_file() and VM.is_file(), "Gen 10 ELF and VM required")
    def test_native_tools_reproduce_seeds(self):
        from bootstrap_gen9 import tool_sources
        import json
        # Reproduce the pinned helper receipts independently of application Stdlib.
        std = gen9.ROOT / "bootstrap/stdlib"
        for name in gen9.TRANSPORT_TOOLS:
            proof = json.loads((gen9.RECEIPT.parent / (name + ".json")).read_bytes())
            sources = tool_sources(proof, std)
            with tempfile.TemporaryDirectory() as directory:
                result = gen9.build(sources, proof["target"], gen9.GEN10_SEED, VM, Path(directory) / "seed.json")
                for key in ("artifact_id", "sha256", "compiler_sha256"):
                    self.assertEqual(result[key], proof[key])

    def test_compact_sequence_loader_boundary(self):
        from native_vm_artifact import _REQUEST, _TYPE, _encoding

        def encode(count, operands=1, code=1, bound=None):
            header = _REQUEST.pack(19, code, count, False, operands)
            dst = _TYPE.pack(8, 0, 0, 4, 1, False, count if bound is None else bound, True)
            return _encoding(header + bytes(_TYPE.size) + dst)

        for count in (17, 255, 256, 257, 4096):
            self.assertEqual(encode(count)[3], count)
            self.assertEqual(encode(count)[0], encode(count, count, 0)[0])
        self.assertEqual(encode(16, 16, 0)[3], 1)
        for count, operands in ((16, 1), (17, 0), (17, 2), (4097, 1)):
            with self.assertRaisesRegex(ValueError, "invalid compact sequence"):
                encode(count, operands)
        with self.assertRaisesRegex(AssertionError, "outside result bound"):
            encode(17, bound=18)

    def test_postorder_crosses_pages(self):
        from native_vm_artifact import _postorder
        root, levels, values, tags = _postorder([None] * 4094 + [{"z": [], "a": [True]}])
        self.assertEqual(root, 4100)
        self.assertEqual(tags, b"N" * 4094 + b"SBASAOA")
        self.assertEqual(values[4094:4100], ["a", True, [4095], "z", [], [4094, 4096, 4097, 4098]])
        self.assertEqual(values[root], [*range(4094), 4099])
        self.assertEqual([list(level) for level in levels[1:]], [[4096], [4099], [4100]])

    def test_postorder_depth_boundary(self):
        from native_vm_artifact import _postorder
        tree = None
        for _ in range(127):
            tree = [tree]
        self.assertEqual(_postorder(tree)[0], 127)
        with self.assertRaisesRegex(ValueError, "expansion"):
            _postorder([tree])

    def test_dag_dense_ids_across_blocks_and_pages(self):
        from array import array
        from native_vm_artifact import _dag_compact
        refs = array("Q", range(8194))
        for at, first in [(1, 0), (64, 63), (4095, 65), (4096, 65), (8192, 4097), (8193, 0)]:
            refs[at] = first
        retained = [i for i, ref in enumerate(refs) if ref == i]
        dense = {pos: i for i, pos in enumerate(retained)}
        expected = [dense[ref] for ref in refs]
        self.assertEqual(list(_dag_compact(refs)), retained)
        self.assertEqual(list(refs), expected)
        for bad in ([1, 1], [0, 0, 1]):
            with self.assertRaisesRegex(ValueError, "representative"):
                list(_dag_compact(array("Q", bad)))

    def test_canonical_chains_across_pages(self):
        from array import array
        from native_vm_artifact import _dag_pages
        links = array("Q", [0, 0, 2, *range(2, 8193)])
        list(_dag_pages(links, canonical=True))
        self.assertEqual(list(links), [0, 0] + [2] * 8192)
        with self.assertRaisesRegex(ValueError, "representative"):
            list(_dag_pages(array("Q", [0, 2, 2]), canonical=True))

    def test_dag_sparse_height_uses_input_order(self):
        from native_vm_artifact import _dag_classes
        rows = [(bytes([i % 7]), 20000 - i * 2) for i in range(9000)]
        refs = [-1] * 20001
        _dag_classes(rows, refs)
        self.assertEqual([refs[pos] for _, pos in rows],
                         [20000 - 2 * (i % 7) for i in range(len(rows))])
        self.assertEqual(set(refs[1::2]), {-1})

    def test_dag_unsorted_spills_retain_first_position(self):
        import random
        from native_vm_artifact import _dag_classes
        rng = random.Random(12044)
        keys = [rng.randrange(50001).to_bytes(8, "little") for _ in range(100000)]
        refs = [0] * len(keys)
        _dag_classes([(key, i) for i, key in enumerate(keys)], refs)
        seen = {}
        self.assertEqual(refs, [seen.setdefault(key, i) for i, key in enumerate(keys)])

    def test_dag_alias_chain_last_slot_and_late_singleton(self):
        from native_vm_artifact import _dag_classes
        # The only two distinct keys in page one both reappear in page two.
        # The final row exercises the last valid page-local ordinal.
        keys = [b"a"] * 4095 + [b"b"] + [b"b"] * 4095 + [b"a"]
        refs = [0] * len(keys)
        _dag_classes([(key, i) for i, key in enumerate(keys)], refs)
        self.assertEqual(refs, [0] * 4095 + [4095] * 4096 + [0])

    def test_dag_occupancy_survives_an_unrelated_middle_page(self):
        from native_vm_artifact import _dag_classes
        keys = [b"a"] * 4096 + [b"b"] * 4096 + [b"a", b"b", b"c"]
        refs = [None] * len(keys)
        _dag_classes(list(zip(keys, range(len(keys)))), refs)
        self.assertEqual(refs, [0] * 4096 + [4096] * 4096 + [0, 4096, 8194])
        _dag_classes([], [])

    def test_dag_postorder_and_type_separation(self):
        import native_vm_artifact as n
        value = [{"z": True, "a": 1}, {"a": 1, "z": True}, None, False, 0, [], {}]
        self.assertEqual(n.dag_encode(value), {"nodes": [
            {"S": "a"}, {"I": 1}, {"S": "z"}, {"B": True}, {"O": [[0, 1], [2, 3]]},
            "N", {"B": False}, {"I": 0}, {"A": []}, {"O": []},
            {"A": [4, 4, 5, 6, 7, 8, 9]}], "root": 10})

    def test_dag_repeated_levels_across_spills(self):
        from native_vm_artifact import dag_encode
        # Rebuild every container separately. Equality at each height
        # depends on the completed representatives from the previous one.
        count = 8201
        value = [{"k": [i % 3]} for i in range(count)]
        self.assertEqual(dag_encode(value), {"nodes": [
            {"S": "k"}, {"I": 0}, {"A": [1]}, {"O": [[0, 2]]},
            {"I": 1}, {"A": [4]}, {"O": [[0, 5]]},
            {"I": 2}, {"A": [7]}, {"O": [[0, 8]]},
            {"A": [3 + 3 * (i % 3) for i in range(count)]}], "root": 10})

    def test_dag_cross_page_and_long_key(self):
        import native_vm_artifact as n
        prefix = "é" * 2048
        value = [[prefix + "a"]] * 4097 + [[prefix + "b"]]
        self.assertEqual(n.dag_encode(value), {"nodes": [
            {"S": prefix + "a"}, {"A": [0]}, {"S": prefix + "b"}, {"A": [2]},
            {"A": [1] * 4097 + [3]}], "root": 4})

    def test_callable_identity_scope_and_byte_bounds(self):
        from native_vm_artifact import _callable_names
        prefix = "mncs:0.2:function:"
        name = "é" * 244 + "abc"
        raw = prefix + "m::" + name
        self.assertEqual(len(raw.encode()), 512)
        suffix = "__spec_12345678"
        names = _callable_names(raw, suffix, "m")
        self.assertEqual(names.semantic, raw + suffix)
        self.assertEqual(names.ssa, "mncs:0.4:ssa:function:m::" + name + suffix)
        self.assertEqual(names.declaration, "mncs:0.2:test:m::" + name + suffix)
        self.assertEqual(names.case_prefix, "mncs:0.2:test-case:m::" + name + suffix + "::gen9-")
        self.assertEqual(_callable_names(prefix + "a::b::f").owner, "a::b")
        for bad in ("", "x::f", prefix + "m", prefix + "::f", prefix + "m::", raw + "x"):
            with self.assertRaises(ValueError):
                _callable_names(bad)
        with self.assertRaisesRegex(ValueError, "single-module"):
            _callable_names(raw, required="n")

    def test_callable_batches_preserve_owner_and_detect_specialized_aliases(self):
        from native_vm_artifact import _closure_names
        prefix = "mncs:0.2:function:"
        items = [(prefix + f"m{i % 3}::f{i}", "") for i in range(4097)]
        items[0] = (prefix + "m0::f", "__spec_12345678")
        names, owners = _closure_names(items, None)
        self.assertEqual(owners, ["m0", "m1", "m2"])
        self.assertEqual([n.semantic for n in names], [raw + suffix for raw, suffix in items])
        items[-1] = (names[0].semantic, "")
        with self.assertRaisesRegex(ValueError, "duplicate callable semantic identity"):
            _closure_names(items, None)
        with self.assertRaisesRegex(ValueError, "single-module"):
            _closure_names([(prefix + f"m0::f{i}", "") for i in range(256)] + [items[1]], "m0")
        self.assertEqual(_closure_names([], None), ([], []))

    def test_specialization_preserves_order_limits_and_cache_isolation(self):
        from native_vm_artifact import _specialized_fn_name
        args = [{"value": 1}, {"value": 2}]
        name, canonical, digits = _specialized_fn_name("f", args)
        self.assertEqual((name, canonical, digits), ("f__spec_925dc5c3", "value:1|value:2", ["1", "2"]))
        digits.clear()
        self.assertEqual(_specialized_fn_name("g", args)[2], ["1", "2"])
        self.assertEqual(_specialized_fn_name("f", args[::-1])[0], "f__spec_af0c2f7e")
        self.assertEqual(_specialized_fn_name("f", [dict(value=2**64-1)] * 64)[0], "f__spec_f5058a26")
        with self.assertRaises(ValueError):
            _specialized_fn_name("f", args * 33)

    def test_unknown_seed_cannot_publish(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "test.json"
            with self.assertRaisesRegex(ValueError, "unrecognized"):
                gen9.build([("a", SOURCE)], TARGET, Path(__file__), VM, output)
            self.assertFalse(output.exists())

    @unittest.skipUnless(EXE.is_file() and VM.is_file(), "Gen 9 ELF and VM required")
    def test_independent_admission_and_negative(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "test.json"
            result = gen9.build([("a", SOURCE)], TARGET, EXE, VM, output)
            self.assertEqual(gen9.digest(output.read_bytes()), result["sha256"])
            self.assertNotIn(b"stage0-host-execution-lock", output.read_bytes())
            with self.assertRaises(FileExistsError):
                gen9.build([("a", SOURCE)], TARGET, EXE, VM, output)
            other = output.with_name("bad.json")
            invalid = SOURCE.replace(b"42", b"missing")
            with self.assertRaises(gen9.EmitterRejection) as caught:
                gen9.build([("a", invalid)], TARGET, EXE, VM, other)
            offset = invalid.index(b"missing")
            self.assertIn(f"phase=1 source_bytes=[{offset},{offset + 7})", str(caught.exception))
            self.assertFalse(other.exists())
