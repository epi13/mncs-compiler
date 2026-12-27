"""Interrupt real EmbeddedStore publication around a VM-backed generation move."""
import argparse
import json
import os
from pathlib import Path
from types import SimpleNamespace
import tempfile
from unittest.mock import patch

from mncs_store import embedded, EmbeddedStore, StoreResultCode
from mncs_store.session import StoreSession
from check import build, invoke


def exercise(args, root, session, point, expected):
    disk = root / "store"
    calls = []

    def replace(src, dst, *extra, **options):
        if Path(src).name != "generation.stage":
            return os.replace(src, dst, *extra, **options)
        if calls or Path(dst) != disk / "generations/0000000000000001":
            raise ValueError("unexpected publication")
        exe = root / "move"
        build(Path(dst).parent, exe, Path(src))
        invoke(args, root, exe, Path(dst).name, b"", 0)
        calls.append(point)

    def interrupt(name):
        if name == point:
            raise embedded.CrashInjected(name)

    # Substitute only the generation move in this test. The real Store owns
    # encoding, journaling, HEAD publication, validation and reopen decisions.
    proxy = SimpleNamespace(**vars(os))
    proxy.replace = replace
    record = dict(domain_schema=b"test.domain/1", domain_identity=b"fault",
                  descriptor=b"test-descriptor/1", payload=b"window")
    with patch.object(embedded, "os", proxy):
        try:
            with EmbeddedStore(disk, session=session, failpoint=interrupt) as writer:
                writer.put_bound_object(**record, expected_generation=0)
        except embedded.CrashInjected as error:
            if str(error) != point or calls != [point]:
                raise
        else:
            raise ValueError("failpoint not reached")
    for attempt in range(2):
        with EmbeddedStore(disk, session=session) as reader:
            items = [obj.payload for obj in reader.current_objects()]
            if (reader.current_generation != expected or items != ([b"window"] if expected else [])
                    or any((disk / "staging").iterdir()) or not reader.verify()["ok"]):
                raise ValueError((point, attempt, reader.current_generation, items))
            if not attempt:
                recovery = reader.recovery_result.name
            else:
                result = reader.put_bound_object(**dict(record, domain_identity=b"next"),
                                                 expected_generation=expected)
                if result.code != StoreResultCode.COMMITTED or not reader.verify()["ok"]:
                    raise ValueError("post-recovery publication failed")
    print(json.dumps(dict(point=point, generation=expected, recovery=recovery,
                          reopened=True, followup=True)), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("vm", type=Path)
    parser.add_argument("library", type=Path)
    args = parser.parse_args()
    session = StoreSession()
    try:
        print(session.backend, session.artifact_sha256, flush=True)
        for point, generation in [
            ("after_generation_replace_before_journal_state_1", 0),
            ("after_generation_publication", 0),
            ("after_head_replace_before_directory_sync", 1),
            ("after_head_publication", 1),
        ]:
            with tempfile.TemporaryDirectory() as tmp:
                exercise(args, Path(tmp), session, point, generation)
    finally:
        session.close()


if __name__ == "__main__":
    main()
