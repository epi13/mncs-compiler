"""Sealed lifecycle result layouts with two or four directly granted live writers."""
from hashlib import sha256
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

from check import build, process_rows, seq


def check_fields(image, overflow):
    nf, nb, tag = struct.unpack_from("<3H", image, 40)
    assert tag == 32768 + (121 if overflow else 120)
    code = 52 + 14 * nf + 24 * nb
    args = code + 18 * (tag & 32767)
    records = []
    reads = {}
    for at in range(code, args, 18):
        op, dst, base, _, _, _, field, argc, _, _, offset, _, _ = struct.unpack_from("<8B5H", image, at)
        if op == 18 and records and base == records[0][0]:
            assert field not in reads
            reads[field] = dst
        if op == 16 and argc == 13:
            records.append((dst, struct.unpack_from("<13H", image, args + 2 * offset)))
            if len(records) == 5:
                break
    # Original request, three stdin overrides, then a zero-limit gate.
    assert len(records) == 5 and set(reads) == set(range(13))
    assert len({fields[7] for _, fields in records}) == 5
    for index, (_, fields) in enumerate(records[1:], 1):
        changed = {i for i in reads if fields[i] != reads[i]}
        assert changed == ({10} if index == 4 else {7})


def check_dynamic(image, distinct):
    nf, nb, tag = struct.unpack_from("<3H", image, 40)
    assert tag == 32768 + (117 if distinct else 107)
    blocks = 52 + 14 * nf
    code = blocks + 24 * nb
    args = code + 18 * (tag & 32767)
    # The loop uses parameter slot 18 for the gate request. The exit
    # block rebinds that slot to a child. Never reuse the gate's field 0.
    reads = {}
    other = {}
    requests = []
    for block in (2, 3):
        start, width, offset, count = struct.unpack_from("<4H", image, blocks + 24 * block)
        assert start <= 18 < start + width
        fields = reads[block] = {}
        for i in range(offset, offset + count):
            op, dst, base, _, _, _, field, argc, _, _, pos, _, _ = struct.unpack_from(
                "<8B5H", image, code + 18 * i)
            if op == 18 and base == 18:
                assert field not in fields
                fields[field] = dst
            if op == 18 and block == 2 and base == 22:
                assert field not in other
                other[field] = dst
            if op == 16 and argc == 13:
                requests.append(struct.unpack_from("<13H", image, args + 2 * pos))
    assert set(reads[2]) == set(range(13)) - {7}
    assert reads[2][0] != reads[3][0]
    assert len(requests) == 3 and len({r[7] for r in requests}) == 3
    if distinct:
        assert set(other) == set(reads[2]) - {10, 11}
        assert all(requests[0][k] == slot and slot != reads[2][k] for k, slot in other.items())
    else:
        assert not other
    for i, request in enumerate(requests):
        changed = {k for k, slot in reads[2].items() if request[k] != slot}
        assert changed == ((set(reads[2]) if distinct else {11}) if i == 0 else set())


def check_scratch(image):
    # Separate guards push the original generated IDs past 255. Field
    # copies must use exactly the slots consumed by each constructor.
    nf, nb, tag = struct.unpack_from("<3H", image, 40)
    assert tag == 32768 + 123
    code = 52 + 14 * nf + 24 * nb
    args = code + 18 * (tag & 32767)
    runs = []
    pending = []
    for at in range(code, args, 18):
        op, dst, _, _, _, _, _, argc, _, _, offset, _, _ = struct.unpack_from("<8B5H", image, at)
        if op == 18 and dst >= 229:
            pending.append(dst)
        elif pending:
            assert op == 16 and argc == 13
            fields = struct.unpack_from("<13H", image, args + 2 * offset)
            assert [slot for slot in fields if slot >= 229] == pending
            runs.append(pending)
            pending = []
    # The loop limit occupies slot 229 after the first two updates.
    assert not pending and runs == [list(range(229, 239))] * 2 + [list(range(230, 242))] * 2


stream = sys.argv[-1] == "--stream"
if stream:
    sys.argv.pop()
profile = Path(__file__).resolve().parents[2] / "profiles/stream"
compiler, vm, library, cli = [Path(x).resolve(strict=True) for x in sys.argv[1:]]
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    target = root / "progress"
    build(target, "progress.c", "-DROUND_BYTES=1152")
    source = vm / "tests/live/paged_rounds.mncs"
    driver = vm / "tests/live/paged.mncs"
    if stream:
        adapted = root / "driver.mncs"
        adapted.write_text(driver.read_text().replace("mncs.vm.paged_host.v1", "mncs.compiler.stream_host.v1"))
        driver = adapted
    cases = ["live", "denied", "unknown", "budget", "cancel"]
    if stream:
        cases.extend(["mixed", "paired", "separate", "frame"])
        cases = ["distinct", "dynamic", "stale", "rotate", "four", "overflow", "fields", "fifth"] + cases
        build(root / "four-writers", "four.c")
    for case in cases:
        target = root / "progress"
        work = root / case
        work.mkdir(mode=0o700)
        guest = root / "guest.mncs"
        text = source.read_text()
        if case == "budget":
            text = text.replace("stdout_limit: 4608", "stdout_limit: 12288")
        if case == "cancel":
            text = text.split("    // Neither writer")[0] + """
    let _x: proc.ProcessPagedObservation = proc.cancel_pages(a.handle);
    let _y: proc.ProcessPagedObservation = proc.cancel_pages(b.handle);
    let second: proc.ProcessPagedObservation = proc.reap_pages(b.handle);
    let first: proc.ProcessPagedObservation = proc.reap_pages(a.handle);
    if !first.cleanup_complete || !second.cleanup_complete { return 2; }
    return 1;
}
"""
        if stream:
            text = text.replace("ProcessPagedObservation", "ProcessStreamObservation").replace("_pages(", "_stream(")
            text = text.replace("[page][pos]", "[0][1151]").replace(
                "        let page: u64 = (end-1)/4096;\n        let pos: u64 = (end-1)%4096;",
                "        if x.stdout[0].len != 1152 { return 3; }")
            if case in ("separate", "frame", "fields", "fifth"):
                text = text.replace("        let _send:", "        if y.stderr[0].len != 1152 { return 4; }\n        let _send:")
            if case == "paired":
                text = text.replace("x.stdout[0].len != 1152", "x.stdout[0].len != 1152 || y.stderr[0].len != 1152")
            if case == "mixed":
                text = text.replace("        let x:", "        let snap: proc.ProcessPagedObservation = proc.observe_pages(a.handle);\n        let x:")
                text = text.replace("        if x.stdout[0].len != 1152 { return 3; }\n", "")
        module = "mncs.vm.live.paged_rounds"
        if case in ("four", "overflow", "rotate", "stale", "dynamic", "distinct"):
            target = root / "four-writers"
            module = "mncs.compiler.live.four"
            text = Path(__file__).with_name("four.mncs").read_text()
            if case in ("rotate", "stale", "dynamic", "distinct"):
                module = "mncs.compiler.live.rotate"
                text = Path(__file__).with_name("rotate.mncs").read_text()
            if case in ("dynamic", "distinct"):
                module = "mncs.compiler.live.dynamic"
                text = Path(__file__).with_name("dynamic.mncs").read_text()
            if case == "distinct":
                text = text.replace("..gate, stdin: [i as byte], stderr_limit: 1152",
                                    "..req, stdin: [i as byte], stdout_limit: 0, stderr_limit: 1152")
            if case == "stale":
                text = text.split("        next n")[0] + """        let replacement: proc.ProcessStartResult = proc.start(rotating);
        let stale: proc.ProcessStreamObservation = proc.observe_stream(d.handle);
        next n = n;
    }
    return n;
}
"""
            if case == "overflow":
                text = text.replace("    iterate i", "    let fifth: proc.ProcessStartResult = proc.start(gate);\n    iterate i")
        image = work / "guest.bin"
        compile_guest = [compiler, f"mncs:0.2:function:{module}::collect", image,
                         library / "std/process.mncs", guest]
        if case in ("frame", "fields", "fifth"):
            text = text.replace("        let _send:", "        if x.stdout.len != 1 { return 5; }\n        let _send:")
        if case in ("fields", "fifth"):
            text = text.replace("        let _send:", "        if y.stderr.len != 1 { return 6; }\n        let _send:")
        if case == "fifth":
            text = text.replace("        let _send:", "        if y.stderr[0].len == 0 { return 7; }\n        let _send:")
            # A sixth separate guard still exceeds the compact limits.
            guest.write_text(text.replace("        let _send:",
                                          "        if x.stdout[0].len == 1 { return 8; }\n        let _send:"))
            refused = subprocess.run(compile_guest, timeout=30)
            assert refused.returncode == 1 and not image.exists()
        guest.write_text(text)
        subprocess.run(compile_guest, check=True)
        raw = bytearray(image.read_bytes())
        image.unlink()
        if case in ("dynamic", "distinct"):
            check_dynamic(raw, case == "distinct")
        if case == "fifth":
            assert int.from_bytes(raw[44:46], "little") == 32768 + 126
        starts = process_rows(raw, 33)
        if case in ("four", "overflow"):
            check_fields(raw, case == "overflow")
        if case == "frame":
            assert raw[8:40].hex() == "44bc645d2544b730a6d34a815f813260c834cf3ed2d01ebb275004a1a8e5c0ec"
            nf, nb, tag = struct.unpack_from("<3H", raw, 40)
            assert tag == 32768 + 128
            blocks = 52 + 14 * nf
            params = [struct.unpack_from("<HH", raw, blocks + 24*i) for i in range(nb)]
            assert params[0] == (0, 4)
            assert sum(start == 16 and 0 < count <= 16 for start, count in params) == 15
            code = blocks + 24 * nb
            assert all(raw[code + 18*i + 1] >= 32 for i in range(128))
        if case == "fields":
            assert raw[8:40].hex() == "7314d203774ba2bf1dbff3dd65df5eb30633e51cf77c9ddbb0aa90d8f5926b2f"
            assert struct.unpack_from("<H", raw, 44)[0] == 32768 + 123
        if case == "separate":
            check_scratch(raw)
            assert raw[8:40].hex() == "0c89f6b46352b3b18a769ede5d0f97131d53e5c07f998d011d98f7ba7e7f6d66"
        if case == "paired":
            assert int.from_bytes(raw[44:46], "little") == 32768 + 123
            assert raw[8:40].hex() == "213d01f0f1a618fe3421917e7d2368fa20d93cecb1a0872e4739dc969c6c2123"
        assert starts and all(raw[i] == 0 for i in starts)
        if stream and case in ("live", "denied", "unknown"):
            assert raw[8:40].hex() == "c0b5ee3139377f489af1e68fd254bd131194112212c972c7a638093d297db0a6"
        if not stream and case not in ("budget", "cancel"):
            assert raw[8:40].hex() == "3c5105695aa8a801e7633bdb6cd5dd067f44e892f20eea2accae34dbc1029ad4"
        for op in (35 if case == "cancel" else 34, 36):
            slots = process_rows(raw, op)
            if case == "mixed" and op == 34:
                assert [raw[i] for i in slots] == [9, 10]
            else:
                assert slots and all(raw[i] == (10 if stream else 9) for i in slots)
        if case == "unknown":
            raw[starts[0]] = 10 if stream else 9
            raw[8:40] = sha256(raw[40:]).digest()
        args = root / "args"
        args.write_text(json.dumps([seq(raw), seq(raw[8:40]), seq(bytes(target)),
                                    seq(bytes(work)), {"boolean": {"value": case != "denied"}}]))
        cmd = [cli, "call", driver, *(["--library", profile] if stream else []), "--library", vm / "src",
               "--library", vm / "profiles/paged", "--library", library,
               "--module", "mncs.vm.live.paged", "--function", "progress", "--args", args,
               "--step-budget", "100000000", "--grant-process", f"process_capability={target}"]
        reply = subprocess.run(cmd, capture_output=True, timeout=600)
        if reply.returncode:
            raise ValueError((reply.stdout[-1400:], reply.stderr[:600]))
        call = json.loads(reply.stdout)["call"]
        values = [x["integer"]["value"] for x in call["returned"][0]["sequence"]["values"]]
        events = call.get("effects", [])
        trace = [e["provenance"] for e in events]
        print(case, raw[8:40].hex(), values, len(events), flush=True)
        assert all(e["target"] == str(target) for e in events)
        if case in ("rotate", "stale", "dynamic", "distinct"):
            assert sum("start:status=Running:has_handle=true" in e for e in trace) == 5
            assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 5
            assert "process_reap:status=Exited" in trace[10] and "start:status=Running" in trace[11]
            assert (work / "done-d0").read_bytes() == b"\x01"
            if case == "stale":
                assert values == [7, 21] and len(trace) == 20, trace
                assert sum("process_cancel:" in e for e in trace) == 4
                assert sum("process_observe:" in e for e in trace) == 4
                assert not (work / "done-d1").exists()
                assert not list(work.glob("reply-?1"))
            else:
                assert values == [0, 22, 1723] and len(trace) == 22
                assert sum("process_observe:status=Running" in e for e in trace) == 8
                assert sum("process:exit=Some(0)" in e for e in trace) == 4
                for letter in ("a", "b", "c", "d1"):
                    assert (work / f"done-{letter}").read_bytes() == b"\x01"
                assert len(list(work.glob("reply-*"))) == 8
                if case in ("dynamic", "distinct"):
                    for i in range(2):
                        assert (work / f"stdin-{i}").read_bytes() == bytes([i])
            continue
        if case in ("four", "overflow"):
            assert sum("start:status=Running:has_handle=true" in e for e in trace) == 4
            assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 4
            if case == "overflow":
                # The attempted fifth start costs a VM effect but never reaches the provider.
                assert values == [7, 13] and len(trace) == 12
                assert sum("process_cancel:" in e for e in trace) == 4
                assert not list(work.glob("reply-*"))
            else:
                assert values == [0, 20, 2304] and len(trace) == 20
                assert sum("process_observe:status=Running" in e for e in trace) == 8
                assert sum("process:exit=Some(0)" in e for e in trace) == 4
                for letter in "abcd":
                    assert (work / f"done-{letter}").read_bytes() == bytes([1])
                for round_id in range(2):
                    for slot, letter in enumerate("abcd"):
                        data = (work / f"reply-{letter}{round_id}").read_bytes()
                        assert len(data) == 1 and data[0] & 7 == round_id * 4 + slot
            continue
        if case in ("live", "mixed", "paired", "separate", "frame", "fields", "fifth"):
            extra = 4 if case == "mixed" else 0
            assert values == [0, 20 + extra, 4608]
            assert sum("process_observe:status=Running" in e for e in trace) == 8 + extra
            assert len(list(work.glob("reply-*"))) == 8
        elif case == "cancel":
            assert values == [0, 6, 1]
            assert sum("process_cancel:" in e for e in trace) == 2
        elif case == "denied":
            assert values == [3, 8] and not list(work.glob("reply-*"))
            assert sum("process_cancel:" in e for e in trace) == 2
        else:
            assert not events and not list(work.iterdir())
            assert values == ([6, 1] if case == "budget" else [7, 1])
            continue
        assert sum("process_reap:" in e and "cleanup=Some(true)" in e for e in trace) == 2
