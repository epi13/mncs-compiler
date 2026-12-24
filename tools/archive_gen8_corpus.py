#!/usr/bin/env python3
"""Retain the exact Stage-0 behavioral corpus and source proof for Gen 8."""
import argparse
import gzip
import hashlib
import json
import shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parent.parent
WORK=ROOT/".build/campaign-artifacts"
DIR=ROOT/"artifacts/gen8"
ARCH=DIR/"stage0-corpus.json.gz"
PROOF=DIR/"stage0-corpus.sources.json"
MANIFEST=DIR/"stage0-corpus.manifest.json"

def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=("pack","restore"))
    a=p.parse_args()
    corpus=WORK/"gen8-stage0-corpus.json"
    proof=WORK/"gen8-stage0-corpus.sources.json"
    if a.action=="pack":
        assert not MANIFEST.exists()
        data=json.loads(proof.read_text())
        assert sha(corpus)==data["corpus_sha256"]
        DIR.mkdir(parents=True,exist_ok=True)
        with corpus.open("rb") as src, ARCH.open("wb") as dst:
            with gzip.GzipFile(filename="",fileobj=dst,mode="wb",mtime=0) as gz:
                shutil.copyfileobj(src,gz,1048576)
        shutil.copyfile(proof,PROOF)
        m={"schema_version":"mncs.compiler.stage0-corpus-archive/1",
            "corpus_sha256":sha(corpus),"archive_sha256":sha(ARCH),
            "archive_bytes":ARCH.stat().st_size,"source_proof_sha256":sha(PROOF)}
        MANIFEST.write_text(json.dumps(m,indent=2)+"\n")
    else:
        m=json.loads(MANIFEST.read_text())
        assert sha(ARCH)==m["archive_sha256"] and sha(PROOF)==m["source_proof_sha256"]
        WORK.mkdir(parents=True,exist_ok=True)
        if corpus.exists(): assert sha(corpus)==m["corpus_sha256"]
        else:
            tmp=corpus.with_suffix(".tmp")
            with gzip.open(ARCH,"rb") as src,tmp.open("wb") as dst:
                shutil.copyfileobj(src,dst,1048576)
            assert sha(tmp)==m["corpus_sha256"]
            tmp.replace(corpus)
        if proof.exists(): assert sha(proof)==m["source_proof_sha256"]
        else: shutil.copyfile(PROOF,proof)
    print(json.dumps(m,indent=2))

if __name__=="__main__":
    main()
