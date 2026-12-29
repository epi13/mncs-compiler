"""Recover pinned compiler source generations without repository history."""
import json
from pathlib import Path
import subprocess
import tempfile

import gen9


PATCHES = {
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


def restore(sources, generation, expected):
    patch = (gen9.ROOT / "bootstrap" / (generation + ".patch")).read_bytes()
    if gen9.digest(patch) != PATCHES[generation]:
        raise ValueError(generation + " bootstrap patch drift")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, data in sources:
            if not name or Path(name).name != name or name in (".", ".."):
                raise ValueError("invalid bootstrap source label")
            (root / name).write_bytes(data)
        subprocess.run(["git", "apply", "--unidiff-zero", "-"], cwd=root, input=patch, check=True)
        result = [(name, (root / name).read_bytes()) for name, _ in sources]
    return pin(result, expected, generation)


def historical(receipt, std, *, gen10):
    divmod = json.loads(gen9.DIVMOD.read_bytes())["stages"][0]["closure"]
    sources = restore(checkout(std), "divmod", divmod)
    original = receipt if gen10 else json.loads(gen9.GEN10.read_bytes())
    sources = restore(sources, "original", [[r["source_id"], r["sha256"]] for r in original["sources"]])
    if gen10:
        return sources
    return restore(sources, "gen9", [[r["source_id"], r["sha256"]] for r in receipt["sources"]])
