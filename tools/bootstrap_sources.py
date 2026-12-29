"""Recover pinned compiler source generations without repository history."""
import json
from pathlib import Path
import re

import gen9


PATCHES = {
    "provider-stack": "82a7e70080e411742639d03e281aeb6ca67dfb284ef658904679091363c30a43",
    "binary32": "f504e6a0df2ba8d4f6515dcfc535f36cc07c66595f9a1a0a558df977a397d874",
    "divmod": "3cff28dfad4d9feedaec8a91dbbef72c7535f440f291c15a4d8a1f156d910bac",
    "original": "a52c6bbd09ebf186dab92ff2c140ee1156ff03e05b37a4565d7f5580fa15746b",
    "gen9": "580976c47497f6623722247db484ffa35078baa847b5d04e8efe2f71e5bd2e04",
}


def pin(sources, expected, label):
    if [[name, gen9.digest(data)] for name, data in sources] != expected:
        raise ValueError(label + " source drift")
    return sources


def checkout(std):
    # Verify the label table before using any of its entries as paths.
    raw = gen9.CHECKOUT.read_bytes()
    if gen9.digest(raw) != gen9.CHECKOUT_RECEIPT_SHA256:
        raise ValueError("checkout rebuild receipt drift")
    expected = json.loads(raw)["stages"][1]["closure"]
    sources = []
    for i, (name, _) in enumerate(expected):
        directory = std if i < 3 else gen9.ROOT / "src/compiler"
        source = directory / name[3:]
        if i == len(expected) - 1:
            source = gen9.ROOT / "bootstrap" / name
        sources.append((name, source.read_bytes()))
    return pin(sources, expected, "checkout")


def apply_delta(sources, patch):
    """Apply only exact, ordered, same-name hunks to the supplied byte buffers."""
    files = dict(sources)
    if len(files) != len(sources) or any(not name or Path(name).name != name
                                         or name in (".", "..") for name in files):
        raise ValueError("invalid bootstrap source label")
    lines = iter(patch.splitlines(keepends=True))
    header = next(lines, None)
    seen = set()
    while header is not None:
        match = re.fullmatch(rb"--- a/([a-zA-Z0-9_.]+)\n", header)
        if not match or next(lines, None) != b"+++ b/" + match[1] + b"\n":
            raise ValueError("invalid bootstrap file header")
        name = match[1].decode("ascii")
        if name not in files or name in seen:
            raise ValueError("unexpected bootstrap file")
        seen.add(name)
        original = files[name].splitlines(keepends=True)
        output = []
        cursor = 0
        header = next(lines, b"")
        while True:
            hunk = re.fullmatch(rb"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@\n", header)
            if not hunk:
                raise ValueError("invalid bootstrap hunk")
            start, removed, target, added = map(int, hunk.groups(b"1"))
            # Empty ranges refer to the gap after the indicated line.
            start -= int(removed != 0)
            target -= int(added != 0)
            if not cursor <= start <= len(original) or target != len(output) + start - cursor:
                raise ValueError("bootstrap hunk offset drift")
            output.extend(original[cursor:start])
            before, after = [], []
            header = next(lines, None)
            while header is not None and header[:1] in (b" ", b"+", b"-") and not header.startswith(b"--- a/"):
                if header[:1] != b"+":
                    before.append(header[1:])
                if header[:1] != b"-":
                    after.append(header[1:])
                header = next(lines, None)
            cursor = start + removed
            if len(before) != removed or len(after) != added or before != original[start:cursor]:
                raise ValueError("bootstrap hunk content drift")
            output.extend(after)
            if header is None or not header.startswith(b"@@"):
                break
        files[name] = b"".join(output + original[cursor:])
    return list(files.items())


def restore(sources, generation, expected):
    patch = (gen9.ROOT / "bootstrap" / (generation + ".patch")).read_bytes()
    if gen9.digest(patch) != PATCHES[generation]:
        raise ValueError(generation + " bootstrap patch drift")
    return pin(apply_delta(sources, patch), expected, generation)


def historical(receipt, std, *, gen10):
    divmod = json.loads(gen9.DIVMOD.read_bytes())["stages"][0]["closure"]
    sources = restore(checkout(std), "divmod", divmod)
    original = receipt if gen10 else json.loads(gen9.GEN10.read_bytes())
    sources = restore(sources, "original", [[r["source_id"], r["sha256"]] for r in original["sources"]])
    if gen10:
        return sources
    return restore(sources, "gen9", [[r["source_id"], r["sha256"]] for r in receipt["sources"]])
