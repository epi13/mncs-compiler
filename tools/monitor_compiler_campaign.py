#!/usr/bin/env python3
"""Sample host pressure during a long compiler succession run."""
import argparse
import json
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

def sample(artifact):
    mem = {line.split(":")[0]:int(line.split()[1])*1024
           for line in Path("/proc/meminfo").read_text().splitlines()
           if line.startswith(("MemAvailable:","SwapFree:","SwapTotal:"))}
    handles, unused, maximum = map(int, Path("/proc/sys/fs/file-nr").read_text().split())
    disk = shutil.disk_usage(".")
    return {"sampled_at":datetime.now(timezone.utc).isoformat(),
        "ram_available_bytes":mem["MemAvailable"], "swap_free_bytes":mem["SwapFree"],
        "swap_total_bytes":mem["SwapTotal"], "open_file_handles":handles-unused,
        "file_table_maximum":maximum, "disk_available_bytes":disk.free,
        "disk_total_bytes":disk.total, "loadavg":Path("/proc/loadavg").read_text().strip(),
        "artifact_bytes":artifact.stat().st_size if artifact.exists() else 0}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--log",type=Path,required=True)
    p.add_argument("--artifact",type=Path,required=True)
    p.add_argument("--samples",type=int,default=26)
    p.add_argument("--interval",type=int,default=60)
    a=p.parse_args()
    assert 1 <= a.samples <= 28 and 1 <= a.interval <= 60
    a.log.parent.mkdir(parents=True,exist_ok=True)
    for i in range(a.samples):
        s=sample(a.artifact)
        with a.log.open("a") as f:
            f.write(json.dumps(s,separators=(",",":"))+"\n")
        if s["ram_available_bytes"] < 4*2**30 or s["swap_free_bytes"] < 2**30 or s["disk_available_bytes"] < 5*2**30 or s["open_file_handles"] > s["file_table_maximum"]*.8:
            print("Resource pressure threshold reached",json.dumps(s),flush=True)
            return 2
        if s["artifact_bytes"]:
            print("Fixed-point artifact observed",flush=True)
            break
        if i+1 < a.samples:
            time.sleep(a.interval)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
