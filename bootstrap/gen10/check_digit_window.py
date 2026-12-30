"""Verify guarded decimal windows in the pinned Web message parser."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from binary64_cases import case, run

cli, web = sys.argv[1:]
library = Path(web).resolve() / "src"
os.environ["MNCS_LIBRARY_PATH"] = str(library)
source = library / "web/message.mncs"


def proof(path):
    report = json.loads(subprocess.check_output([cli, "obligations", path], timeout=120))
    row, = (r for r in report["obligations"] if "::parse_digits::" in r["subject"]
            and ":sequence-index-bounds:" in r["identity"])
    return row


row = proof(source)
if row["status"] != "PASS" or row["freshness"] != "current" or row.get("fallback"):
    raise SystemExit(row)
verified = subprocess.run([cli, "verify", source], capture_output=True, timeout=120)
if verified.returncode not in (0, 1):
    raise SystemExit(verified.stderr[:500])
if {r["obligation"]: r["status"] for r in json.loads(verified.stdout)}.get(row["identity"]) != "PASS":
    raise SystemExit("Verifier disagrees on the decimal window")


def uint(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


tests = []
buf = b"4294967295x429496729607"
maximum = 2**64 - 1
for start in (0, 1, 9, 10, 11, 21, 22, 23, maximum):
    for count in (0, 1, 2, 9, 10, 11, maximum):
        for limit in (start, 23, maximum):
            part = buf[:limit][start:start + count]
            valid = (count <= 10 and len(part) == count and part.isdigit() and int(part) < 2**32)
            tests.append(case(f"digits_{len(tests)}", "digits", list(map(uint, (start, count, limit))),
                              uint(int(part) + 1 if valid else 0), module="proofs.digit_window"))
with tempfile.TemporaryDirectory() as directory:
    run(Path(__file__).with_name("digit_window.mncs"), tests, Path(directory))

# Isolate the two actual functions so mutations cannot alter imported proofs.
text = source.read_text()
fixture = ("mncs 0.19;\nmodule proofs.window;\n"
           + next(line for line in text.splitlines() if line.startswith("record DigOut "))
           + "\n" + text[text.index("fn parse_digits("):text.index("\n}", text.index("fn extend_digits(")) + 2])
with tempfile.TemporaryDirectory() as directory:
    path = Path(directory) / "window.mncs"
    for old, new, safe in (
        ("i < len && acc.valid", "acc.valid && len > i", True),
        ("i < len && acc.valid", "!(i >= len || !acc.valid)", True),
        ("i < len && acc.valid", "i < len || acc.valid", False),
        ("i < len && acc.valid", "i <= len && acc.valid", False),
        ("i < len && acc.valid", "i < buflen && acc.valid", False),
        ("len > 10", "len > 18446744073709551615", False),
        ("start +% len > hlen", "start +% len > buflen", False),
        ("start +% i, 0", "start +% i, 1", False),
        ("start +% i, 0", "start +% len, 0", False),
    ):
        if fixture.count(old) != 1:
            raise SystemExit(("fixture drift", old))
        path.write_text(fixture.replace(old, new))
        if (proof(path)["status"] == "PASS") != safe:
            raise SystemExit(("unexpected window decision", new))
