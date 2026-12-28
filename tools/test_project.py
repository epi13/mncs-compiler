#!/usr/bin/env python3
"""Native bounded project snapshot vs current Stage-0 module resolver.

Python only builds typed request values and compares compiler outputs. The
project/module/import interpretation remains in MNCS or the Rust oracle.

Focused modes (`resolution`, `imported-identity`, `imported-sequence`,
`match-ssa`, `operations`) run natural-granularity subsets with their own probe and
scratch snapshot; the default with no mode runs the full canonical
closure. Verification obligations bind one mode each. The `route`
meta-mode selects affected modes from the obligation inventory and runs
them on one resident probe; an empty selection runs nothing.
"""
import backend_policy
import contextlib
import hashlib
import copy
import json
import os
import selectors
import signal
from pathlib import Path
from datetime import datetime, timezone
import subprocess
import tempfile
import time
from probe_paths import PROJECT_MODULES, bind_lexer_library, probe_cache_directory, probe_toolchain_identity_root

try:
    import resource
except ImportError:  # pragma: no cover - Windows transport probes remain unbounded.
    resource = None

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN_ID = os.environ.get("MNCS_CAMPAIGN_ID", datetime.now(timezone.utc).strftime("%Y%m%d"))

_DEFAULT_TOOLCHAIN_ROOT = Path(
    os.environ.get(
        "MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT",
        probe_toolchain_identity_root(ROOT),
    )
).expanduser()
BOOTSTRAP_TARGET = Path(
    os.environ.get(
        "MNCS_BOOTSTRAP_TARGET_DIR",
        _DEFAULT_TOOLCHAIN_ROOT / ".bootstrap" / "target",
    )
).expanduser()
os.chdir(ROOT)
os.environ.setdefault("MNCS_PROBE_MODULES", PROJECT_MODULES)
os.environ.setdefault("MNCS_PROBE_EXECUTION_MODULES", "mncs.compiler.project.v1,mncs.compiler.ssa.v1")
os.environ.setdefault("MNCS_PROBE_BACKEND", backend_policy.resolve("project"))
os.environ.setdefault("MNCS_PROBE_GENERIC_SEEDS", json.dumps([
    {"module": "mncs.compiler.project.v1", "function": "compile_project",
     "type_arguments": [
         {"kind": "nat", "value": 1024},
         {"kind": "nat", "value": 1024},
     ]},
    {"module": "mncs.compiler.ssa.v1", "function": "verify_function",
     "type_arguments": [{"kind": "nat", "value": 1024}, {"kind": "nat", "value": 1024}]},
]))


def byte_sequence(raw):
    return {"sequence": {"values": [{"byte": {"value": value}} for value in raw]}}


_BYTE_JSON = [f'{{"byte":{{"value":{value}}}}}'.encode() for value in range(256)]


def encode_byte_sequence_json(raw):
    return b'{"sequence":{"values":[' + b",".join(_BYTE_JSON[b] for b in raw) + b"]}}"


def byte_sequence_hex(raw):
    return {"sequence_hex": raw.hex()}


def encode_byte_sequence_hex_json(raw):
    return b'{"sequence_hex":"' + raw.hex().encode("ascii") + b'"}'


def decode_project_object(obj):
    """Collapse typed wire tags in one pass during json.loads."""
    if len(obj) == 1:
        tag, payload = next(iter(obj.items()))
        if tag == "record":
            return dict(payload["fields"])
        if tag == "finite":
            return {"$v": payload["discriminant"], "$p": dict(payload.get("payload", []))}
        if tag == "sequence":
            return payload["values"]
        if tag in ("byte", "integer", "boolean"):
            return payload["value"]
    return obj


# CP-0021: the project entry consumes one flat page array plus per-module
# page descriptors. Fixtures transport each module as canonical pages at
# the requested stride (default 1024: one page per fixture module).
PAGE_BOUND = 1024
STRIDE_DEFAULT = 1024


def verification_provenance():
    """Bind a Project test result to the exact Compiler and Stage-0 inputs."""
    git_root = subprocess.check_output(
        ["git", "rev-parse", "--show-toplevel"], cwd=ROOT,
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    compiler_revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT,
        text=True, stderr=subprocess.DEVNULL,
    ).strip()
    compiler_branch = subprocess.check_output(
        ["git", "branch", "--show-current"], cwd=ROOT,
        text=True, stderr=subprocess.DEVNULL,
    ).strip()

    source_root = ROOT / "src" / "compiler"
    source_files = sorted(
        source_root.glob("*.mncs"), key=lambda candidate: candidate.name.encode()
    )
    source_hashes = {
        candidate.relative_to(ROOT).as_posix():
            hashlib.sha256(candidate.read_bytes()).hexdigest()
        for candidate in source_files
    }
    lock_path = ROOT / "mncs-language.lock.json"
    lock_bytes = lock_path.read_bytes()
    lock = json.loads(lock_bytes)
    probe_path = Path(os.environ.get(
        "MNCS_PROBE_BIN",
        BOOTSTRAP_TARGET / "release" / "mncs-compiler-stage0-probe",
    )).expanduser()
    if not probe_path.is_absolute():
        probe_path = ROOT / probe_path
    probe_hash = (
        hashlib.sha256(probe_path.read_bytes()).hexdigest()
        if probe_path.is_file() else None
    )

    return {
        "schema_version": "mncs.compiler.project-verification-provenance/1",
        "compiler": {
            "git_root": git_root,
            "revision": compiler_revision,
            "branch": compiler_branch,
        },
        "compiler_sources": {
            "root": "src/compiler",
            "count": len(source_hashes),
            "sha256": source_hashes,
        },
        "stage0": {
            "locked_revision": lock["revision"],
            "lock_sha256": hashlib.sha256(lock_bytes).hexdigest(),
            "probe_path": str(probe_path),
            "probe_sha256": probe_hash,
        },
        "harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    }


def integer(n):
    return {"integer": {"type": {"bits": 64, "signed": False}, "value": n}}


def pages_value(chunks):
    return {"sequence": {"values": [byte_sequence(chunk) for chunk in chunks]}}


def classify_probe_exit(return_code, stderr_tail=b""):
    """Classify child exits without inferring causes from a signal alone."""
    tail = stderr_tail.lower()
    if (return_code == -signal.SIGABRT
            and b"memory allocation" in tail
            and b" failed" in tail):
        return "RESOURCE_EXHAUSTED", "allocator reported a failed memory allocation"
    if return_code in (-signal.SIGINT, -signal.SIGTERM):
        return "INTERRUPTED", f"child terminated by signal {-return_code}"
    if return_code == -signal.SIGKILL:
        return "UNKNOWN", "child received SIGKILL; the cause is not established"
    if return_code is not None and return_code > 0:
        return "FAILURE", f"child exited with status {return_code} before a response"
    if return_code is not None and return_code < 0:
        return "UNKNOWN", f"child terminated by signal {-return_code}; the cause is not established"
    return "UNKNOWN", "child exited without a protocol response"


def chunk(data, stride):
    assert stride >= 1
    return [data[i:i + stride] for i in range(0, len(data), stride)] or []


def discover_sources(root):
    """Host boundary: enumerate files, read exact bytes, and sort stable IDs."""
    discovered = []
    for path in root.rglob("*.mncs"):
        source_id = path.relative_to(root).as_posix()
        discovered.append((source_id, path, path.read_bytes()))
    return sorted(discovered, key=lambda item: item[0].encode())


def decode(value):
    if "record" in value:
        return {key: decode(item) for key, item in value["record"]["fields"]}
    if "finite" in value:
        finite = value["finite"]
        return {"$v": finite["discriminant"], "$p": {key: decode(item) for key, item in finite.get("payload", [])}}
    if "sequence" in value:
        return [decode(item) for item in value["sequence"]["values"]]
    if "boolean" in value:
        return value["boolean"]["value"]
    return next(iter(value.values()))["value"]


def flist(value, nil=0, cons=1):
    items = []
    while value["$v"] == cons:
        items.append(value["$p"]["head"])
        value = value["$p"]["tail"]
    assert value["$v"] == nil, value
    return items


def identity_text(identity):
    assert identity["valid"] is True and identity["len"] > 0, identity
    return bytes(identity["bytes"][:identity["len"]]).decode()


PROJECT_MODULE = "mncs.compiler.project.v1"
SSA_MODULE = "mncs.compiler.ssa.v1"


def _filtered_seeds(raw, module):
    try:
        seeds = json.loads(raw or "[]")
    except ValueError:
        return raw
    return json.dumps([seed for seed in seeds
                       if seed.get("module") == module])


class Probe:
    """Transport pair: one retained JIT session per execution module.

    CP-0024 previously required splitting project and SSA into separate
    processes because Cranelift JIT finalization overflowed on far
    relocations. The default now keeps both sessions together so this
    workload continues to guard the repaired backend. Set
    MNCS_PROBE_SPLIT_EXECUTION_SESSIONS=1 only to compare the isolated
    retention behavior with historical evidence.
    """

    def __init__(self):
        base = os.environ.copy()
        bind_lexer_library(base, ROOT)
        if base.get("MNCS_PROBE_BACKEND") == "reference_interpreter":
            base.pop("MNCS_PROBE_BACKEND", None)
        base.setdefault("MNCS_PROBE_CACHE_DIR", str(probe_cache_directory(ROOT)))
        base.setdefault(
            "MNCS_PROBE_TOOLCHAIN_IDENTITY_ROOT",
            str(probe_toolchain_identity_root(ROOT)),
        )
        configured = [part.strip() for part in
                      base.get("MNCS_PROBE_EXECUTION_MODULES", "").split(",")
                      if part.strip()]
        self._split = (
            os.environ.get("MNCS_PROBE_SPLIT_EXECUTION_SESSIONS", "0") == "1"
            and PROJECT_MODULE in configured
            and SSA_MODULE in configured
        )
        self._execution_modules = configured
        self._telemetry = os.environ.get("MNCS_PROBE_TELEMETRY", "0") == "1"
        try:
            self._request_timeout_s = float(os.environ.get("MNCS_PROBE_REQUEST_TIMEOUT_S", "0"))
        except ValueError as error:
            raise ValueError("MNCS_PROBE_REQUEST_TIMEOUT_S must be a positive number") from error
        if self._request_timeout_s < 0:
            raise ValueError("MNCS_PROBE_REQUEST_TIMEOUT_S must be a positive number")
        try:
            self._address_space_limit_bytes = int(os.environ.get("MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES", "0"))
        except ValueError as error:
            raise ValueError("MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES must be a positive integer") from error
        if self._address_space_limit_bytes < 0:
            raise ValueError("MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES must be a positive integer")
        self.request_observations = []
        self.process_observations = {}
        self._stdout_buffers = {}
        self._timed_out_pids = set()
        self._spawn_elapsed_ns = 0
        if self._split:
            project_env = dict(base)
            project_env["MNCS_PROBE_EXECUTION_MODULES"] = PROJECT_MODULE
            project_env["MNCS_PROBE_GENERIC_SEEDS"] = _filtered_seeds(
                base.get("MNCS_PROBE_GENERIC_SEEDS"), PROJECT_MODULE)
            ssa_env = dict(base)
            ssa_env["MNCS_PROBE_EXECUTION_MODULES"] = SSA_MODULE
            ssa_env["MNCS_PROBE_GENERIC_SEEDS"] = _filtered_seeds(
                base.get("MNCS_PROBE_GENERIC_SEEDS"), SSA_MODULE)
            self._procs = {
                PROJECT_MODULE: self._spawn(project_env),
                SSA_MODULE: self._spawn(ssa_env),
            }
        else:
            self._procs = {configured[0] if configured else "single":
                           self._spawn(base)}
        self.digest = hashlib.sha256()
        self.requests = 0
        self.steps = []
        self.last_response = None

    @staticmethod
    def _spawn(env):
        started = time.monotonic_ns()
        command = [env.get("MNCS_PROBE_BIN", str(BOOTSTRAP_TARGET / "release" / "mncs-compiler-stage0-probe"))]
        kwargs = {
            "stdin": subprocess.PIPE,
            "stdout": subprocess.PIPE,
            "text": False,
            "start_new_session": (os.name == "posix"),
            "env": env,
        }
        address_space_limit = int(env.get("MNCS_PROBE_MAX_ADDRESS_SPACE_BYTES", "0"))
        if address_space_limit and os.name == "posix" and resource is not None:
            def apply_child_limit():
                _, hard_limit = resource.getrlimit(resource.RLIMIT_AS)
                effective_limit = (
                    min(address_space_limit, hard_limit)
                    if hard_limit != resource.RLIM_INFINITY
                    else address_space_limit
                )
                resource.setrlimit(resource.RLIMIT_AS, (effective_limit, effective_limit))
            kwargs["preexec_fn"] = apply_child_limit
        stderr_path = env.get("MNCS_PROBE_STDERR_PATH")
        if stderr_path:
            with open(stderr_path, "ab", buffering=0) as stderr_file:
                proc = subprocess.Popen(command, stderr=stderr_file, **kwargs)
        else:
            proc = subprocess.Popen(command, **kwargs)
        proc._mncs_stderr_path = stderr_path
        proc._mncs_spawn_elapsed_ns = time.monotonic_ns() - started
        return proc

    @staticmethod
    def _proc_snapshot(pid):
        """Read low-rate Linux child observations; unavailable fields stay UNKNOWN."""
        snapshot = {
            "status": "UNKNOWN",
            "cpu_time_ns": None,
            "rss_bytes": None,
            "rss_high_water_bytes": None,
            "fd_count": None,
            "io_read_bytes": None,
            "io_write_bytes": None,
            "threads": None,
            "process_start_ticks": None,
        }
        if not Path("/proc").is_dir():
            snapshot["reason"] = "Linux /proc is unavailable"
            return snapshot
        proc_root = Path("/proc") / str(pid)
        try:
            stat = (proc_root / "stat").read_text()
            # comm is parenthesized and may contain spaces or parentheses.
            fields = stat[stat.rfind(")") + 2:].split()
            ticks = os.sysconf("SC_CLK_TCK")
            snapshot["cpu_time_ns"] = (int(fields[11]) + int(fields[12])) * 1_000_000_000 // ticks
            snapshot["process_start_ticks"] = int(fields[19])
            status = {}
            for line in (proc_root / "status").read_text().splitlines():
                key, _, value = line.partition(":")
                if key in {"VmRSS", "VmHWM", "Threads"}:
                    status[key] = value.strip().split()[0]
            snapshot["rss_bytes"] = int(status["VmRSS"]) * 1024 if "VmRSS" in status else None
            snapshot["rss_high_water_bytes"] = int(status["VmHWM"]) * 1024 if "VmHWM" in status else None
            snapshot["threads"] = int(status["Threads"]) if "Threads" in status else None
            snapshot["fd_count"] = len(list((proc_root / "fd").iterdir()))
            io = {}
            for line in (proc_root / "io").read_text().splitlines():
                key, _, value = line.partition(":")
                io[key] = value.strip()
            snapshot["io_read_bytes"] = int(io["read_bytes"]) if "read_bytes" in io else None
            snapshot["io_write_bytes"] = int(io["write_bytes"]) if "write_bytes" in io else None
            snapshot["status"] = "OBSERVED"
        except (FileNotFoundError, PermissionError, ProcessLookupError) as error:
            snapshot["reason"] = f"process observation unavailable: {type(error).__name__}"
        except (OSError, ValueError, IndexError, KeyError) as error:
            snapshot["reason"] = f"process observation incomplete: {type(error).__name__}"
        return snapshot

    @staticmethod
    def _cgroup_snapshot(pid):
        """Capture cgroup v2 context and mark its attribution as scope-level."""
        result = {"status": "UNKNOWN", "path": None, "attribution": "cgroup scope, not child-specific"}
        if not Path("/proc").is_dir():
            result["reason"] = "Linux /proc is unavailable"
            return result
        try:
            rows = (Path("/proc") / str(pid) / "cgroup").read_text().splitlines()
            unified = next((row.split(":", 2)[2] for row in rows if row.startswith("0::")), None)
            if unified is None:
                result["reason"] = "unified cgroup v2 path unavailable"
                return result
            root = Path("/sys/fs/cgroup") / unified.lstrip("/")
            result.update({"status": "OBSERVED", "path": unified})
            for name in ("memory.current", "memory.max", "cpu.max", "cpu.stat", "memory.events", "memory.pressure", "cpu.pressure", "io.pressure"):
                try:
                    result[name.replace(".", "_")] = (root / name).read_text().strip()
                except (FileNotFoundError, PermissionError, OSError):
                    result[name.replace(".", "_")] = "UNKNOWN"
            host_pressure = {}
            for name in ("cpu", "memory", "io"):
                try:
                    host_pressure[name] = Path(f"/proc/pressure/{name}").read_text().strip()
                except (FileNotFoundError, PermissionError, OSError):
                    host_pressure[name] = "UNKNOWN"
            result["host_pressure"] = host_pressure
        except (FileNotFoundError, PermissionError, OSError, IndexError) as error:
            result["reason"] = f"cgroup observation unavailable: {type(error).__name__}"
        return result

    @classmethod
    def _process_identity(cls, proc):
        identity = {"pid": proc.pid, "start_ticks": None, "executable": None, "cmdline": None}
        try:
            snapshot = cls._proc_snapshot(proc.pid)
            identity["start_ticks"] = snapshot.get("process_start_ticks")
            identity["executable"] = os.readlink(f"/proc/{proc.pid}/exe")
            identity["cmdline"] = [part.decode(errors="replace") for part in
                                   Path(f"/proc/{proc.pid}/cmdline").read_bytes().split(b"\0") if part]
        except (FileNotFoundError, PermissionError, OSError):
            pass
        return identity

    @staticmethod
    def _resource_limits(pid):
        limits = {}
        try:
            for line in Path(f"/proc/{pid}/limits").read_text().splitlines()[1:]:
                label, _, values = line.partition("  ")
                if label.strip() in {"Max cpu time", "Max address space", "Max resident set", "Max open files"}:
                    limits[label.strip()] = " ".join(values.split())
            return {"status": "OBSERVED", "values": limits}
        except (FileNotFoundError, PermissionError, OSError) as error:
            return {"status": "UNKNOWN", "reason": type(error).__name__}

    @staticmethod
    def _request_kind(request):
        if isinstance(request, dict) and "execution_status" in request:
            return "retained_session_admission"
        if isinstance(request, dict) and "project_oracle" in request:
            return "stage0_project_oracle"
        if isinstance(request, dict) and "record_types" in request:
            return "record_type_identity_admission"
        target = request.get("target", {}) if isinstance(request, dict) else {}
        if isinstance(target, dict):
            return f"{target.get('module', 'unknown')}::{target.get('function', 'unknown')}"
        return "probe_request"

    def _kill_timed_out(self, proc):
        self._timed_out_pids.add(proc.pid)
        try:
            if os.name == "posix":
                os.killpg(proc.pid, signal.SIGTERM)
            else:
                proc.terminate()
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)

    @staticmethod
    def _stderr_tail(proc, limit_bytes=8192):
        path = getattr(proc, "_mncs_stderr_path", None) or os.environ.get("MNCS_PROBE_STDERR_PATH")
        if not path:
            return b""
        try:
            with open(path, "rb") as stderr_file:
                stderr_file.seek(0, os.SEEK_END)
                stderr_file.seek(max(0, stderr_file.tell() - limit_bytes))
                return stderr_file.read(limit_bytes)
        except OSError:
            return b""

    def _readline(self, proc, timeout_s, observation):
        buffer = self._stdout_buffers.setdefault(proc.pid, bytearray())
        started = time.monotonic_ns()
        deadline = started + int(timeout_s * 1_000_000_000) if timeout_s else None
        next_sample = started
        sample_count = 0
        sample_overhead_ns = 0
        samples = []
        scan_pos = 0
        selector = selectors.DefaultSelector()
        selector.register(proc.stdout, selectors.EVENT_READ, "stdout")
        try:
            while True:
                newline = buffer.find(b"\n", scan_pos)
                if newline >= 0:
                    if newline == len(buffer) - 1:
                        buffer.pop()
                        line = buffer
                        self._stdout_buffers[proc.pid] = bytearray()
                    else:
                        line = bytes(buffer[:newline])
                        del buffer[:newline + 1]
                    observation["wait_elapsed_ns"] = time.monotonic_ns() - started
                    observation["sample_count"] = sample_count
                    observation["sample_overhead_ns"] = sample_overhead_ns
                    observation["samples"] = samples
                    if self._telemetry:
                        observation["final_process"] = self._proc_snapshot(proc.pid)
                        observation["cgroup_after"] = self._cgroup_snapshot(proc.pid)
                    observation["return_code_at_response"] = proc.poll()
                    return line
                scan_pos = len(buffer)
                now = time.monotonic_ns()
                if self._telemetry and now >= next_sample:
                    sampled_at = time.monotonic_ns()
                    samples.append(self._proc_snapshot(proc.pid))
                    sample_overhead_ns += time.monotonic_ns() - sampled_at
                    sample_count += 1
                    next_sample = now + 500_000_000
                if deadline is not None and now >= deadline:
                    observation["wait_elapsed_ns"] = now - started
                    observation["sample_count"] = sample_count
                    observation["sample_overhead_ns"] = sample_overhead_ns
                    observation["samples"] = samples
                    observation["cgroup_after"] = self._cgroup_snapshot(proc.pid) if self._telemetry else None
                    observation["final_process"] = self._proc_snapshot(proc.pid) if self._telemetry else None
                    self._kill_timed_out(proc)
                    observation["termination"] = "INTERRUPTED_BY_PROBE_TIMEOUT"
                    observation["return_code"] = proc.returncode
                    raise ProbeTimeout(observation)
                interval = 0.25 if deadline is None else min(0.25, max(0.0, (deadline - now) / 1e9))
                ready = selector.select(interval)
                if ready:
                    block = os.read(proc.stdout.fileno(), 1048576)
                    if not block:
                        observation["wait_elapsed_ns"] = time.monotonic_ns() - started
                        observation["sample_count"] = sample_count
                        observation["sample_overhead_ns"] = sample_overhead_ns
                        observation["samples"] = samples
                        observation["final_process"] = self._proc_snapshot(proc.pid) if self._telemetry else None
                        observation["cgroup_after"] = self._cgroup_snapshot(proc.pid) if self._telemetry else None
                        observation["termination"] = "CHILD_EXITED_WITHOUT_RESPONSE"
                        observation["return_code"] = proc.poll()
                        raise ProbeExited(observation)
                    buffer.extend(block)
                if not ready and proc.poll() is not None:
                    observation["wait_elapsed_ns"] = time.monotonic_ns() - started
                    observation["sample_count"] = sample_count
                    observation["sample_overhead_ns"] = sample_overhead_ns
                    observation["samples"] = samples
                    observation["final_process"] = self._proc_snapshot(proc.pid) if self._telemetry else None
                    observation["cgroup_after"] = self._cgroup_snapshot(proc.pid) if self._telemetry else None
                    observation["termination"] = "CHILD_EXITED_WITHOUT_RESPONSE"
                    observation["return_code"] = proc.returncode
                    raise ProbeExited(observation)
        finally:
            selector.close()

    def _route(self, request):
        if not self._split:
            return next(iter(self._procs.values()))
        target = request.get("target", {}) if isinstance(request, dict) else {}
        if target.get("module") == SSA_MODULE:
            return self._procs[SSA_MODULE]
        return self._procs[PROJECT_MODULE]

    @staticmethod
    def _digest_payload(result):
        # Semantic-only digest: execution responses digest returned values;
        # status responses digest topology counts; oracle responses are
        # backend-independent and digest whole.
        if "returned" in result:
            return result["returned"]
        if "retained_sessions" in result:
            return {"modules": result.get("modules"),
                    "retained_sessions": result["retained_sessions"]}
        return result

    @staticmethod
    def _decode_reply_bytes(line, *, use_project_hook=True):
        """Decode one probe reply line, honoring self-describing compact encoding."""
        is_compact = line.endswith(b'"value_encoding":"compact"}')
        if is_compact or not use_project_hook:
            result = json.loads(line)
            if isinstance(result, dict):
                result.pop("value_encoding", None)
        else:
            result = json.loads(line, object_hook=decode_project_object)
        return result, ("compact" if is_compact else "tagged")

    def send_encoded_decoded(self, encoded, *, module=PROJECT_MODULE, record_digest=True, count_request=True):
        """Send pre-encoded JSONL request bytes and decode the reply in one pass."""
        proc = self._route({"target": {"module": module}})
        observation = {
            "request_index": self.requests,
            "kind": "native_project_encoded",
            "process": self._process_identity(proc) if self._telemetry else {"pid": proc.pid},
            "status": "UNKNOWN",
            "request_bytes": len(encoded) - (1 if encoded.endswith(b"\n") else 0),
            "reply_bytes": None,
        }
        if self._telemetry:
            observation["cgroup_before"] = self._cgroup_snapshot(proc.pid)
            observation["initial_process"] = self._proc_snapshot(proc.pid)
            observation["resource_limits"] = self._resource_limits(proc.pid)
        write_started = time.monotonic_ns()
        proc.stdin.write(encoded)
        proc.stdin.flush()
        observation["request_write_ns"] = time.monotonic_ns() - write_started
        try:
            line = self._readline(proc, self._request_timeout_s, observation)
        except (ProbeTimeout, ProbeExited) as error:
            if isinstance(error, ProbeTimeout):
                observation["status"] = "TIMEOUT"
                observation["classification_reason"] = "request deadline expired"
            else:
                status, reason = classify_probe_exit(
                    error.observation.get("return_code"), self._stderr_tail(proc)
                )
                observation["status"] = status
                observation["classification_reason"] = reason
            if self._telemetry:
                self._summarize_resources(observation)
            self.request_observations.append(observation)
            self.process_observations[str(proc.pid)] = observation
            raise
        observation["reply_bytes"] = len(line)
        digest_started = time.monotonic_ns()
        if record_digest:
            self.digest.update(hashlib.sha256(encoded).digest())
            self.digest.update(hashlib.sha256(line).digest())
        observation["digest_ns"] = time.monotonic_ns() - digest_started
        parse_started = time.monotonic_ns()
        result, response_encoding = self._decode_reply_bytes(line)
        del line
        observation["response_encoding"] = response_encoding
        observation["response_parse_ns"] = time.monotonic_ns() - parse_started
        observation["status"] = "RESPONSE_RECEIVED"
        observation["response_status"] = result.get("status") if isinstance(result, dict) else None
        observation["execution_steps"] = result.get("steps") if isinstance(result, dict) else None
        if self._telemetry:
            observation["final_process"] = self._proc_snapshot(proc.pid)
            observation["cgroup_after"] = self._cgroup_snapshot(proc.pid)
            self._summarize_resources(observation)
        self.request_observations.append(observation)
        self.process_observations[str(proc.pid)] = observation
        if count_request:
            self.requests += 1
        self.last_response = result
        return result

    def send(self, request):
        if isinstance(request, dict) and "execution_status" in request:
            result = self._status()
            self.digest.update(json.dumps([request, self._digest_payload(result)], sort_keys=True).encode())
            self.requests += 1
            return result
        proc = self._route(request)
        return self._send_one(proc, request)

    def _status(self):
        statuses = {}
        for name, proc in self._procs.items():
            response = self._send_one(
                proc, {"execution_status": True}, record_digest=False, count_request=False)
            statuses[name] = response
        if not self._split:
            return next(iter(statuses.values()))
        backends = {status.get("backend") for status in statuses.values()}
        return {
            "backend": next(iter(backends)) if len(backends) == 1 else sorted(backends),
            "modules": sum(status.get("modules", 0) for status in statuses.values()),
            "retained_sessions": sum(status.get("retained_sessions", 0)
                                     for status in statuses.values()),
        }

    def _send_one(self, proc, request, *, record_digest=True, count_request=True):
        kind = self._request_kind(request)
        observation = {
            "request_index": self.requests,
            "kind": kind,
            "process": self._process_identity(proc) if self._telemetry else {"pid": proc.pid},
            "status": "UNKNOWN",
            "request_bytes": None,
        }
        if self._telemetry:
            observation["cgroup_before"] = self._cgroup_snapshot(proc.pid)
            observation["initial_process"] = self._proc_snapshot(proc.pid)
            observation["resource_limits"] = self._resource_limits(proc.pid)
        encode_started = time.monotonic_ns()
        encoded = json.dumps(request, separators=(",", ":")).encode() + b"\n"
        observation["request_encode_ns"] = time.monotonic_ns() - encode_started
        observation["request_bytes"] = len(encoded) - 1
        write_started = time.monotonic_ns()
        proc.stdin.write(encoded)
        proc.stdin.flush()
        observation["request_write_ns"] = time.monotonic_ns() - write_started
        try:
            line = self._readline(proc, self._request_timeout_s, observation)
        except (ProbeTimeout, ProbeExited) as error:
            if isinstance(error, ProbeTimeout):
                observation["status"] = "TIMEOUT"
                observation["classification_reason"] = "request deadline expired"
            else:
                status, reason = classify_probe_exit(
                    error.observation.get("return_code"), self._stderr_tail(proc)
                )
                observation["status"] = status
                observation["classification_reason"] = reason
            if self._telemetry:
                self._summarize_resources(observation)
            self.request_observations.append(observation)
            self.process_observations[str(proc.pid)] = observation
            raise
        parse_started = time.monotonic_ns()
        result, response_encoding = self._decode_reply_bytes(line, use_project_hook=False)
        observation["response_encoding"] = response_encoding
        observation["response_parse_ns"] = time.monotonic_ns() - parse_started
        digest_started = time.monotonic_ns()
        if record_digest:
            self.digest.update(json.dumps([request, self._digest_payload(result)], sort_keys=True).encode())
        observation["digest_ns"] = time.monotonic_ns() - digest_started
        observation["status"] = "RESPONSE_RECEIVED"
        observation["response_status"] = result.get("status") if isinstance(result, dict) else None
        observation["execution_steps"] = result.get("steps") if isinstance(result, dict) else None
        if self._telemetry:
            observation["final_process"] = self._proc_snapshot(proc.pid)
            observation["cgroup_after"] = self._cgroup_snapshot(proc.pid)
            self._summarize_resources(observation)
        self.last_response = result
        if count_request:
            self.requests += 1
        self.request_observations.append(observation)
        self.process_observations[str(proc.pid)] = observation
        return result

    @staticmethod
    def _summarize_resources(observation):
        snapshots = [observation.get("initial_process", {})]
        snapshots.extend(observation.get("samples", []))
        snapshots.append(observation.get("final_process", {}))
        result = {"sample_count": sum(1 for sample in snapshots if sample.get("status") == "OBSERVED")}
        for source, target in (("rss_bytes", "peak_rss_bytes"),
                               ("rss_high_water_bytes", "max_kernel_rss_high_water_bytes"),
                               ("fd_count", "peak_fd_count"),
                               ("threads", "peak_threads")):
            values = [sample[source] for sample in snapshots if sample.get(source) is not None]
            result[target] = max(values) if values else None
        first_cpu = next((sample for sample in snapshots if sample.get("cpu_time_ns") is not None), None)
        last_cpu = next((sample for sample in reversed(snapshots) if sample.get("cpu_time_ns") is not None), None)
        result["cpu_time_delta_ns"] = (
            max(0, last_cpu["cpu_time_ns"] - first_cpu["cpu_time_ns"])
            if first_cpu and last_cpu else None)
        for key, target in (("io_read_bytes", "io_read_bytes_delta"),
                            ("io_write_bytes", "io_write_bytes_delta")):
            first = next((sample for sample in snapshots if sample.get(key) is not None), None)
            last = next((sample for sample in reversed(snapshots) if sample.get(key) is not None), None)
            result[target] = max(0, last[key] - first[key]) if first and last else None
        observation["resource_summary"] = result

    def native(self, request):
        result = self.send(request)
        assert result["status"] == "returned", result
        self.steps.append(result["steps"])
        return decode(result["returned"][0])

    def close(self):
        for proc in self._procs.values():
            if proc.poll() is None:
                proc.stdin.close()
        for proc in self._procs.values():
            return_code = proc.wait(timeout=60)
            self.process_observations.setdefault(str(proc.pid), {})["close_return_code"] = return_code
            if return_code != 0 and proc.pid not in self._timed_out_pids:
                raise AssertionError(f"Stage-0 probe exited with status {return_code}")


class ProbeTimeout(TimeoutError):
    """A bounded execution wait expired; this is operational, not semantic."""

    def __init__(self, observation):
        super().__init__(f"probe request timed out after {observation.get('wait_elapsed_ns', 0) / 1e9:.3f}s")
        self.observation = observation


class ProbeExited(RuntimeError):
    """The child exited before producing a complete protocol response."""

    def __init__(self, observation):
        super().__init__(f"probe child exited without response ({observation.get('return_code')})")
        self.observation = observation


def identity_map(probe):
    records = probe.send({"record_types": "mncs.compiler.project.v1"})
    return {record["name"]: record for record in records}


def record(identities, name, fields):
    type_info = identities[name]
    return {
        "record": {
            "type_identity": type_info["identity"],
            "name": name,
            "fields": [[key, value] for key, value in fields.items()],
        }
    }


def wire_field(value, name):
    return next(item for key, item in value["record"]["fields"] if key == name)


def set_wire_field(value, name, replacement):
    fields = value["record"]["fields"]
    for index, (key, _) in enumerate(fields):
        if key == name:
            fields[index] = [key, replacement]
            return
    raise KeyError(name)


def wire_sequence(value):
    return value["sequence"]["values"]


def wire_flist(value, nil=0, cons=1):
    items = []
    while True:
        finite = value["finite"]
        if finite["discriminant"] == nil:
            return items
        assert finite["discriminant"] == cons, finite
        payload = {key: item for key, item in finite.get("payload", [])}
        items.append(payload["head"])
        value = payload["tail"]


def set_wire_variant_field(value, name, replacement):
    payload = value["finite"].get("payload", [])
    for index, (key, _) in enumerate(payload):
        if key == name:
            payload[index] = [key, replacement]
            return
    raise KeyError(name)


def wire_number(value):
    return next(iter(value.values()))["value"]


def verify_ssa_function(probe, source, function, stride=STRIDE_DEFAULT):
    raw = source.encode()
    total = len(raw)
    chunks = chunk(raw, stride)
    assert chunks or total == 0
    return probe.native({
        "schema_version": "0.1",
        "target": {"module": "mncs.compiler.ssa.v1", "function": "verify_function"},
        "arguments": [pages_value(chunks), integer(stride), integer(total), function],
        "type_arguments": [{"kind": "nat", "value": PAGE_BOUND}, {"kind": "nat", "value": 1024}],
        "step_budget": 8_000_000,
    })


def source_value(identities, source_id, path, page_start, page_count, stride, total, *, compact_request=False):
    seq_enc = byte_sequence_hex if compact_request else byte_sequence
    return record(identities, "ProjectSource", {
        "source_id": seq_enc(source_id.encode()),
        "source_path": seq_enc(path.encode()),
        "page_start": integer(page_start),
        "page_count": integer(page_count),
        "stride": integer(stride),
        "total": integer(total),
    })


def encode_project_request_bytes(
    identities,
    sources,
    *,
    stride=STRIDE_DEFAULT,
    page_bound=PAGE_BOUND,
    target_index=None,
    target_module=PROJECT_MODULE,
    target_function=None,
    extra_arguments=(),
    step_budget=8_000_000,
    compact_request=False,
):
    """Encode a Project request directly to JSONL bytes without per-byte dicts."""
    flat = []
    descriptors = []
    for source_id, _, text in sources:
        chunks = chunk(text, stride)
        descriptors.append((source_id, len(flat), len(chunks), stride, len(text)))
        flat.extend(chunks)
    seq_enc = byte_sequence_hex if compact_request else byte_sequence
    page_json_enc = encode_byte_sequence_hex_json if compact_request else encode_byte_sequence_json
    snapshot = record(identities, "ProjectSnapshot", {
        "fingerprint": seq_enc(hashlib.sha256(
            b"".join(len(source[2]).to_bytes(8, "big") + source[2] for source in sources)
        ).hexdigest().encode()),
        "sources": {"sequence": {"values": [
            source_value(
                identities, source_id, source_id, start, count, st, total,
                compact_request=compact_request,
            )
            for source_id, start, count, st, total in descriptors
        ]}},
    })
    snapshot_bytes = json.dumps(snapshot, separators=(",", ":")).encode()
    pages_bytes = (
        b'{"sequence":{"values":['
        + b",".join(page_json_enc(page) for page in flat)
        + b"]}}"
    )
    args_parts = [snapshot_bytes, pages_bytes]
    if target_index is not None:
        args_parts.append(json.dumps(integer(target_index), separators=(",", ":")).encode())
    args_parts.extend(json.dumps(arg, separators=(",", ":")).encode() for arg in extra_arguments)
    target_bytes = json.dumps({
        "module": target_module,
        "function": target_function or ("compile_project_target" if target_index is not None else "compile_project"),
    }, separators=(",", ":")).encode()
    type_args = json.dumps([
        {"kind": "nat", "value": page_bound},
        {"kind": "nat", "value": stride},
    ], separators=(",", ":")).encode()
    return (
        b'{"schema_version":"0.1","target":'
        + target_bytes
        + b',"arguments":['
        + b",".join(args_parts)
        + b'],"type_arguments":'
        + type_args
        + b',"step_budget":'
        + str(step_budget).encode()
        + b"}\n"
    )


def request_value(identities, sources, stride=STRIDE_DEFAULT):
    flat = []
    descriptors = []
    for source_id, _, text in sources:
        chunks = chunk(text, stride)
        descriptors.append((source_id, len(flat), len(chunks), stride, len(text)))
        flat.extend(chunks)
    project = record(identities, "ProjectSnapshot", {
        "fingerprint": byte_sequence(hashlib.sha256(
            b"".join(len(source[2]).to_bytes(8, "big") + source[2] for source in sources)
        ).hexdigest().encode()),
        "sources": {"sequence": {"values": [
            source_value(identities, source_id, source_id, start, count, st, total)
            for source_id, start, count, st, total in descriptors
        ]}},
    })
    return {
        "schema_version": "0.1",
        "target": {"module": "mncs.compiler.project.v1", "function": "compile_project"},
        "arguments": [project, pages_value(flat)],
        "type_arguments": [
            # Profile 0.18 caps generic sequence bounds at PAGE_BOUND.
            # Per-module slices share the same bound independently.
            {"kind": "nat", "value": PAGE_BOUND},
            {"kind": "nat", "value": 1024},
        ],
        "step_budget": 8_000_000,
    }


def check_operations(project_root, probe, identities):
    """CP-0019: authorized compiler operations reach proof, typed TOp,
    CFG, kind-9 SSA, and SSA verification; corruptions are rejected and
    the unauthorized twin matches Stage-0 at the same span."""
    operation_source = (
        "mncs 0.18; module demo.operations; "
        "record Artifact { count: u64 } "
        "fn kind_of(i: u64) -> (r: u64) capability fs effect fs_list authorized_by fs { return fs_entry_kind_at(i); } "
        "fn size_of(i: u64) -> (r: u64) capability fs effect fs_list authorized_by fs { return fs_entry_size_at(i); } "
        "fn mtime_of(i: u64) -> (r: u64) capability fs effect fs_list authorized_by fs { return fs_entry_mtime_at(i); } "
        "fn load(p: [byte; up_to 1024], s: [byte; up_to 64]) -> (r: Artifact) capability a effect structured_read authorized_by a { return structured_read(p, s); } "
        "fn store(p: [byte; up_to 1024], s: [byte; up_to 64], v: Artifact) -> (r: u64) capability a effect structured_write authorized_by a { return structured_write(p, s, v); }"
    )
    assert len(operation_source.encode()) <= 1024, len(operation_source.encode())
    operation_probe = Probe()
    try:
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-operations.mncs").write_text(operation_source)
        operation_native = operation_probe.native(request_value(identities, discover_sources(project_root)))
        operation_wire_project = copy.deepcopy(operation_probe.last_response["returned"][0])
        operation_modules = flist(operation_native["modules"])
        operation_module = next(module for module in operation_modules if module["source_index"] == 0)
        operation_ssa = operation_module["value_ssa"]
        assert operation_native["valid"] is True, operation_native["diagnostics"]
        assert operation_native["value_ssa_valid"] is True, operation_ssa
        assert operation_ssa["valid"] is True and operation_ssa["verified_function_count"] == 5, operation_ssa
        operation_oracle = probe.send({"project_oracle": {"root": operation_source, "modules": {}}})
        assert operation_oracle["valid"] is True, operation_oracle
        assert operation_oracle["ssa"] is not None

        # Proof reaches typed TOp nodes with canonical operation identity.
        tops = [op for body in flist(operation_module["flow"]["proof"]["tops"]) for op in flist(body)]
        top_ops = [op["$p"] for op in tops if "slot" in op.get("$p", {})]
        assert len(top_ops) == 5, tops
        assert sorted(op["slot"] for op in top_ops) == [0, 1, 2, 3, 4], top_ops
        for op in top_ops:
            name = operation_source[op["ns"]:op["ne"]]
            assert identity_text(op["identity"]) == f"mncs:0.2:operation::{name}", op
        operation_functions = flist(operation_ssa["functions"])

        def operation_instructions(function_name):
            function = next(item for item in operation_functions
                            if identity_text(item["identity"]).endswith(f"::{function_name}"))
            return [instruction for block in flist(function["blocks"])
                    for instruction in flist(block["instructions"])
                    if instruction["kind"] == 9]

        operation_operators = {
            name: [(instruction["operator"], instruction["argc"])
                   for instruction in operation_instructions(name)]
            for name in ("kind_of", "size_of", "mtime_of", "load", "store")
        }
        assert operation_operators == {
            "kind_of": [(0, 1)], "size_of": [(3, 1)], "mtime_of": [(4, 1)],
            "load": [(1, 2)], "store": [(2, 3)],
        }, operation_operators
        for name in ("kind_of", "size_of", "mtime_of", "load", "store"):
            for instruction in operation_instructions(name):
                op_name = operation_source[instruction["binding_start"]:instruction["binding_end"]]
                assert identity_text(instruction["identity"]) == f"mncs:0.2:operation::{op_name}", instruction
                assert len(flist(instruction["inputs"])) == instruction["argc"], instruction
                assert instruction["nominal_identity"]["valid"] is False, instruction
        load_ty = operation_instructions("load")[0]["ty"]
        assert load_ty["$v"] == 3, load_ty

        operation_wire_modules = wire_flist(wire_field(operation_wire_project, "modules"))
        operation_wire_module = next(module for module in operation_wire_modules
                                     if wire_number(wire_field(module, "source_index")) == 0)
        operation_wire_ssa = wire_field(operation_wire_module, "value_ssa")
        operation_wire_functions = wire_flist(wire_field(operation_wire_ssa, "functions"))

        def operation_rejected(name, source_function, mutate):
            candidate = copy.deepcopy(next(
                function for function in operation_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith(f"::{source_function}")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(operation_probe, operation_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def op_instruction(function):
            return next(inst for block in wire_flist(wire_field(function, "blocks"))
                        for inst in wire_flist(wire_field(block, "instructions"))
                        if wire_number(wire_field(inst, "kind")) == 9)

        def mutate_op_slot(function):
            set_wire_field(op_instruction(function), "operator",
                           {"integer": {"type": {"bits": 64, "signed": False}, "value": 9}})

        def mutate_op_identity_invalid(function):
            identity = wire_field(op_instruction(function), "identity")
            set_wire_field(identity, "valid", {"boolean": {"value": False}})

        def mutate_op_identity_mismatch(function):
            donor = next(item for item in operation_wire_functions
                         if identity_text(decode(wire_field(item, "identity"))).endswith("::size_of"))
            donor_instruction = next(inst for block in wire_flist(wire_field(donor, "blocks"))
                                     for inst in wire_flist(wire_field(block, "instructions"))
                                     if wire_number(wire_field(inst, "kind")) == 9)
            set_wire_field(op_instruction(function), "identity",
                           copy.deepcopy(wire_field(donor_instruction, "identity")))

        def mutate_op_arity(function):
            set_wire_field(op_instruction(function), "argc",
                           {"integer": {"type": {"bits": 64, "signed": False}, "value": 2}})

        def mutate_op_result_type(function):
            instruction = op_instruction(function)
            refs = wire_flist(wire_field(instruction, "inputs"))
            assert len(refs) == 3, len(refs)
            value_id = wire_number(wire_field(refs[2], "value"))
            nominal_ty = copy.deepcopy(next(
                wire_field(value, "ty") for value in wire_flist(wire_field(function, "values"))
                if wire_number(wire_field(value, "id")) == value_id))
            set_wire_field(instruction, "ty", nominal_ty)
            result_id = wire_number(wire_field(instruction, "result"))
            result_value = next(value for value in wire_flist(wire_field(function, "values"))
                                if wire_number(wire_field(value, "id")) == result_id)
            set_wire_field(result_value, "ty", copy.deepcopy(nominal_ty))

        def mutate_op_input_type(function):
            instruction = op_instruction(function)
            refs = wire_flist(wire_field(instruction, "inputs"))
            assert len(refs) == 3, len(refs)
            path_ref = copy.deepcopy(wire_field(refs[0], "value"))
            set_wire_field(refs[1], "value", path_ref)

        def mutate_op_provenance(function):
            instruction = op_instruction(function)
            end = wire_number(wire_field(instruction, "binding_end"))
            set_wire_field(instruction, "binding_end",
                           {"integer": {"type": {"bits": 64, "signed": False}, "value": end + 1}})

        operation_rejected("op_slot", "kind_of", mutate_op_slot)
        operation_rejected("op_identity_invalid", "kind_of", mutate_op_identity_invalid)
        operation_rejected("op_identity_mismatch", "kind_of", mutate_op_identity_mismatch)
        operation_rejected("op_arity", "kind_of", mutate_op_arity)
        operation_rejected("op_result_type", "store", mutate_op_result_type)
        operation_rejected("op_input_type", "store", mutate_op_input_type)
        operation_rejected("op_provenance", "size_of", mutate_op_provenance)
        operation_positive = verify_ssa_function(
            operation_probe, operation_source,
            next(function for function in operation_wire_functions
                 if identity_text(decode(wire_field(function, "identity"))).endswith("::store")))
        assert operation_positive is True

        # Unauthorized twin: the same operation without its declared
        # effect fails natively with kind 53 where Stage-0 reports
        # MNE257, at the same source span.
        denied_source = (
            "mncs 0.18; module demo.denied; "
            "fn kind_of(i: u64) -> (r: u64) capability fs { return fs_entry_kind_at(i); }"
        )
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-denied.mncs").write_text(denied_source)
        denied_native = operation_probe.native(request_value(identities, discover_sources(project_root)))
        denied_module = next(module for module in flist(denied_native["modules"])
                             if module["source_index"] == 0)
        denied_obligations = flist(denied_module["flow"]["proof"]["obls"])
        denied_kind = next(item for item in denied_obligations if item["kind"] == 53)
        denied_oracle = probe.send({"project_oracle": {"root": denied_source, "modules": {}}})
        assert denied_native["valid"] is False
        assert denied_oracle["valid"] is False, denied_oracle
        stage0_denied = next(item for item in denied_oracle["diagnostics"] if item["code"] == "MNE257")
        op_start = denied_source.index("fs_entry_kind_at(i)")
        op_span = [op_start, op_start + len("fs_entry_kind_at(i)")]
        assert [denied_kind["start"], denied_kind["end"]] == op_span, denied_kind
        assert [stage0_denied["span"]["start"], stage0_denied["span"]["end"]] == op_span, stage0_denied
        operation_case = {
            "native_project_valid": operation_native["valid"],
            "native_value_ssa_valid": operation_native["value_ssa_valid"],
            "stage0_project_valid": operation_oracle["valid"],
            "verified_functions": operation_ssa["verified_function_count"],
            "operation_operators": {name: pairs for name, pairs in operation_operators.items()},
            "covered": ["fs metadata operations", "nominal Artifact structured read", "nominal Artifact structured write", "canonical operation identity in proof and SSA", "binding-span provenance"],
            "corruption_rejections": ["slot", "identity invalid", "identity mismatch", "arity", "result type", "input type", "provenance"],
            "ssa_verifier_positive": operation_positive,
            "unauthorized_twin": {
                "native_obligation_kind": denied_kind["kind"],
                "native_span": [denied_kind["start"], denied_kind["end"]],
                "stage0_diagnostic": stage0_denied["code"],
                "stage0_span": [stage0_denied["span"]["start"], stage0_denied["span"]["end"]],
                "matching": True,
            },
        }
        operation_case["requests"] = operation_probe.requests
        operation_case["result_sha256"] = operation_probe.digest.hexdigest()
        operation_case["native_execution_steps_total"] = sum(operation_probe.steps)
        return operation_case
    finally:
        operation_probe.close()



# ---------------------------------------------------------------------------
# Focused runner modes.
#
# Modes: resolution, imported-identity, match-ssa, operations (plus the
# default full closure). Each mode opens its own probe and scratch project
# snapshot, runs its natural-granularity sections, and reports its own
# elapsed time, probe digest, and native step counts. Verification
# obligations bind one mode each so the incremental router can reuse or
# suppress at mode granularity; the full closure stays canonical for
# release milestones.
# ---------------------------------------------------------------------------


_DEPENDENCY_SRC = "mncs 0.18; module demo.dep; fn answer(value: u64) -> (r: u64) { return value; }"
_ROOT_SRC = "mncs 0.18; module demo.root; use demo.dep as dep; fn main() -> (r: u64) { return 1; }"
# Cross the experimental 256-byte unit ABI and reach the current Profile-0.18
# Nat ceiling (1024), exactly as the historical full-suite fixture.
_ROOT_1024_SRC = _ROOT_SRC + " " * (1024 - len(_ROOT_SRC.encode()))


class _FixtureRun:
    """One probe plus one scratch project snapshot for a runner mode."""

    def __init__(self):
        self._scratch = None
        self.probe = None
        self.identities = None
        self.project_root = None
        self.execution_status = None

    def __enter__(self):
        self._scratch = tempfile.TemporaryDirectory(prefix="mncs-project-")
        self.project_root = Path(self._scratch.name)
        self.probe = Probe()
        self.execution_status = self.probe.send({"execution_status": True})
        if os.environ.get("MNCS_PROBE_BACKEND") == "cranelift":
            assert self.execution_status["backend"] == "cranelift", self.execution_status
            expected_sessions = (
                len(self.probe._procs) if self.probe._split
                else len(self.probe._execution_modules)
            )
            assert self.execution_status["retained_sessions"] == expected_sessions, self.execution_status
        self.identities = identity_map(self.probe)
        return self

    def __exit__(self, *exc):
        try:
            if self.probe is not None:
                self.probe.close()
        finally:
            if self._scratch is not None:
                self._scratch.cleanup()
        return False


def _probe_resource_observation(probe):
    """Summarize opt-in per-child measurements without inventing missing values."""
    if not probe._telemetry:
        return {
            "schema_version": "mncs.compiler.project-resource-observation/1",
            "status": "UNKNOWN",
            "reason": "MNCS_PROBE_TELEMETRY is disabled",
        }

    children = {}
    cgroups = {}
    aggregate_maxima = (
        ("peak_rss_bytes", "peak_sampled_rss_bytes"),
        ("max_kernel_rss_high_water_bytes", "kernel_rss_high_water_bytes"),
        ("peak_fd_count", "peak_fd_count"),
        ("peak_threads", "peak_threads"),
    )
    additive = (
        ("cpu_time_delta_ns", "cpu_time_delta_ns"),
        ("io_read_bytes_delta", "io_read_bytes_delta"),
        ("io_write_bytes_delta", "io_write_bytes_delta"),
        ("sample_count", "observed_process_samples"),
    )
    for observation in probe.request_observations:
        summary = observation.get("resource_summary")
        if not isinstance(summary, dict):
            continue
        process = observation.get("process") or {}
        pid = process.get("pid")
        if pid is None:
            continue
        key = str(pid)
        child = children.setdefault(key, {
            "process": process,
            "status": "OBSERVED",
            "peak_sampled_rss_bytes": None,
            "kernel_rss_high_water_bytes": None,
            "peak_fd_count": None,
            "peak_threads": None,
            "cpu_time_delta_ns": 0,
            "io_read_bytes_delta": 0,
            "io_write_bytes_delta": 0,
            "observed_process_samples": 0,
        })
        for source, target in aggregate_maxima:
            value = summary.get(source)
            if isinstance(value, int):
                child[target] = max(child[target] or 0, value)
        for source, target in additive:
            value = summary.get(source)
            if isinstance(value, int):
                child[target] += value

        before = observation.get("cgroup_before")
        after = observation.get("cgroup_after")
        if isinstance(before, dict) or isinstance(after, dict):
            before = before if isinstance(before, dict) else {}
            after = after if isinstance(after, dict) else {}
            path_value = after.get("path") or before.get("path")
            cgroup = cgroups.setdefault(str(path_value or "unknown"), {
                "path": path_value,
                "attribution": "shared cgroup scope; values are not assigned to this child",
                "memory_current_bytes_before": None,
                "memory_current_bytes_after": None,
                "memory_max_bytes": None,
                "cpu_stat_before": None,
                "cpu_stat_after": None,
            })
            for field, source in (
                ("memory_current_bytes_before", before),
                ("memory_current_bytes_after", after),
            ):
                raw = source.get("memory_current")
                try:
                    cgroup[field] = int(raw)
                except (TypeError, ValueError):
                    pass
            for field, source, name in (
                ("memory_max_bytes", after, "memory_max"),
                ("cpu_stat_before", before, "cpu_stat"),
                ("cpu_stat_after", after, "cpu_stat"),
            ):
                value = source.get(name)
                if isinstance(value, str):
                    cgroup[field] = value

    return {
        "schema_version": "mncs.compiler.project-resource-observation/1",
        "status": "OBSERVED" if children else "UNKNOWN",
        "sampling_interval_ms": 500,
        "process_measurement": "per-child /proc samples and kernel VmHWM; CPU and I/O deltas are summed across non-overlapping requests",
        "children": [children[key] for key in sorted(children, key=int)],
        "cgroup_scopes": [cgroups[key] for key in sorted(cgroups)],
    }


def _mode_common(run):
    return {
        "requests": run.probe.requests,
        "result_sha256": run.probe.digest.hexdigest(),
        "native_execution_steps_total": sum(run.probe.steps),
        "native_execution_steps_max": max(run.probe.steps),
        "execution_mode": ("retained_" + (run.execution_status["backend"] or "unknown")) if run.execution_status["retained_sessions"] else "reference_interpreter",
        "requested_execution_backend": os.environ.get("MNCS_PROBE_BACKEND"),
        "retained_execution_sessions": run.execution_status["retained_sessions"],
        "probe_resources": _probe_resource_observation(run.probe),
    }



def _sec_basic(probe, identities, project_root):
    """Ordered snapshot, determinism, fingerprint, and signatures."""
    dependency = _DEPENDENCY_SRC
    root = _ROOT_1024_SRC
    # Create in reverse path order; the host adapter must produce the same
    # deterministic source order regardless of filesystem traversal.
    # Unlink first: modes and routes may reuse one scratch snapshot.
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "b-root.mncs").write_text(root)
    (project_root / "a-dep.mncs").write_text(dependency)
    discovered = discover_sources(project_root)
    native_request = request_value(identities, discovered)
    first = probe.native(native_request)
    second = probe.native(native_request)
    assert first == second, "project output must be deterministic for one exact snapshot"
    assert first["valid"] is True, first["diagnostics"]
    assert first["source_count"] == first["module_count"] == 2
    modules = flist(first["modules"])
    imports = flist(first["imports"])
    assert [bytes(module["source_id"]).decode() for module in modules] == ["a-dep.mncs", "b-root.mncs"]
    assert len(imports) == 1 and imports[0]["source_index"] == 1 and imports[0]["target_index"] == 0
    assert imports[0]["has_alias"] is True
    assert modules[1]["source_index"] == 1
    assert modules[0]["flow"]["proof"]["ok"] is True
    assert modules[1]["flow"]["proof"]["ok"] is True
    assert first["fingerprint_authenticated"] is False
    # A caller-supplied digest is unverified metadata; changing it
    # must not change project semantic validity.
    tampered_request = request_value(identities, discovered)
    tampered_request["arguments"][0]["record"]["fields"] = [
        [key, byte_sequence(b"0" * 64) if key == "fingerprint" else value]
        for key, value in tampered_request["arguments"][0]["record"]["fields"]
    ]
    tampered = probe.native(tampered_request)
    assert tampered["valid"] is True and tampered["fingerprint_authenticated"] is False
    native_flow = []
    for module in modules:
        source_text = discovered[module["source_index"]][2]
        header = module["flow"]["proof"]["unit"]["header"]
        native_flow.append({
            "module": source_text[header["module_start"]:header["module_end"]].decode(),
            "functions": len(flist(module["flow"]["functions"])),
            "verified": all(fn["verified"] for fn in flist(module["flow"]["functions"])),
        })
    oracle = probe.send({"project_oracle": {
        "root": root,
        "modules": {"demo.dep": dependency},
    }})
    assert oracle["valid"] is True, oracle["diagnostics"]
    assert len(oracle["module_resolutions"]) == 1, oracle["module_resolutions"]
    assert oracle["program"] is not None
    assert oracle["program"]["module"] == "demo.root"
    assert len(oracle["program"]["functions"]) == 2
    assert oracle["ssa"] is not None
    assert len(oracle["ssa"]["functions"]) == len(oracle["program"]["functions"])

    # Compare native declarations from both modules with the linked
    # Stage-0 program. Spans stay byte-based and identity ownership is
    # selected by the declaring module, not a colliding short name.
    reference_functions = {}
    for function in oracle["program"]["functions"]:
        owner = function.get("home_module") or oracle["program"]["module"]
        reference_functions[(owner, function["name"])] = function
    signature_matches = []
    for module in modules:
        source_text = discovered[module["source_index"]][2]
        unit = module["flow"]["proof"]["unit"]
        header = unit["header"]
        module_name = source_text[header["module_start"]:header["module_end"]].decode()
        for function in flist(unit["fns"]):
            signature = function["sig"]
            name = source_text[signature["name_start"]:signature["name_end"]].decode()
            reference = reference_functions[(module_name, name)]
            native_inputs = [
                {
                    "name": source_text[field["name_start"]:field["name_end"]].decode(),
                    "type": source_text[field["type_start"]:field["type_end"]].decode(),
                }
                for field in flist(signature["params"])
            ]
            native_outputs = [
                {
                    "name": source_text[field["name_start"]:field["name_end"]].decode(),
                    "type": source_text[field["type_start"]:field["type_end"]].decode(),
                }
                for field in flist(signature["results"])
            ]
            assert native_inputs == reference["inputs"], (module_name, name, native_inputs, reference["inputs"])
            assert native_outputs == reference["outputs"], (module_name, name, native_outputs, reference["outputs"])
            signature_matches.append(f"{module_name}::{name}")
    return {
        "snapshot_source_count": len(discovered),
        "snapshot_bytes": sum(len(text) for _, _, text in discovered),
        "former_unit_boundary_crossed": len(root.encode()) > 256,
        "native_modules": native_flow,
        "native_imports": [{"source_index": item["source_index"], "target_index": item["target_index"], "has_alias": item["has_alias"]} for item in imports],
        "stage0_module_resolutions": len(oracle["module_resolutions"]),
        "stage0_linked_functions": len(oracle["program"]["functions"]),
        "stage0_ssa_functions": len(oracle["ssa"]["functions"]),
        "native_signatures_matched_stage0": signature_matches,
    }
# The project resolver supplies the imported scalar signature and
# a compiler-built canonical Stage-0 callable identity.


def _sec_imported(probe, identities, project_root):
    """Imported scalar call with canonical callable identity."""
    dependency = _DEPENDENCY_SRC
    imported_caller = "mncs 0.18; module demo.imported_call; use demo.dep as dep; fn main() -> (r: u64) { return dep.answer(42); }"
    # Self-sufficient snapshot: modes and routes may run this section first.
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-dep.mncs").write_text(dependency)
    (project_root / "b-root.mncs").write_text(imported_caller)
    imported_sources = discover_sources(project_root)
    imported_native = probe.native(request_value(identities, imported_sources))
    imported_modules = flist(imported_native["modules"])
    imported_root = next(module for module in imported_modules if module["source_index"] == 1)
    imported_obligations = flist(imported_root["flow"]["proof"]["obls"])
    imported_tops = flist(imported_root["flow"]["proof"]["tops"])
    imported_ops = [op for body in imported_tops for op in flist(body)]
    imported_call_ops = [op["$p"] for op in imported_ops if "identity" in op.get("$p", {})]
    imported_oracle = probe.send({"project_oracle": {
        "root": imported_caller,
        "modules": {"demo.dep": dependency},
    }})
    assert imported_native["import_count"] == 1
    assert imported_native["valid"] is True, imported_native["diagnostics"]
    assert imported_root["flow"]["proof"]["ok"] is True, imported_obligations
    assert len(imported_call_ops) == 1, imported_ops
    resolved_call = imported_call_ops[0]
    assert resolved_call["argc"] == 1, resolved_call
    native_identity = resolved_call["identity"]
    native_identity_text = identity_text(native_identity)
    assert imported_oracle["valid"] is True, imported_oracle["diagnostics"]
    assert imported_oracle["program"] is not None
    assert len(imported_oracle["program"]["functions"]) == 2
    assert imported_oracle["ssa"] is not None
    stage0_callable = next(
        function for function in imported_oracle["program"]["functions"]
        if function["home_module"] == "demo.dep" and function["name"] == "answer"
    )
    assert native_identity_text == stage0_callable["identity"], (native_identity_text, stage0_callable)
    imported_call_identity = {
        "native_project_valid": imported_native["valid"],
        "native_import_count": imported_native["import_count"],
        "native_root_proof_ok": imported_root["flow"]["proof"]["ok"],
        "native_callable_identity": native_identity_text,
        "native_argument_count": resolved_call["argc"],
        "stage0_callable_identity": stage0_callable["identity"],
        "identity_binding": "typed call carries the exact canonical Stage-0 callable identity",
        "stage0_valid": imported_oracle["valid"],
        "stage0_diagnostics": imported_oracle["diagnostics"],
        "stage0_linked_functions": len(imported_oracle["program"]["functions"]),
        "stage0_ssa_functions": len(imported_oracle["ssa"]["functions"]),
    }

    # The imported call now reaches value SSA, with its canonical ID
    # still attached.  Exercise a branch join in the same project so
    # this checks cross-module identity and block arguments together.
    imported_ssa = imported_root["value_ssa"]
    imported_ssa_identity = imported_ssa["first_call_identity"]
    imported_ssa_identity_text = identity_text(imported_ssa_identity)
    assert imported_ssa["valid"] is True, imported_ssa
    assert imported_ssa["call_count"] == 1 and imported_ssa["has_call"] is True
    assert imported_ssa_identity_text == native_identity_text
    assert imported_ssa_identity == native_identity
    return {"resolved_imported_call": imported_call_identity}


def _sec_merge(probe, identities, project_root):
    """Imported call across a control-flow merge in verified SSA."""
    dependency = _DEPENDENCY_SRC
    merge_root = (
        "mncs 0.18; module demo.merge_root; use demo.dep as dep; "
        "fn main(flag: bool) -> (r: u64) { "
        "let value: u64 = dep.answer(17); if flag { } else { } return value; }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-dep.mncs").write_text(dependency)
    (project_root / "b-root.mncs").write_text(merge_root)
    merge_sources = discover_sources(project_root)
    merge_native = probe.native(request_value(identities, merge_sources))
    merge_wire_project = copy.deepcopy(probe.last_response["returned"][0])
    merge_modules = flist(merge_native["modules"])
    merge_module = next(module for module in merge_modules if module["source_index"] == 1)
    merge_ssa = merge_module["value_ssa"]
    merge_ssa_identity = merge_ssa["first_call_identity"]
    merge_ssa_identity_text = identity_text(merge_ssa_identity)
    merge_oracle = probe.send({"project_oracle": {
        "root": merge_root,
        "modules": {"demo.dep": dependency},
    }})
    assert merge_native["valid"] is True, merge_native["diagnostics"]
    assert merge_native["value_ssa_valid"] is True, [module["value_ssa"] for module in merge_modules]
    assert merge_module["flow"]["proof"]["ok"] is True
    assert merge_ssa["valid"] is True, merge_ssa
    assert merge_ssa["function_count"] == 1
    assert merge_ssa["call_count"] == 1 and merge_ssa["has_call"] is True
    assert merge_ssa_identity_text == "mncs:0.2:function:demo.dep::answer"
    assert merge_ssa["block_count"] >= 4, merge_ssa
    assert merge_ssa["block_parameter_count"] >= 3, merge_ssa
    merge_functions = flist(merge_ssa["functions"])
    assert len(merge_functions) == 1, merge_functions
    merge_function = merge_functions[0]
    assert merge_function["supported"] is True and merge_function["verified"] is True
    native_root_callable_identity = identity_text(merge_function["identity"])
    merge_blocks = flist(merge_function["blocks"])
    merge_values = flist(merge_function["values"])
    merge_value_ids = [value["id"] for value in merge_values]
    assert len(merge_value_ids) == len(set(merge_value_ids)) == merge_function["value_count"]
    assert set(merge_value_ids) == set(range(merge_function["value_count"]))
    merge_instructions = [
        instruction for block in merge_blocks
        for instruction in flist(block["instructions"])
    ]
    merge_calls = [instruction for instruction in merge_instructions if instruction["kind"] == 3]
    assert len(merge_calls) == 1, merge_calls
    assert merge_calls[0]["argc"] == 1
    assert len(flist(merge_calls[0]["inputs"])) == len(flist(merge_calls[0]["params"])) == 1
    assert identity_text(merge_calls[0]["identity"]) == merge_ssa_identity_text
    terminator_kinds = [block["terminator"]["$v"] for block in merge_blocks]
    assert 0 in terminator_kinds and 1 in terminator_kinds and 2 in terminator_kinds
    assert terminator_kinds.count(3) == 1, terminator_kinds

    # Check verifier rejection paths using the exact wire graph emitted
    # by project compilation. These mutations isolate definition,
    # use-before-definition, call/edge/branch/return types, and targets.
    merge_wire_modules = wire_flist(wire_field(merge_wire_project, "modules"))
    merge_wire_module = next(
        module for module in merge_wire_modules
        if wire_number(wire_field(module, "source_index")) == 1
    )
    merge_wire_ssa = wire_field(merge_wire_module, "value_ssa")
    merge_wire_functions = wire_flist(wire_field(merge_wire_ssa, "functions"))
    assert len(merge_wire_functions) == 1
    merge_wire_function = merge_wire_functions[0]
    wire_blocks = wire_flist(wire_field(merge_wire_function, "blocks"))
    wire_values = wire_flist(wire_field(merge_wire_function, "values"))
    wire_inputs = wire_flist(wire_field(merge_wire_function, "inputs"))
    wire_instructions = [
        instruction for block in wire_blocks
        for instruction in wire_flist(wire_field(block, "instructions"))
    ]
    wire_call = next(inst for inst in wire_instructions if wire_number(wire_field(inst, "kind")) == 3)
    wire_branch_block = next(block for block in wire_blocks if wire_field(block, "terminator")["finite"]["discriminant"] == 0)
    wire_branch = wire_field(wire_branch_block, "terminator")
    wire_jump_block = next(block for block in wire_blocks if wire_field(block, "terminator")["finite"]["discriminant"] == 1)
    wire_jump = wire_field(wire_jump_block, "terminator")
    wire_return_block = next(block for block in wire_blocks if wire_field(block, "terminator")["finite"]["discriminant"] == 2)
    wire_return = wire_field(wire_return_block, "terminator")
    bool_input_id = copy.deepcopy(wire_field(wire_inputs[0], "id"))
    assert wire_number(wire_field(wire_inputs[0], "kind")) == 0
    verifier_rejections = {}

    def rejected(name, mutate):
        candidate = copy.deepcopy(merge_wire_function)
        mutate(candidate)
        accepted = verify_ssa_function(probe, merge_root, candidate)
        assert accepted is False, {"case": name, "accepted": accepted}
        verifier_rejections[name] = "rejected"

    rejected("duplicate_value_id", lambda function: set_wire_field(
        wire_flist(wire_field(function, "values"))[1], "id",
        copy.deepcopy(wire_field(wire_flist(wire_field(function, "values"))[0], "id")),
    ))

    def invalidate_function_identity(function):
        identity = wire_field(function, "identity")
        set_wire_field(identity, "valid", {"boolean": {"value": False}})

    rejected("invalid_function_identity", invalidate_function_identity)

    def replace_call_input_with_result(function):
        call = next(inst for block in wire_flist(wire_field(function, "blocks"))
                    for inst in wire_flist(wire_field(block, "instructions"))
                    if wire_number(wire_field(inst, "kind")) == 3)
        set_wire_field(wire_flist(wire_field(call, "inputs"))[0], "value",
                       copy.deepcopy(wire_field(call, "result")))

    rejected("call_use_before_definition", replace_call_input_with_result)

    def replace_call_input_with_bool(function):
        call = next(inst for block in wire_flist(wire_field(function, "blocks"))
                    for inst in wire_flist(wire_field(block, "instructions"))
                    if wire_number(wire_field(inst, "kind")) == 3)
        argument = wire_flist(wire_field(call, "inputs"))[0]
        set_wire_field(argument, "value", copy.deepcopy(bool_input_id))

    rejected("imported_call_argument_type", replace_call_input_with_bool)

    def invalidate_call_identity(function):
        call = next(inst for block in wire_flist(wire_field(function, "blocks"))
                    for inst in wire_flist(wire_field(block, "instructions"))
                    if wire_number(wire_field(inst, "kind")) == 3)
        identity = wire_field(call, "identity")
        set_wire_field(identity, "valid", {"boolean": {"value": False}})

    rejected("invalid_call_identity", invalidate_call_identity)

    def replace_branch_condition_with_u64(function):
        block = next(block for block in wire_flist(wire_field(function, "blocks"))
                     if wire_field(block, "terminator")["finite"]["discriminant"] == 0)
        term = wire_field(block, "terminator")
        set_wire_variant_field(term, "condition", copy.deepcopy(wire_field(wire_call, "result")))

    rejected("branch_condition_type", replace_branch_condition_with_u64)

    def replace_branch_argument_with_bool(function):
        blocks = wire_flist(wire_field(function, "blocks"))
        block = next(block for block in blocks
                     if wire_field(block, "terminator")["finite"]["discriminant"] == 0)
        term = wire_field(block, "terminator")
        payload = {key: value for key, value in term["finite"]["payload"]}
        target = wire_number(payload["yes"])
        target_block = next(candidate for candidate in blocks
                            if wire_number(wire_field(candidate, "id")) == target)
        args = wire_flist(payload["yes_args"])
        params = wire_flist(wire_field(target_block, "parameters"))
        bool_type = wire_field(wire_inputs[0], "ty")
        mismatch = next((argument for argument, parameter in zip(args, params)
                         if wire_field(parameter, "ty") != bool_type), None)
        assert mismatch is not None, "join must carry a non-boolean value to test type rejection"
        set_wire_field(mismatch, "value", copy.deepcopy(bool_input_id))

    rejected("block_argument_type", replace_branch_argument_with_bool)

    def replace_jump_target(function):
        block = next(block for block in wire_flist(wire_field(function, "blocks"))
                     if wire_field(block, "terminator")["finite"]["discriminant"] == 1)
        set_wire_variant_field(wire_field(block, "terminator"), "target", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

    rejected("invalid_terminator_target", replace_jump_target)

    def replace_failure_target(function):
        block = next(block for block in wire_flist(wire_field(function, "blocks"))
                     if wire_field(block, "has_failure_target")["boolean"]["value"])
        set_wire_field(block, "failure_target", integer(999))

    rejected("invalid_failure_target", replace_failure_target)

    def replace_return_with_bool(function):
        block = next(block for block in wire_flist(wire_field(function, "blocks"))
                     if wire_field(block, "terminator")["finite"]["discriminant"] == 2)
        set_wire_variant_field(wire_field(block, "terminator"), "value", copy.deepcopy(bool_input_id))

    rejected("return_type", replace_return_with_bool)
    verifier_positive = verify_ssa_function(probe, merge_root, merge_wire_function)
    assert verifier_positive is True
    assert merge_oracle["valid"] is True, merge_oracle["diagnostics"]
    assert merge_oracle["ssa"] is not None
    merge_oracle_root = next(
        function for function in merge_oracle["ssa"]["functions"]
        if function.get("semantic_identity") == "mncs:0.2:function:demo.merge_root::main"
    )
    merge_oracle_blocks = merge_oracle_root["blocks"]
    merge_oracle_normal_blocks = [block for block in merge_oracle_blocks if block["path"] == "normal"]
    merge_oracle_terminators = [next(iter(block["terminator"])) for block in merge_oracle_normal_blocks]
    merge_stage0_callable = next(
        function for function in merge_oracle["program"]["functions"]
        if function["home_module"] == "demo.dep" and function["name"] == "answer"
    )
    merge_stage0_root_callable = next(
        function for function in merge_oracle["program"]["functions"]
        if (function.get("home_module") or merge_oracle["program"]["module"]) == "demo.merge_root"
        and function["name"] == "main"
    )
    assert merge_oracle["program"] is not None
    assert len(merge_oracle_blocks) == merge_ssa["block_count"], merge_oracle_root
    assert sum(next(iter(block["terminator"])) == "Failure" for block in merge_oracle_blocks) == 1, merge_oracle_root
    assert "Branch" in merge_oracle_terminators, merge_oracle_root
    assert "Return" in merge_oracle_terminators, merge_oracle_root
    assert merge_stage0_callable["identity"] == merge_ssa_identity_text
    assert native_root_callable_identity == merge_stage0_root_callable["identity"]
    multi_module_value_ssa = {
        "native_project_valid": merge_native["valid"],
        "native_project_ssa_valid": merge_native["value_ssa_valid"],
        "native_root_ssa_valid": merge_ssa["valid"],
        "native_root_blocks": merge_ssa["block_count"],
        "native_root_block_parameters": merge_ssa["block_parameter_count"],
        "native_root_values": merge_ssa["value_count"],
        "native_root_call_identity": merge_ssa_identity_text,
        "native_root_function_identity": native_root_callable_identity,
        "native_function_values_have_unique_dense_ids": True,
        "native_function_blocks_and_terminators": terminator_kinds,
        "ssa_verifier_positive": verifier_positive,
        "ssa_verifier_negative_checks": verifier_rejections,
        "stage0_project_valid": merge_oracle["valid"],
        "stage0_root_blocks": len(merge_oracle_blocks),
        "stage0_root_terminators": merge_oracle_terminators,
        "stage0_imported_callable_identity": merge_stage0_callable["identity"],
        "stage0_root_callable_identity": merge_stage0_root_callable["identity"],
        "stage0_has_branch": True,
        "stage0_has_return": True,
        "claim": "bounded imported scalar call plus structured branch/join/return verified by native value SSA; not full SSA parity",
    }
    return {"multi_module_value_ssa": multi_module_value_ssa}
# Imported parameter types participate in the same argument
# obligation/span proof as local signatures.


def _sec_argcheck(probe, identities, project_root):
    """Imported argument-type obligation with matching spans."""
    dependency = _DEPENDENCY_SRC
    mismatched_caller = "mncs 0.18; module demo.imported_call; use demo.dep as dep; fn main() -> (r: u64) { return dep.answer(true); }"
    # Self-sufficient snapshot: modes and routes may run this section first.
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-dep.mncs").write_text(dependency)
    (project_root / "b-root.mncs").write_text(mismatched_caller)
    mismatch_sources = discover_sources(project_root)
    mismatch_native = probe.native(request_value(identities, mismatch_sources))
    mismatch_modules = flist(mismatch_native["modules"])
    mismatch_root = next(module for module in mismatch_modules if module["source_index"] == 1)
    mismatch_obligations = flist(mismatch_root["flow"]["proof"]["obls"])
    mismatch = next(item for item in mismatch_obligations if item["kind"] == 26)
    mismatch_oracle = probe.send({"project_oracle": {
        "root": mismatched_caller,
        "modules": {"demo.dep": dependency},
    }})
    arg_start = mismatched_caller.index("true")
    assert mismatch_native["valid"] is False
    assert [mismatch["start"], mismatch["end"]] == [arg_start, arg_start + 4]
    # The failing proof stage explains itself at project level: one
    # ProofFailed diagnostic (discriminant 5) naming the module and
    # the proof error span.
    mismatch_diags = flist(mismatch_native["diagnostics"])
    proof_failed = [d for d in mismatch_diags if d["$v"] == 5]
    assert len(proof_failed) == 1, mismatch_diags
    assert proof_failed[0]["$p"]["source_index"] == 1, proof_failed
    assert [proof_failed[0]["$p"]["start"], proof_failed[0]["$p"]["end"]] == [arg_start, arg_start + 4], proof_failed
    assert mismatch_oracle["valid"] is False
    stage0_arg_mismatch = next(item for item in mismatch_oracle["diagnostics"] if item["code"] == "MNE133")
    assert [stage0_arg_mismatch["span"]["start"], stage0_arg_mismatch["span"]["end"]] == [arg_start, arg_start + 4]
    imported_argument_check = {
        "native_obligation_kind": mismatch["kind"],
        "native_span": [mismatch["start"], mismatch["end"]],
        "stage0_diagnostic": stage0_arg_mismatch["code"],
        "stage0_span": [stage0_arg_mismatch["span"]["start"], stage0_arg_mismatch["span"]["end"]],
        "matching": True,
    }
    return {"imported_argument_check": imported_argument_check}
# Distinguish same-spelled declarations by canonical module and
# function identity, independent of source ordering.


def _sec_names(probe, identities, project_root):
    """Same-spelled declarations resolved by canonical identity."""
    dependency = _DEPENDENCY_SRC
    flags = "mncs 0.18; module demo.flags; fn answer(value: bool) -> (r: bool) { return value; }"
    names_root = (
        "mncs 0.18; module demo.names; use demo.dep as dep; use demo.flags as flags; "
        "fn answer(value: u64) -> (r: u64) { return value; } "
        "fn local_call() -> (r: u64) { return answer(2); } "
        "fn dep_call() -> (r: u64) { return dep.answer(7); } "
        "fn flag_call() -> (r: bool) { return flags.answer(true); }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-flags.mncs").write_text(flags)
    (project_root / "b-dep.mncs").write_text(dependency)
    (project_root / "c-root.mncs").write_text(names_root)
    names_sources = discover_sources(project_root)
    names_native = probe.native(request_value(identities, names_sources))
    names_modules = flist(names_native["modules"])
    names_root_module = next(module for module in names_modules if module["source_index"] == 2)
    names_calls = []
    for tops in flist(names_root_module["flow"]["proof"]["tops"]):
        for operation in flist(tops):
            payload = operation.get("$p", {})
            if "identity" not in payload:
                continue
            names_calls.append(identity_text(payload["identity"]))
    names_oracle = probe.send({"project_oracle": {
        "root": names_root,
        "modules": {"demo.dep": dependency, "demo.flags": flags},
    }})
    assert names_native["valid"] is True, names_native["diagnostics"]
    assert names_root_module["flow"]["proof"]["ok"] is True
    assert set(names_calls) == {
        "mncs:0.2:function:demo.names::answer",
        "mncs:0.2:function:demo.dep::answer",
        "mncs:0.2:function:demo.flags::answer",
    }, names_calls
    assert names_oracle["valid"] is True, names_oracle["diagnostics"]
    namespace_collision_case = {
        "native_valid": names_native["valid"],
        "stage0_valid": names_oracle["valid"],
        "canonical_call_identities": sorted(set(names_calls)),
        "local_and_two_imported_answers_resolved_separately": True,
        "stage0_function_count": len(names_oracle["program"]["functions"]),
    }
    return {"same_short_name_owners": namespace_collision_case}
# Keep explicit reference observations for resolver edge cases.
# Missing modules are diagnosed natively. Imported nominal types
# are current known gaps and are recorded against Stage-0 rather
# than hidden behind a scalar-only success case.


def _sec_missing(probe, identities, project_root):
    """Missing-import diagnosis, native and Stage-0."""
    dependency = _DEPENDENCY_SRC
    missing_root = "mncs 0.18; module demo.missing; use demo.absent as absent; fn main() -> (r: u64) { return 1; }"
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-root.mncs").write_text(missing_root)
    missing_sources = discover_sources(project_root)
    missing_native = probe.native(request_value(identities, missing_sources))
    missing_oracle = probe.send({"project_oracle": {"root": missing_root, "modules": {}}})
    assert missing_native["valid"] is False and flist(missing_native["diagnostics"])
    assert missing_oracle["valid"] is False, missing_oracle
    missing_import_case = {
        "native_valid": missing_native["valid"],
        "native_diagnostics": flist(missing_native["diagnostics"]),
        "stage0_valid": missing_oracle["valid"],
        "stage0_diagnostics": missing_oracle["diagnostics"],
    }
    return {"missing_import": missing_import_case}


def _sec_duplicate(probe, identities, project_root):
    """Duplicate-module diagnosis and oracle map limit."""
    dependency = _DEPENDENCY_SRC
    duplicate_leaf = "mncs 0.18; module demo.duplicate; fn answer() -> (r: u64) { return 1; }"
    duplicate_root = "mncs 0.18; module demo.duplicate_user; use demo.duplicate as dup; fn main() -> (r: u64) { return dup.answer(); }"
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-first.mncs").write_text(duplicate_leaf)
    (project_root / "b-second.mncs").write_text(duplicate_leaf)
    (project_root / "c-root.mncs").write_text(duplicate_root)
    duplicate_sources = discover_sources(project_root)
    duplicate_native = probe.native(request_value(identities, duplicate_sources))
    duplicate_oracle = probe.send({"project_oracle": {
        "root": duplicate_root,
        # Stage-0's host Sources map has one source per module key, so
        # the native project case also records its duplicate-file
        # limitation instead of pretending the oracle saw both files.
        "modules": {"demo.duplicate": duplicate_leaf},
    }})
    assert duplicate_native["valid"] is False
    assert flist(duplicate_native["diagnostics"])
    assert duplicate_oracle["valid"] is True, duplicate_oracle
    duplicate_module_case = {
        "native_valid": duplicate_native["valid"],
        "native_diagnostics": flist(duplicate_native["diagnostics"]),
        "stage0_single_key_source_valid": duplicate_oracle["valid"],
        "oracle_duplicate_key_limit": "Stage-0 resolver map represents one source per declared module name",
    }
    return {"duplicate_module_definitions": duplicate_module_case}


def _sec_missing_member(probe, identities, project_root):
    """Missing imported member diagnosis."""
    dependency = _DEPENDENCY_SRC
    missing_member_root = "mncs 0.18; module demo.missing_member; use demo.dep as dep; fn main() -> (r: u64) { return dep.no_such_function(7); }"
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-dep.mncs").write_text(dependency)
    (project_root / "b-root.mncs").write_text(missing_member_root)
    missing_member_sources = discover_sources(project_root)
    missing_member_native = probe.native(request_value(identities, missing_member_sources))
    missing_member_root_module = next(
        module for module in flist(missing_member_native["modules"])
        if module["source_index"] == 1
    )
    missing_member_oracle = probe.send({"project_oracle": {
        "root": missing_member_root,
        "modules": {"demo.dep": dependency},
    }})
    assert missing_member_native["valid"] is False
    assert missing_member_oracle["valid"] is False, missing_member_oracle
    missing_member_case = {
        "native_valid": missing_member_native["valid"],
        "native_proof_obligations": flist(missing_member_root_module["flow"]["proof"]["obls"]),
        "stage0_valid": missing_member_oracle["valid"],
        "stage0_diagnostics": missing_member_oracle["diagnostics"],
    }
    return {"missing_imported_member": missing_member_case}
# A module that does not parse is invalid with a ParseFailed
# diagnostic (discriminant 4), never invalid without a reason.


def _sec_parse_failure(probe, identities, project_root):
    """Unparseable modules explain themselves in original source order."""
    dependency = _DEPENDENCY_SRC
    broken_root = "mncs 0.18; module demo.broken; fn main( -> (r: u64) { return 1; }"
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-root.mncs").write_text(broken_root)
    broken_sources = discover_sources(project_root)
    broken_native = probe.native(request_value(identities, broken_sources))
    broken_oracle = probe.send({"project_oracle": {"root": broken_root, "modules": {}}})
    broken_diags = flist(broken_native["diagnostics"])
    parse_failed = [d for d in broken_diags if d["$v"] == 4]
    assert broken_native["valid"] is False
    assert len(parse_failed) == 1, broken_diags
    assert parse_failed[0]["$p"]["source_index"] == 0, parse_failed
    assert broken_oracle["valid"] is False, broken_oracle

    # build_modules now parses from the end so prepending produces the final
    # source-ordered list without copying large ParsedModule ASTs. If multiple
    # modules fail, reverse traversal must still report the first source in
    # the request, not the first failure visited by the implementation.
    broken_first = (
        "mncs 0.18; module demo.first_broken; "
        "fn first( -> (r: u64) { return 1; }"
    )
    broken_second = (
        "mncs 0.18; module demo.second_broken; "
        "fn second( -> (r: u64) { return 2; }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-first-broken.mncs").write_text(broken_first)
    (project_root / "b-second-broken.mncs").write_text(broken_second)
    multiple_broken_sources = discover_sources(project_root)
    multiple_broken = probe.native(request_value(identities, multiple_broken_sources))
    multiple_broken_diags = flist(multiple_broken["diagnostics"])
    multiple_parse_failed = [d for d in multiple_broken_diags if d["$v"] == 4]
    assert multiple_broken["valid"] is False, multiple_broken
    assert len(multiple_parse_failed) == 1, multiple_broken_diags
    assert multiple_parse_failed[0]["$p"]["source_index"] == 0, multiple_parse_failed
    parse_failure_case = {
        "native_valid": broken_native["valid"],
        "native_diagnostics": broken_diags,
        "stage0_valid": broken_oracle["valid"],
        "stage0_diagnostics": broken_oracle["diagnostics"],
        "multiple_failures_source_ids": [source[0] for source in multiple_broken_sources],
        "multiple_failures_reported_source_index": multiple_parse_failed[0]["$p"]["source_index"],
    }
    return {"parse_failure_explains_itself": parse_failure_case}


def _sec_nominal(probe, identities, project_root):
    """Imported nominal record/finite/nested types reach SSA."""
    dependency = _DEPENDENCY_SRC
    nominal_leaf = (
        "mncs 0.18; module demo.nominal_leaf; record Inner { value: u64 } "
        "enum Choice { Some { value: u64 }, None }"
    )
    nominal_types = (
        "mncs 0.18; module demo.nominal; use demo.nominal_leaf as inner; "
        "record Outer { inner: inner.Inner, entries: [inner.Inner; 2] } "
        "fn echo_record(value: Outer) -> (r: Outer) { let copy: Outer = value; return copy; } "
        "fn echo_inner(value: inner.Inner) -> (r: inner.Inner) { return value; } "
        "fn echo_batch(value: [inner.Inner; 2]) -> (r: [inner.Inner; 2]) { return value; } "
        "fn echo_choice(value: inner.Choice) -> (r: inner.Choice) { return value; }"
    )
    nominal_root = (
        "mncs 0.18; module demo.nominal_user; use demo.nominal as types; "
        "use demo.nominal_leaf as values; "
        "fn record_call(value: types.Outer) -> (r: types.Outer) { let copy: types.Outer = value; return types.echo_record(copy); } "
        "fn inner_call(value: values.Inner) -> (r: values.Inner) { return types.echo_inner(value); } "
        "fn batch_call(value: [values.Inner; 2]) -> (r: [values.Inner; 2]) { return types.echo_batch(value); } "
        "fn finite_call(value: values.Choice) -> (r: values.Choice) { return types.echo_choice(value); }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-nominal-bridge.mncs").write_text(nominal_types)
    (project_root / "b-nominal-leaf.mncs").write_text(nominal_leaf)
    (project_root / "c-root.mncs").write_text(nominal_root)
    nominal_sources = discover_sources(project_root)
    nominal_native = probe.native(request_value(identities, nominal_sources))
    nominal_root_module = next(
        module for module in flist(nominal_native["modules"])
        if module["source_index"] == 2
    )
    nominal_oracle = probe.send({"project_oracle": {
        "root": nominal_root,
        "modules": {
            "demo.nominal": nominal_types,
            "demo.nominal_leaf": nominal_leaf,
        },
    }})
    assert nominal_oracle["valid"] is True, nominal_oracle
    assert nominal_native["valid"] is True, nominal_native["diagnostics"]
    assert nominal_native["value_ssa_valid"] is True, nominal_native
    nominal_type_case = {
        "native_valid": nominal_native["valid"],
        "native_value_ssa_valid": nominal_native["value_ssa_valid"],
        "native_diagnostics": flist(nominal_native["diagnostics"]),
        "native_proof_obligations": flist(nominal_root_module["flow"]["proof"]["obls"]),
        "stage0_valid": nominal_oracle["valid"],
        "stage0_module_resolution_count": len(nominal_oracle["module_resolutions"]),
        "coverage": [
            "imported record through a module that imports its nested field type",
            "imported finite identity",
            "imported exact sequence of a nominal type",
            "let-annotation nominal ownership",
        ],
        "coverage_gap": False,
    }

    generic_view_case = _sec_generic_sequence(probe, identities, project_root)
    return {
        "imported_record_finite_and_nested_nominal_types": nominal_type_case,
        "imported_generic_sequence_signature": generic_view_case,
    }


def _sec_generic_sequence(probe, identities, project_root):
    """Imported `up_to N` signatures preserve their symbolic view bound."""
    view_dependency = (
        "mncs 0.18; module demo.bytes; "
        "fn byte_at<N: Nat>(source: [byte; up_to N], offset: u64) -> (result: u64) { "
        "if offset < source.len { return source[offset] as u64; } return 256; }"
    )
    view_caller = (
        "mncs 0.18; module demo.view_user; use demo.bytes as bytes; "
        "fn get<N: Nat>(source: [byte; up_to N], offset: u64) -> (result: u64) { "
        "return bytes.byte_at<N>(source, offset); }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-view-dep.mncs").write_text(view_dependency)
    (project_root / "b-view-root.mncs").write_text(view_caller)
    view_native = probe.native(request_value(identities, discover_sources(project_root)))
    view_modules = flist(view_native["modules"])
    view_root = next(module for module in view_modules if module["source_index"] == 1)
    view_oracle = probe.send({"project_oracle": {
        "root": view_caller,
        "modules": {"demo.bytes": view_dependency},
    }})
    assert view_oracle["valid"] is True, view_oracle["diagnostics"]
    assert view_native["valid"] is True, view_native["diagnostics"]
    assert view_native["value_ssa_valid"] is True, view_native
    assert view_root["flow"]["proof"]["ok"] is True, view_root["flow"]["proof"]
    assert view_root["value_ssa"]["valid"] is True, view_root["value_ssa"]
    assert len(view_oracle["program"]["functions"]) == 2

    # Match the real lexer -> source.byte_at_global call shape: the imported
    # function transports two independent Nat bounds through a nested page
    # sequence.  Keep the body small so a failure identifies signature
    # transport rather than indexing or lexer behavior.
    two_bound_dependency = (
        "mncs 0.18; module demo.source; "
        "fn byte_at_global<P: Nat, N: Nat>(pages: [[byte; up_to N]; up_to P], "
        "stride: u64, total: u64, offset: u64) -> (result: u64) { return offset; }"
    )
    two_bound_caller = (
        "mncs 0.18; module demo.lexer; use demo.source as source; "
        "fn keyword_global<P: Nat, N: Nat>(pages: [[byte; up_to N]; up_to P], "
        "stride: u64, total: u64, offset: u64) -> (result: u64) { "
        "return source.byte_at_global<P, N>(pages, stride, total, offset); }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-two-bound-dep.mncs").write_text(two_bound_dependency)
    (project_root / "b-two-bound-root.mncs").write_text(two_bound_caller)
    two_bound_native = probe.native(
        request_value(identities, discover_sources(project_root)))
    two_bound_modules = flist(two_bound_native["modules"])
    two_bound_root = next(
        module for module in two_bound_modules if module["source_index"] == 1)
    two_bound_oracle = probe.send({"project_oracle": {
        "root": two_bound_caller,
        "modules": {"demo.source": two_bound_dependency},
    }})
    assert two_bound_oracle["valid"] is True, two_bound_oracle["diagnostics"]
    assert two_bound_native["valid"] is True, two_bound_native["diagnostics"]
    assert two_bound_native["value_ssa_valid"] is True, two_bound_native
    assert two_bound_root["flow"]["proof"]["ok"] is True, two_bound_root["flow"]["proof"]
    assert two_bound_root["value_ssa"]["valid"] is True, two_bound_root["value_ssa"]

    mismatched_view_caller = (
        "mncs 0.18; module demo.view_user; use demo.bytes as bytes; "
        "fn bad<N: Nat>(offset: u64) -> (result: u64) { "
        "return bytes.byte_at<N>(offset, offset); }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-view-dep.mncs").write_text(view_dependency)
    (project_root / "b-view-root.mncs").write_text(mismatched_view_caller)
    mismatch_native = probe.native(request_value(identities, discover_sources(project_root)))
    mismatch_modules = flist(mismatch_native["modules"])
    mismatch_root = next(module for module in mismatch_modules if module["source_index"] == 1)
    mismatch_obligations = flist(mismatch_root["flow"]["proof"]["obls"])
    mismatch_obligation = next(item for item in mismatch_obligations if item["kind"] == 26)
    mismatch_oracle = probe.send({"project_oracle": {
        "root": mismatched_view_caller,
        "modules": {"demo.bytes": view_dependency},
    }})
    mismatch_start = mismatched_view_caller.index("offset, offset")
    mismatch_span = [mismatch_start, mismatch_start + len("offset")]
    mismatch_diags = flist(mismatch_native["diagnostics"])
    proof_failed = next(item for item in mismatch_diags if item["$v"] == 5)
    stage0_mismatch = next(item for item in mismatch_oracle["diagnostics"] if item["code"] == "MNE133")
    assert mismatch_native["valid"] is False, mismatch_native
    assert mismatch_oracle["valid"] is False, mismatch_oracle
    assert [mismatch_obligation["start"], mismatch_obligation["end"]] == mismatch_span
    assert [proof_failed["$p"]["start"], proof_failed["$p"]["end"]] == mismatch_span
    assert [stage0_mismatch["span"]["start"], stage0_mismatch["span"]["end"]] == mismatch_span
    return {
        "positive": {
            "native_valid": view_native["valid"],
            "native_value_ssa_valid": view_native["value_ssa_valid"],
            "native_root_proof_ok": view_root["flow"]["proof"]["ok"],
            "stage0_valid": view_oracle["valid"],
            "stage0_linked_functions": len(view_oracle["program"]["functions"]),
        },
        "negative": {
            "native_valid": mismatch_native["valid"],
            "native_obligation_kind": mismatch_obligation["kind"],
            "native_span": mismatch_span,
            "stage0_valid": mismatch_oracle["valid"],
            "stage0_diagnostic": stage0_mismatch["code"],
            "stage0_span": [stage0_mismatch["span"]["start"], stage0_mismatch["span"]["end"]],
            "matching": True,
        },
        "two_bound_nested_sequence": {
            "native_valid": two_bound_native["valid"],
            "native_root_proof_ok": two_bound_root["flow"]["proof"]["ok"],
            "native_value_ssa_valid": two_bound_native["value_ssa_valid"],
            "stage0_valid": two_bound_oracle["valid"],
            "stage0_linked_functions": len(two_bound_oracle["program"]["functions"]),
        },
        "covered": "imported generic up_to view bound and two-bound nested page signature transport through call specialization",
    }

# Enum values retain their canonical nominal and variant identity
# in value SSA. Keep construction and finite-match cases in small
# project requests: the selected native runtime has a bounded
# canonical arena, and each request is independently installed.


def _sec_enum(probe, identities, project_root):
    """Enum construction and finite-match verified SSA."""
    dependency = _DEPENDENCY_SRC
    enum_probe = Probe()
    try:
        constructor_source = (
            "mncs 0.18; module demo.construct; "
            "record Box { value: u64 } "
            "enum Pair { P { left: u64, right: bool }, Empty } "
            "enum Wrapped { W { item: Box }, Empty } "
            "enum Flag { Yes { set: bool }, No } "
            "fn yes(value: bool) -> (r: Flag) { return Flag.Yes { set: value }; } "
            "fn no() -> (r: Flag) { return Flag.No; } "
            "fn no_braces() -> (r: Flag) { return Flag.No { }; } "
            "fn pair(left: u64, right: bool) -> (r: Pair) { return Pair.P { left: left, right: right }; } "
            "fn wrapped(value: Box) -> (r: Wrapped) { return Wrapped.W { item: value }; } "
            "fn repeat(value: u64, wrong: bool) -> (r: [u64; 3]) { return [value; 3]; }"
        )
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-construct.mncs").write_text(constructor_source)
        constructor_native = enum_probe.native(request_value(identities, discover_sources(project_root)))
        constructor_wire_project = copy.deepcopy(enum_probe.last_response["returned"][0])
        constructor_modules = flist(constructor_native["modules"])
        constructor_module = next(module for module in constructor_modules if module["source_index"] == 0)
        constructor_ssa = constructor_module["value_ssa"]
        assert constructor_native["valid"] is True, constructor_native["diagnostics"]
        assert constructor_native["value_ssa_valid"] is True, constructor_ssa
        assert constructor_ssa["valid"] is True and constructor_ssa["verified_function_count"] == 6, constructor_ssa
        constructor_functions = flist(constructor_ssa["functions"])
        constructor_instructions = [
            instruction for function in constructor_functions
            for block in flist(function["blocks"])
            for instruction in flist(block["instructions"])
            if instruction["kind"] == 5
        ]
        assert len(constructor_instructions) == 5, constructor_instructions
        assert all(instruction["nominal_identity"]["valid"] for instruction in constructor_instructions)
        assert all(instruction["variant_end"] > instruction["variant_start"] for instruction in constructor_instructions)
        pair_function = next(function for function in constructor_functions
                             if identity_text(function["identity"]).endswith("::pair"))
        pair_inst = next(instruction for block in flist(pair_function["blocks"])
                         for instruction in flist(block["instructions"])
                         if instruction["kind"] == 5)
        assert pair_inst["argc"] == 2
        assert len(flist(pair_inst["inputs"])) == len(flist(pair_inst["params"])) == 2
        repeat_instructions = [
            instruction for function in constructor_functions
            for block in flist(function["blocks"])
            for instruction in flist(block["instructions"])
            if instruction["kind"] == 7
        ]
        assert len(repeat_instructions) == 1, repeat_instructions
        repeat_instruction = repeat_instructions[0]
        assert repeat_instruction["operator"] == 3 and repeat_instruction["argc"] == 1
        assert repeat_instruction["ty"]["$v"] == 5 and repeat_instruction["ty"]["$p"]["length"] == 3
        constructor_oracle = probe.send({"project_oracle": {"root": constructor_source, "modules": {}}})
        assert constructor_oracle["valid"] is True, constructor_oracle

        match_source = (
            "mncs 0.18; module demo.matches; "
            "enum Flag { Yes { set: bool }, No } "
            "enum Pair { P { left: u64, right: bool }, Empty } "
            "fn is_set(value: Flag) -> (r: bool) { return match value { Yes { set: bound } => bound, No => false }; } "
            "fn ignore_set(value: Flag) -> (r: bool) { return match value { Yes { set: bound } => true, No => false }; } "
            "fn pair_left(value: Pair) -> (r: u64) { return match value { P { left: left, right: _ } => left, Empty => 0 }; } "
            "fn normalize(value: Flag) -> (r: Flag) { return match value { Yes { set: bound } => Flag.Yes { set: bound }, No => Flag.No }; } "
            "fn mixed_match(extra: u64, value: Flag) -> (r: u64) { return match value { Yes { set: _ } => extra, No => 0 }; }"
        )
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-match.mncs").write_text(match_source)
        match_native = enum_probe.native(request_value(identities, discover_sources(project_root)))
        match_wire_project = copy.deepcopy(enum_probe.last_response["returned"][0])
        match_modules = flist(match_native["modules"])
        match_module = next(module for module in match_modules if module["source_index"] == 0)
        match_ssa = match_module["value_ssa"]
        assert match_native["valid"] is True, match_native["diagnostics"]
        assert match_native["value_ssa_valid"] is True, match_ssa
        assert match_ssa["valid"] is True and match_ssa["verified_function_count"] == 5, match_ssa
        match_oracle = probe.send({"project_oracle": {"root": match_source, "modules": {}}})
        assert match_oracle["valid"] is True, match_oracle
        match_functions = flist(match_ssa["functions"])
        enum_functions = constructor_functions + match_functions
        enum_instructions = [
            instruction for function in enum_functions
            for block in flist(function["blocks"])
            for instruction in flist(block["instructions"])
            if instruction["kind"] == 5
        ]
        assert len(enum_instructions) == 7, enum_instructions
        assert all(instruction["nominal_identity"]["valid"] for instruction in enum_instructions)
        assert all(instruction["variant_end"] > instruction["variant_start"] for instruction in enum_instructions)
        enum_switch_blocks = [
            (function, block) for function in match_functions
            for block in flist(function["blocks"])
            if block["terminator"]["$v"] == 4
        ]
        enum_switches = [block["terminator"]["$p"] for _, block in enum_switch_blocks]
        assert len(enum_switches) == 5, enum_switches
        assert all(item["arm_count"] == 2 and len(flist(item["cases"])) == 2 for item in enum_switches)
        payload_instructions = [
            instruction for function in enum_functions
            for block in flist(function["blocks"])
            for instruction in flist(block["instructions"])
            if instruction["kind"] == 6
        ]
        assert len(payload_instructions) == 4, payload_instructions

        constructor_wire_modules = wire_flist(wire_field(constructor_wire_project, "modules"))
        constructor_wire_module = next(module for module in constructor_wire_modules
                                if wire_number(wire_field(module, "source_index")) == 0)
        constructor_wire_ssa = wire_field(constructor_wire_module, "value_ssa")
        constructor_wire_functions = wire_flist(wire_field(constructor_wire_ssa, "functions"))
        match_wire_modules = wire_flist(wire_field(match_wire_project, "modules"))
        match_wire_module = next(module for module in match_wire_modules
                                 if wire_number(wire_field(module, "source_index")) == 0)
        match_wire_ssa = wire_field(match_wire_module, "value_ssa")
        match_wire_functions = wire_flist(wire_field(match_wire_ssa, "functions"))

        def enum_rejected(name, mutate):
            candidate = copy.deepcopy(next(
                function for function in constructor_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith("::pair")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(enum_probe, constructor_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def mutate_enum_identity(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 5)
            identity = wire_field(instruction, "nominal_identity")
            set_wire_field(identity, "valid", {"boolean": {"value": False}})

        def mutate_enum_variant(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 5)
            set_wire_field(instruction, "variant_start", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_enum_arity(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 5)
            set_wire_field(instruction, "argc", {"integer": {"type": {"bits": 64, "signed": False}, "value": 1}})

        def mutate_enum_payload_type(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 5)
            inputs = wire_flist(wire_field(function, "inputs"))
            expected_type = wire_field(wire_flist(wire_field(instruction, "params"))[0], "ty")
            wrong_type_input = next(value for value in inputs
                                    if wire_field(value, "ty") != expected_type)
            set_wire_field(wire_flist(wire_field(instruction, "inputs"))[0], "value",
                           copy.deepcopy(wire_field(wrong_type_input, "id")))

        enum_rejected("invalid_enum_identity", mutate_enum_identity)
        enum_rejected("unknown_enum_variant", mutate_enum_variant)
        enum_rejected("enum_construction_arity", mutate_enum_arity)
        enum_rejected("enum_payload_type", mutate_enum_payload_type)

        def repeat_rejected(name, mutate):
            candidate = copy.deepcopy(next(
                function for function in constructor_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith("::repeat")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(enum_probe, constructor_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def mutate_repeat_count(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 7)
            set_wire_field(instruction, "operator", {"integer": {"type": {"bits": 64, "signed": False}, "value": 2}})

        def mutate_repeat_operand_type(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 7)
            wrong_input = next(value for value in wire_flist(wire_field(function, "inputs"))
                               if wire_field(value, "ty")["finite"]["discriminant"] == 0)
            set_wire_field(wire_flist(wire_field(instruction, "inputs"))[0],
                           "value", copy.deepcopy(wire_field(wrong_input, "id")))

        repeat_rejected("repeat_count", mutate_repeat_count)
        repeat_rejected("repeat_operand_type", mutate_repeat_operand_type)

        def enum_match_rejected(name, source_function, mutate):
            candidate = copy.deepcopy(next(
                function for function in match_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith(f"::{source_function}")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(enum_probe, match_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def mutate_match_variant(function):
            term = next(wire_field(block, "terminator")
                        for block in wire_flist(wire_field(function, "blocks"))
                        if wire_field(block, "terminator")["finite"]["discriminant"] == 4)
            payload = {key: value for key, value in term["finite"]["payload"]}
            case = wire_flist(payload["cases"])[0]
            set_wire_field(case, "variant_start", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_match_target(function):
            term = next(wire_field(block, "terminator")
                        for block in wire_flist(wire_field(function, "blocks"))
                        if wire_field(block, "terminator")["finite"]["discriminant"] == 4)
            set_wire_variant_field(term, "join_target", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_match_case_arity(function):
            term = next(wire_field(block, "terminator")
                        for block in wire_flist(wire_field(function, "blocks"))
                        if wire_field(block, "terminator")["finite"]["discriminant"] == 4)
            payload = {key: value for key, value in term["finite"]["payload"]}
            case = wire_flist(payload["cases"])[0]
            first_argument = wire_flist(wire_field(case, "arguments"))[0]
            set_wire_field(first_argument, "value", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_payload_declared_type(function):
            instruction = next(inst for block in wire_flist(wire_field(function, "blocks"))
                               for inst in wire_flist(wire_field(block, "instructions"))
                               if wire_number(wire_field(inst, "kind")) == 6)
            subject_type = copy.deepcopy(wire_field(wire_flist(wire_field(function, "inputs"))[0], "ty"))
            set_wire_field(instruction, "ty", subject_type)
            field_parameter = wire_flist(wire_field(instruction, "params"))[0]
            set_wire_field(field_parameter, "ty", copy.deepcopy(subject_type))
            result_id = wire_number(wire_field(instruction, "result"))
            result_value = next(value for value in wire_flist(wire_field(function, "values"))
                                if wire_number(wire_field(value, "id")) == result_id)
            set_wire_field(result_value, "ty", copy.deepcopy(subject_type))

        enum_match_rejected("finite_match_variant", "is_set", mutate_match_variant)
        enum_match_rejected("finite_match_join_target", "is_set", mutate_match_target)
        enum_match_rejected("finite_match_edge_arity", "is_set", mutate_match_case_arity)
        enum_match_rejected("finite_payload_declared_type", "ignore_set", mutate_payload_declared_type)
        enum_construction_case = {
            "native_project_valid": constructor_native["valid"] and match_native["valid"],
            "native_value_ssa_valid": constructor_native["value_ssa_valid"] and match_native["value_ssa_valid"],
            "stage0_project_valid": constructor_oracle["valid"] and match_oracle["valid"],
            "verified_functions": constructor_ssa["verified_function_count"] + match_ssa["verified_function_count"],
            "enum_constructor_instructions": len(enum_instructions),
            "sequence_repeat_instructions": len(repeat_instructions),
            "finite_match_switches": len(enum_switches),
            "payload_extractions": len(payload_instructions),
            "covered": ["zero payload", "zero payload with braces", "one payload", "multiple ordered fields", "nested nominal payload", "exact sequence repeat", "finite match payload binding", "wildcard payload binding", "unused payload binding", "arm result joins", "constructor inside match arm", "heterogeneous-type env across match edges"],
            "corruption_rejections": ["invalid enum identity", "unknown variant", "arity", "payload type", "finite match variant", "join target", "edge value", "payload declared type", "repeat count", "repeat operand type"],
        }
        enum_construction_case["requests"] = enum_probe.requests
        enum_construction_case["result_sha256"] = enum_probe.digest.hexdigest()
        enum_construction_case["native_execution_steps_total"] = sum(enum_probe.steps)
    finally:
        enum_probe.close()
    return {"enum_construction_value_ssa": enum_construction_case}
# Integer scalar matches lower to verified SSA switches with
# pattern, default-target, and edge checks. Small request again:
# each project request is independently installed.


def _sec_scalar(probe, identities, project_root):
    """Integer scalar-match verified SSA."""
    dependency = _DEPENDENCY_SRC
    scalar_source = (
        "mncs 0.18; module demo.scalar_matches; "
        "fn classify(value: u64) -> (r: u64) { return match value { 0 => 10, 1 => 20, _ => 30 }; } "
        "fn negated(value: i64) -> (r: i64) { return match value { -5 => 1, 0 => 0, _ => 2 }; } "
        "fn flag(value: u64) -> (r: bool) { return match value { 7 => true, _ => false }; } "
        "fn doubled(value: u64) -> (r: u64) { let twice: u64 = value + value; return match twice { 2 => 200, _ => twice }; } "
        "fn called(value: u64) -> (r: u64) { return match value { 3 => classify(value), _ => 0 }; } "
        "fn mixed_count(value: u64, flag: bool) -> (r: u64) { return match value { 0 => 10, _ => 20 }; }"
    )
    assert len(scalar_source.encode()) <= 1024, len(scalar_source.encode())
    scalar_probe = Probe()
    try:
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-scalar-match.mncs").write_text(scalar_source)
        scalar_native = scalar_probe.native(request_value(identities, discover_sources(project_root)))
        scalar_wire_project = copy.deepcopy(scalar_probe.last_response["returned"][0])
        scalar_modules = flist(scalar_native["modules"])
        scalar_module = next(module for module in scalar_modules if module["source_index"] == 0)
        scalar_ssa = scalar_module["value_ssa"]
        assert scalar_native["valid"] is True, scalar_native["diagnostics"]
        assert scalar_native["value_ssa_valid"] is True, scalar_ssa
        assert scalar_ssa["valid"] is True and scalar_ssa["verified_function_count"] == 6, scalar_ssa
        scalar_oracle = probe.send({"project_oracle": {"root": scalar_source, "modules": {}}})
        assert scalar_oracle["valid"] is True, scalar_oracle
        scalar_functions = flist(scalar_ssa["functions"])
        scalar_switch_blocks = [
            (function, block) for function in scalar_functions
            for block in flist(function["blocks"])
            if block["terminator"]["$v"] == 5
        ]
        scalar_switches = [block["terminator"]["$p"] for _, block in scalar_switch_blocks]
        assert len(scalar_switches) == 6, scalar_switches
        assert all(len(flist(item["cases"])) == item["arm_count"] for item in scalar_switches)
        for item in scalar_switches:
            cases = flist(item["cases"])
            defaults = [case for case in cases if case["is_default"] is True]
            assert len(defaults) == 1, item
            assert defaults[0]["target"] == item["default_target"], item
        negated_switch = next(item for item in scalar_switches
                              if any(case["negative"] is True for case in flist(item["cases"])))
        assert negated_switch["subject_ty"]["$v"] == 2 and negated_switch["subject_ty"]["$p"]["signed"] is True

        scalar_wire_modules = wire_flist(wire_field(scalar_wire_project, "modules"))
        scalar_wire_module = next(module for module in scalar_wire_modules
                                  if wire_number(wire_field(module, "source_index")) == 0)
        scalar_wire_ssa = wire_field(scalar_wire_module, "value_ssa")
        scalar_wire_functions = wire_flist(wire_field(scalar_wire_ssa, "functions"))

        def scalar_match_rejected(name, source_function, mutate):
            candidate = copy.deepcopy(next(
                function for function in scalar_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith(f"::{source_function}")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(scalar_probe, scalar_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def scalar_switch_term(function):
            return next(wire_field(block, "terminator")
                        for block in wire_flist(wire_field(function, "blocks"))
                        if wire_field(block, "terminator")["finite"]["discriminant"] == 5)

        def mutate_scalar_pattern(function):
            term = scalar_switch_term(function)
            payload = {key: value for key, value in term["finite"]["payload"]}
            cases = wire_flist(payload["cases"])
            set_wire_field(cases[0], "value", copy.deepcopy(wire_field(cases[1], "value")))

        def mutate_scalar_default_target(function):
            term = scalar_switch_term(function)
            set_wire_variant_field(term, "default_target", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_scalar_case_arity(function):
            term = scalar_switch_term(function)
            payload = {key: value for key, value in term["finite"]["payload"]}
            case = wire_flist(payload["cases"])[0]
            first_argument = wire_flist(wire_field(case, "arguments"))[0]
            set_wire_field(first_argument, "value", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_scalar_default_missing(function):
            term = scalar_switch_term(function)
            payload = {key: value for key, value in term["finite"]["payload"]}
            case = next(case for case in wire_flist(payload["cases"])
                        if decode(wire_field(case, "is_default")) is True)
            set_wire_field(case, "is_default", {"boolean": {"value": False}})

        scalar_match_rejected("scalar_match_pattern", "classify", mutate_scalar_pattern)
        scalar_match_rejected("scalar_match_default_target", "classify", mutate_scalar_default_target)
        scalar_match_rejected("scalar_match_edge_arity", "flag", mutate_scalar_case_arity)
        scalar_match_rejected("scalar_match_default_missing", "flag", mutate_scalar_default_missing)
        scalar_match_case = {
            "native_project_valid": scalar_native["valid"],
            "native_value_ssa_valid": scalar_native["value_ssa_valid"],
            "stage0_project_valid": scalar_oracle["valid"],
            "verified_functions": scalar_ssa["verified_function_count"],
            "scalar_match_switches": len(scalar_switches),
            "covered": ["multi-pattern u64 match", "negative i64 pattern", "bool result", "let-bound subject referenced in arm", "call inside arm", "arm result joins", "heterogeneous-type env across match edges"],
            "corruption_rejections": ["duplicate pattern", "default target", "edge value", "missing default"],
        }
        scalar_match_case["requests"] = scalar_probe.requests
        scalar_match_case["result_sha256"] = scalar_probe.digest.hexdigest()
        scalar_match_case["native_execution_steps_total"] = sum(scalar_probe.steps)
    finally:
        scalar_probe.close()
    return {"scalar_match_value_ssa": scalar_match_case}
# Record field projections lower to verified SSA instructions
# with declared-field, identity, and provenance checks.


def _sec_projection(probe, identities, project_root):
    """Record projection verified SSA."""
    dependency = _DEPENDENCY_SRC
    projection_source = (
        "mncs 0.18; module demo.projection; "
        "record Point { x: u64, y: u64 } "
        "record Wrap { flag: bool, point: Point } "
        "fn get_x(p: Point) -> (r: u64) { return p.x; } "
        "fn get_y(p: Point) -> (r: u64) { return p.y; } "
        "fn get_flag(w: Wrap) -> (r: bool) { return w.flag; } "
        "fn nested(w: Wrap) -> (r: u64) { let inner: Point = w.point; return inner.y; } "
        "fn in_match(p: Point, c: u64) -> (r: u64) { return match c { 0 => p.x, _ => p.y }; }"
    )
    assert len(projection_source.encode()) <= 1024, len(projection_source.encode())
    projection_probe = Probe()
    try:
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-projection.mncs").write_text(projection_source)
        projection_native = projection_probe.native(request_value(identities, discover_sources(project_root)))
        projection_wire_project = copy.deepcopy(projection_probe.last_response["returned"][0])
        projection_modules = flist(projection_native["modules"])
        projection_module = next(module for module in projection_modules if module["source_index"] == 0)
        projection_ssa = projection_module["value_ssa"]
        assert projection_native["valid"] is True, projection_native["diagnostics"]
        assert projection_native["value_ssa_valid"] is True, projection_ssa
        assert projection_ssa["valid"] is True and projection_ssa["verified_function_count"] == 5, projection_ssa
        projection_oracle = probe.send({"project_oracle": {"root": projection_source, "modules": {}}})
        assert projection_oracle["valid"] is True, projection_oracle
        projection_functions = flist(projection_ssa["functions"])

        def projection_instructions(function_name):
            function = next(item for item in projection_functions
                            if identity_text(item["identity"]).endswith(f"::{function_name}"))
            return [instruction for block in flist(function["blocks"])
                    for instruction in flist(block["instructions"])
                    if instruction["kind"] == 8]

        projection_operators = {
            name: [instruction["operator"] for instruction in projection_instructions(name)]
            for name in ("get_x", "get_y", "get_flag", "nested", "in_match")
        }
        assert projection_operators == {
            "get_x": [0], "get_y": [1], "get_flag": [0],
            "nested": [1, 1], "in_match": [0, 1],
        }, projection_operators

        projection_wire_modules = wire_flist(wire_field(projection_wire_project, "modules"))
        projection_wire_module = next(module for module in projection_wire_modules
                                      if wire_number(wire_field(module, "source_index")) == 0)
        projection_wire_ssa = wire_field(projection_wire_module, "value_ssa")
        projection_wire_functions = wire_flist(wire_field(projection_wire_ssa, "functions"))

        def projection_rejected(name, source_function, mutate):
            candidate = copy.deepcopy(next(
                function for function in projection_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith(f"::{source_function}")
            ))
            mutate(candidate)
            accepted = verify_ssa_function(projection_probe, projection_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def project_instruction(function):
            return next(inst for block in wire_flist(wire_field(function, "blocks"))
                        for inst in wire_flist(wire_field(block, "instructions"))
                        if wire_number(wire_field(inst, "kind")) == 8)

        def mutate_project_index(function):
            set_wire_field(project_instruction(function), "operator",
                           {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_project_identity_invalid(function):
            identity = wire_field(project_instruction(function), "nominal_identity")
            set_wire_field(identity, "valid", {"boolean": {"value": False}})

        def mutate_project_identity_mismatch(function):
            instructions = [inst for block in wire_flist(wire_field(function, "blocks"))
                            for inst in wire_flist(wire_field(block, "instructions"))
                            if wire_number(wire_field(inst, "kind")) == 8]
            assert len(instructions) == 2, len(instructions)
            first = copy.deepcopy(wire_field(instructions[0], "nominal_identity"))
            set_wire_field(instructions[0], "nominal_identity",
                           copy.deepcopy(wire_field(instructions[1], "nominal_identity")))
            set_wire_field(instructions[1], "nominal_identity", first)

        def mutate_project_provenance(function):
            instruction = project_instruction(function)
            end = wire_number(wire_field(instruction, "binding_end"))
            set_wire_field(instruction, "binding_end",
                           {"integer": {"type": {"bits": 64, "signed": False}, "value": end + 1}})

        def mutate_project_result_type(function):
            instruction = project_instruction(function)
            base_ref = wire_flist(wire_field(instruction, "inputs"))[0]
            base_value = next(value for value in wire_flist(wire_field(function, "values"))
                              if wire_number(wire_field(value, "id")) == wire_number(wire_field(base_ref, "value")))
            record_type = copy.deepcopy(wire_field(base_value, "ty"))
            set_wire_field(instruction, "ty", record_type)
            result_id = wire_number(wire_field(instruction, "result"))
            result_value = next(value for value in wire_flist(wire_field(function, "values"))
                                if wire_number(wire_field(value, "id")) == result_id)
            set_wire_field(result_value, "ty", copy.deepcopy(record_type))

        def mutate_project_base(function):
            instruction = project_instruction(function)
            first_input = wire_flist(wire_field(instruction, "inputs"))[0]
            set_wire_field(first_input, "value", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        projection_rejected("project_index", "get_x", mutate_project_index)
        projection_rejected("project_identity_invalid", "get_x", mutate_project_identity_invalid)
        projection_rejected("project_identity_mismatch", "nested", mutate_project_identity_mismatch)
        projection_rejected("project_provenance", "get_y", mutate_project_provenance)
        projection_rejected("project_result_type", "get_flag", mutate_project_result_type)
        projection_rejected("project_base", "get_x", mutate_project_base)
        projection_case = {
            "native_project_valid": projection_native["valid"],
            "native_value_ssa_valid": projection_native["value_ssa_valid"],
            "stage0_project_valid": projection_oracle["valid"],
            "verified_functions": projection_ssa["verified_function_count"],
            "projection_operators": projection_operators,
            "covered": ["first/second field index", "bool field", "record-typed field", "let-bound record", "projection in match arms"],
            "corruption_rejections": ["index", "identity invalid", "identity mismatch", "provenance", "result type", "base"],
        }
        projection_case["requests"] = projection_probe.requests
        projection_case["result_sha256"] = projection_probe.digest.hexdigest()
        projection_case["native_execution_steps_total"] = sum(projection_probe.steps)
    finally:
        projection_probe.close()
    return {"projection_value_ssa": projection_case}
# Nested matches in arm position (CP-0011) lower to verified
# SSA: head-nested finite/scalar switches, mid-sequence
# (binary-operand) nested switches whose joins carry the
# trailing operation, and heterogeneous-type envs across
# nested edges. Small request again.


def _sec_nested(probe, identities, project_root):
    """Nested-match verified SSA."""
    dependency = _DEPENDENCY_SRC
    nested_source = (
        "mncs 0.18; module demo.nested; "
        "enum Evidence { Pass, Fail, Unknown } "
        "fn combine(l: Evidence, r: Evidence) -> (v: Evidence) { return match l { Pass => r, Fail => Evidence.Fail, Unknown => match r { Pass => Evidence.Unknown, Fail => Evidence.Fail, Unknown => Evidence.Unknown } }; } "
        "fn offset(x: u64, y: u64) -> (v: u64) { return match x { 0 => y, _ => match y { 0 => 1, _ => 2 } }; } "
        "fn mixed(x: u64, y: Evidence) -> (v: u64) { return match x { 0 => 1 + match y { Pass => 10, Fail => 20, Unknown => 30 }, _ => 0 }; } "
        "fn lhs(x: u64, y: u64) -> (v: u64) { return match x { 0 => match y { 0 => 10, _ => 20 } + 1, _ => 0 }; } "
        "fn rhs(x: u64, y: u64) -> (v: u64) { return match x { 0 => 1 + match y { 0 => 10, _ => 20 }, _ => 0 }; } "
        "fn flhs(x: u64, y: Evidence) -> (v: u64) { return match x { 0 => match y { Pass => 1, Fail => 2, Unknown => 3 } + 10, _ => 0 }; }"
    )
    assert len(nested_source.encode()) <= 1024, len(nested_source.encode())
    nested_probe = Probe()
    try:
        for path in project_root.glob("*.mncs"):
            path.unlink()
        (project_root / "a-nested-match.mncs").write_text(nested_source)
        nested_native = nested_probe.native(request_value(identities, discover_sources(project_root)))
        nested_wire_project = copy.deepcopy(nested_probe.last_response["returned"][0])
        nested_modules = flist(nested_native["modules"])
        nested_module = next(module for module in nested_modules if module["source_index"] == 0)
        nested_ssa = nested_module["value_ssa"]
        assert nested_native["valid"] is True, nested_native["diagnostics"]
        assert nested_native["value_ssa_valid"] is True, nested_ssa
        assert nested_ssa["valid"] is True and nested_ssa["verified_function_count"] == 6, nested_ssa
        nested_oracle = probe.send({"project_oracle": {"root": nested_source, "modules": {}}})
        assert nested_oracle["valid"] is True, nested_oracle
        nested_functions = flist(nested_ssa["functions"])

        def nested_switches(source_function, discriminant):
            function = next(item for item in nested_functions
                            if identity_text(item["identity"]).endswith(f"::{source_function}"))
            return [block["terminator"]["$p"] for block in flist(function["blocks"])
                    if block["terminator"]["$v"] == discriminant]

        assert len(nested_switches("combine", 4)) == 2, nested_ssa
        assert len(nested_switches("offset", 5)) == 2, nested_ssa
        assert len(nested_switches("mixed", 4)) == 1 and len(nested_switches("mixed", 5)) == 1, nested_ssa
        assert len(nested_switches("lhs", 5)) == 2, nested_ssa
        assert len(nested_switches("rhs", 5)) == 2, nested_ssa
        assert len(nested_switches("flhs", 4)) == 1 and len(nested_switches("flhs", 5)) == 1, nested_ssa
        nested_finite = [item for name in ("combine", "mixed", "flhs") for item in nested_switches(name, 4)]
        nested_scalar = [item for name in ("offset", "mixed", "lhs", "rhs") for item in nested_switches(name, 5)]
        assert len(nested_finite) == 4 and len(nested_scalar) == 7, nested_ssa
        assert all(len(flist(item["cases"])) == item["arm_count"] for item in nested_finite + nested_scalar)
        for item in nested_scalar:
            defaults = [case for case in flist(item["cases"]) if case["is_default"] is True]
            assert len(defaults) == 1, item
            assert defaults[0]["target"] == item["default_target"], item

        nested_wire_modules = wire_flist(wire_field(nested_wire_project, "modules"))
        nested_wire_module = next(module for module in nested_wire_modules
                                  if wire_number(wire_field(module, "source_index")) == 0)
        nested_wire_ssa = wire_field(nested_wire_module, "value_ssa")
        nested_wire_functions = wire_flist(wire_field(nested_wire_ssa, "functions"))

        def nested_match_rejected(name, source_function, discriminant, index, mutate):
            candidate = copy.deepcopy(next(
                function for function in nested_wire_functions
                if identity_text(decode(wire_field(function, "identity"))).endswith(f"::{source_function}")
            ))
            terms = [wire_field(block, "terminator")
                     for block in wire_flist(wire_field(candidate, "blocks"))
                     if wire_field(block, "terminator")["finite"]["discriminant"] == discriminant]
            mutate(terms[index])
            accepted = verify_ssa_function(nested_probe, nested_source, candidate)
            assert accepted is False, {"case": name, "accepted": accepted}

        def mutate_nested_join_target(term):
            set_wire_variant_field(term, "join_target", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        def mutate_nested_default_target(term):
            set_wire_variant_field(term, "default_target", {"integer": {"type": {"bits": 64, "signed": False}, "value": 999}})

        nested_match_rejected("nested_finite_join_target_0", "combine", 4, 0, mutate_nested_join_target)
        nested_match_rejected("nested_finite_join_target_1", "combine", 4, 1, mutate_nested_join_target)
        nested_match_rejected("nested_scalar_default_target_0", "offset", 5, 0, mutate_nested_default_target)
        nested_match_rejected("nested_scalar_default_target_1", "offset", 5, 1, mutate_nested_default_target)
        nested_match_rejected("nested_midsequence_join_target", "mixed", 4, 0, mutate_nested_join_target)
        nested_match_rejected("nested_rhs_default_target_0", "rhs", 5, 0, mutate_nested_default_target)
        nested_match_rejected("nested_rhs_default_target_1", "rhs", 5, 1, mutate_nested_default_target)
        nested_match_rejected("nested_flhs_join_target", "flhs", 4, 0, mutate_nested_join_target)
        nested_match_case = {
            "native_project_valid": nested_native["valid"],
            "native_value_ssa_valid": nested_native["value_ssa_valid"],
            "stage0_project_valid": nested_oracle["valid"],
            "verified_functions": nested_ssa["verified_function_count"],
            "finite_match_switches": len(nested_finite),
            "scalar_match_switches": len(nested_scalar),
            "covered": ["head-nested finite match", "head-nested scalar match", "mid-sequence finite match under binary operand", "mid-sequence scalar match as binary operand", "scalar match as binary RHS", "finite match as binary LHS", "heterogeneous-type env across nested edges"],
            "corruption_rejections": ["nested finite join target", "nested scalar default target", "mid-sequence join target", "scalar-RHS default target", "finite-LHS join target"],
        }
        nested_match_case["requests"] = nested_probe.requests
        nested_match_case["result_sha256"] = nested_probe.digest.hexdigest()
        nested_match_case["native_execution_steps_total"] = sum(nested_probe.steps)
    finally:
        nested_probe.close()
    return {"nested_match_value_ssa": nested_match_case}
# Native project resolution follows transitive `use` edges in the
# same source snapshot, even when the filesystem walk created the
# modules in reverse path order.


def _sec_transitive(probe, identities, project_root):
    """Transitive use-edge resolution in one snapshot."""
    dependency = _DEPENDENCY_SRC
    middle = "mncs 0.18; module demo.mid; use demo.dep as dep; fn middle() -> (r: u64) { return 7; }"
    root_transitive = "mncs 0.18; module demo.transitive; use demo.mid as mid; fn main() -> (r: u64) { return 1; }"
    root_transitive += " " * (1024 - len(root_transitive.encode()))
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-dep.mncs").write_text(dependency)
    (project_root / "c-mid.mncs").write_text(middle)
    (project_root / "b-root.mncs").write_text(root_transitive)
    transitive_sources = discover_sources(project_root)
    transitive_request = request_value(identities, transitive_sources)
    transitive = probe.native(transitive_request)
    assert transitive["valid"] is True, transitive["diagnostics"]
    transitive_modules = flist(transitive["modules"])
    transitive_imports = flist(transitive["imports"])
    assert len(transitive_modules) == 3
    assert len(transitive_imports) == 2
    assert [(item["source_index"], item["target_index"]) for item in transitive_imports] == [(1, 2), (2, 0)]
    transitive_oracle = probe.send({"project_oracle": {
        "root": root_transitive,
        "modules": {"demo.mid": middle, "demo.dep": dependency},
    }})
    assert transitive_oracle["valid"] is True, transitive_oracle["diagnostics"]
    assert transitive_oracle["program"] is not None
    assert len(transitive_oracle["program"]["functions"]) == 3
    return {
        "transitive_import_links": [(item["source_index"], item["target_index"]) for item in transitive_imports],
        "stage0_transitive_linked_functions": len(transitive_oracle["program"]["functions"]),
    }


@contextlib.contextmanager
def _maybe_run(run):
    if run is None:
        with _FixtureRun() as fresh:
            yield fresh
    else:
        yield run


def run_resolution(_run=None):
    """Project resolution closure: snapshot, order, imports, edge cases."""
    with _maybe_run(_run) as run:
        basic = _sec_basic(run.probe, run.identities, run.project_root)
        names = _sec_names(run.probe, run.identities, run.project_root)
        missing = _sec_missing(run.probe, run.identities, run.project_root)
        duplicate = _sec_duplicate(run.probe, run.identities, run.project_root)
        missing_member = _sec_missing_member(run.probe, run.identities, run.project_root)
        parse_failure = _sec_parse_failure(run.probe, run.identities, run.project_root)
        transitive = _sec_transitive(run.probe, run.identities, run.project_root)
        return {
            **_mode_common(run),
            **basic,
            **transitive,
            "resolution_edge_cases": {
                "same_short_name_owners": names["same_short_name_owners"],
                "missing_import": missing["missing_import"],
                "duplicate_module_definitions": duplicate["duplicate_module_definitions"],
                "missing_imported_member": missing_member["missing_imported_member"],
                "parse_failure_explains_itself": parse_failure["parse_failure_explains_itself"],
            },
            "deterministic_repetitions": 2,
        }


def run_order_regression(_run=None):
    """Focused regression for source order and reverse-parse diagnostics."""
    with _maybe_run(_run) as run:
        basic = _sec_basic(run.probe, run.identities, run.project_root)
        parse_failure = _sec_parse_failure(
            run.probe, run.identities, run.project_root,
        )
        return {
            **_mode_common(run),
            "source_ordered_modules": basic["native_modules"],
            "parse_failure_order": parse_failure["parse_failure_explains_itself"],
        }


def run_imported_identity(_run=None):
    """Imported-callable identity and imported-signature proof closure."""
    with _maybe_run(_run) as run:
        imported = _sec_imported(run.probe, run.identities, run.project_root)
        argcheck = _sec_argcheck(run.probe, run.identities, run.project_root)
        nominal = _sec_nominal(run.probe, run.identities, run.project_root)
        return {
            **_mode_common(run),
            **imported,
            **argcheck,
            **nominal,
        }


def run_imported_sequence(_run=None):
    """Focused imported generic-sequence proof and Stage-0 differential."""
    with _maybe_run(_run) as run:
        sequence_case = _sec_generic_sequence(
            run.probe, run.identities, run.project_root)
        return {
            **_mode_common(run),
            "imported_generic_sequence_signature": sequence_case,
        }


def _sec_loop_affinity(probe, identities, project_root):
    """Bind loop SSA operations to the exact source Flow block that emitted them."""
    source = (
        "mncs 0.18; module frontier.loop_affinity; "
        "fn plain() -> (r: u64) { return 7; } "
        "fn looped() -> (r: u64) { "
        "iterate i up_to 2 carrying total: u64 = 0 { next total = total + 1; } "
        "iterate i up_to 4 carrying other: u64 = 0 { next other = other + 1; } "
        "return total + other; }"
    )
    for path in project_root.glob("*.mncs"):
        path.unlink()
    (project_root / "a-loop-affinity.mncs").write_text(source)
    native = probe.native(request_value(identities, discover_sources(project_root)))
    assert native["valid"] is True, native["diagnostics"]
    assert native["value_ssa_valid"] is True, native["value_ssa"]
    project_wire = copy.deepcopy(probe.last_response["returned"][0])
    modules = wire_flist(wire_field(project_wire, "modules"))
    module = next(item for item in modules if wire_number(wire_field(item, "source_index")) == 0)
    ssa = wire_field(module, "value_ssa")
    functions = wire_flist(wire_field(ssa, "functions"))
    plain = next(item for item in functions
                 if identity_text(decode(wire_field(item, "identity"))).endswith("::plain"))
    looped = next(item for item in functions
                  if identity_text(decode(wire_field(item, "identity"))).endswith("::looped"))
    assert verify_ssa_function(probe, source, plain) is True
    assert verify_ssa_function(probe, source, looped) is True

    blocks = wire_flist(wire_field(looped, "blocks"))
    guards = []
    for block in blocks:
        for instruction in wire_flist(wire_field(block, "instructions")):
            if wire_number(wire_field(instruction, "kind")) == 13:
                guards.append((block, instruction))
    assert len(guards) == 2, len(guards)
    first_block, first_guard = guards[0]
    _, second_guard = guards[1]
    original_index = (
        wire_number(wire_field(first_guard, "binding_start")),
        wire_number(wire_field(first_guard, "binding_end")),
    )
    guard_spans = ("start", "end", "binding_start", "binding_end", "variant_start", "variant_end")
    for name in guard_spans:
        set_wire_field(first_guard, name, copy.deepcopy(wire_field(second_guard, name)))

    def environment_bindings(value):
        result = []
        while value["finite"]["discriminant"] != 0:
            assert value["finite"]["discriminant"] == 1, value["finite"]
            payload = {key: item for key, item in value["finite"].get("payload", [])}
            result.append(payload["head"])
            value = payload["tail"]
        return result

    bindings = environment_bindings(wire_field(first_block, "parameter_bindings"))
    second_index = (
        wire_number(wire_field(second_guard, "binding_start")),
        wire_number(wire_field(second_guard, "binding_end")),
    )
    index_binding = next(binding for binding in bindings
                         if (wire_number(wire_field(binding, "name_start")),
                             wire_number(wire_field(binding, "name_end"))) == original_index)
    assert original_index != second_index
    # The first guard now points to the second loop's source spans. Move its
    # block-local index binding too, reproducing the cross-loop reassociation
    # that the structural-only verifier previously accepted.
    set_wire_field(index_binding, "name_start", copy.deepcopy(wire_field(second_guard, "binding_start")))
    set_wire_field(index_binding, "name_end", copy.deepcopy(wire_field(second_guard, "binding_end")))
    accepted = verify_ssa_function(probe, source, looped)
    assert accepted is False, {"case": "cross_loop_guard_reassociation", "accepted": accepted}
    return {
        "native_project_valid": native["valid"],
        "native_value_ssa_valid": native["value_ssa_valid"],
        "verified_functions": wire_number(wire_field(ssa, "verified_function_count")),
        "function_index_checked": 1,
        "loop_guards": len(guards),
        "positive_verification": True,
        "cross_loop_reassociation_rejected": True,
        "covered": ["function locator selects exact nonzero function index", "counted-loop guard stays bound to its generating Flow block"],
    }


def run_match_ssa(_run=None):
    """Match/aggregate value-SSA closure: merge, enum, scalar, projection, nested."""
    with _maybe_run(_run) as run:
        merge = _sec_merge(run.probe, run.identities, run.project_root)
        enum = _sec_enum(run.probe, run.identities, run.project_root)
        scalar = _sec_scalar(run.probe, run.identities, run.project_root)
        projection = _sec_projection(run.probe, run.identities, run.project_root)
        nested = _sec_nested(run.probe, run.identities, run.project_root)
        loop_affinity = _sec_loop_affinity(run.probe, run.identities, run.project_root)
        return {
            **_mode_common(run),
            **merge,
            **enum,
            **scalar,
            **projection,
            **nested,
            "flow_bound_loop_ssa_verification": loop_affinity,
        }


def run_operations(_run=None):
    """Compiler-operation call SSA: slots, proofs, kind-9 verification."""
    with _maybe_run(_run) as run:
        return {"compiler_operation_value_ssa": check_operations(
            run.project_root, run.probe, run.identities)}


ROUTE_RUNNERS = {
    "resolution": run_resolution,
    "imported-identity": run_imported_identity,
    "match-ssa": run_match_ssa,
    "operations": run_operations,
}
ROUTE_ORDER = ("resolution", "imported-identity", "match-ssa", "operations")


def _routable_modes():
    """Map routable modes to their obligation deps from the inventory.

    The verification inventory is the single source of truth for mode
    selection; this runner never hard-codes the dependency map. Modes
    bound in the inventory but unknown to this runner fail closed.
    """
    inventory = json.loads(
        (ROOT / ".mncs" / "verification-obligations.json").read_text())
    modes = {}
    external = {}
    for obligation in inventory.get("obligations", []):
        identity = obligation.get("identity", "")
        executor = obligation.get("executor", {})
        argv = executor.get("argv", [])
        if len(argv) >= 2 and argv[0] == "python3" and argv[1] == "tools/test_project.py":
            if len(argv) == 3 and isinstance(argv[2], str):
                modes[argv[2]] = {
                    "obligation": identity,
                    "deps": list(obligation.get("invalidation_dependencies", [])),
                }
            else:
                external[identity] = list(obligation.get("invalidation_dependencies", []))
        elif isinstance(argv, list) and argv[-1:] == ["tools/test_cp0001.py"]:
            external[identity] = list(obligation.get("invalidation_dependencies", []))
    unknown = sorted(set(modes) - set(ROUTE_RUNNERS))
    if unknown:
        raise ValueError(f"inventory binds modes this runner cannot route: {unknown}")
    return modes, external


def run_route(changed_paths, select_all=False):
    """Run affected modes on one resident probe; report per-mode evidence.

    Selection is exact repo-relative path matching against the inventory
    invalidation deps (plus directory-prefix matching for directory deps).
    An empty selection runs nothing: not even probe startup. Per-mode
    digests are entry/exit snapshots of the shared probe stream, so each
    mode keeps exact evidence identity in the routed report.
    """
    modes, external = _routable_modes()
    changed = []
    for raw in changed_paths:
        candidate = raw.strip().lstrip("./")
        if candidate:
            changed.append(candidate)
    selected = []
    skipped = []
    for mode in ROUTE_ORDER:
        if mode not in modes:
            continue
        deps = modes[mode]["deps"]
        hits = sorted({path for path in changed
                       if any(path == dep or path.startswith(dep.rstrip("/") + "/")
                              for dep in deps)})
        if select_all or hits:
            selected.append(mode)
        else:
            skipped.append(mode)
    external_hits = {}
    for identity, deps in external.items():
        hits = sorted({path for path in changed
                       if any(path == dep or path.startswith(dep.rstrip("/") + "/")
                              for dep in deps)})
        if hits:
            external_hits[identity] = hits
    matched = set()
    for mode in list(selected) + skipped:
        matched.update(path for path in changed
                       if any(path == dep or path.startswith(dep.rstrip("/") + "/")
                              for dep in modes[mode]["deps"]))
    for deps in external.values():
        matched.update(path for path in changed
                       if any(path == dep or path.startswith(dep.rstrip("/") + "/")
                              for dep in deps))
    report = {
        "schema_version": 1,
        "kind": "route",
        "stage0_revision": json.loads(
            Path("mncs-language.lock.json").read_text())["revision"],
        "source_profile": "0.18",
        "changed": changed,
        "selected": selected,
        "skipped": skipped,
        "external": external_hits,
        "unmatched_changed_paths": sorted(set(changed) - matched),
        "modes": {},
    }
    if not selected:
        report["elapsed_seconds"] = 0.0
        report["suppressed"] = True
        return report
    started = time.monotonic()
    with _FixtureRun() as run:
        report["shared_probe"] = {
            "entry_digest": run.probe.digest.copy().hexdigest(),
            "execution_mode": ("retained_" + (run.execution_status["backend"] or "unknown")) if run.execution_status["retained_sessions"] else "reference_interpreter",
            "requested_execution_backend": os.environ.get("MNCS_PROBE_BACKEND"),
            "retained_execution_sessions": run.execution_status["retained_sessions"],
        }
        for mode in selected:
            mode_started = time.monotonic()
            entry_digest = run.probe.digest.copy().hexdigest()
            requests_before = run.probe.requests
            steps_before = sum(run.probe.steps)
            case = ROUTE_RUNNERS[mode](run)
            report["modes"][mode] = {
                "obligation": modes[mode]["obligation"],
                "selected_because": sorted(
                    {path for path in changed
                     if any(path == dep or path.startswith(dep.rstrip("/") + "/")
                            for dep in modes[mode]["deps"])}) or ["--all"],
                "wall_seconds": round(time.monotonic() - mode_started, 3),
                "entry_digest": entry_digest,
                "exit_digest": run.probe.digest.copy().hexdigest(),
                "requests_before": requests_before,
                "requests_after": run.probe.requests,
                "steps_before": steps_before,
                "steps_after": sum(run.probe.steps),
                "session_cumulative_counts": True,
                "case": case,
            }
        report["shared_probe"]["exit_digest"] = run.probe.digest.copy().hexdigest()
        report["shared_probe"]["requests"] = run.probe.requests
        report["shared_probe"]["steps_total"] = sum(run.probe.steps)
        report["probe_resources"] = _probe_resource_observation(run.probe)
    report["elapsed_seconds"] = round(time.monotonic() - started, 3)
    report["suppressed"] = False
    return report


def run():
    with _FixtureRun() as run:
        probe, identities, project_root = run.probe, run.identities, run.project_root
        basic = _sec_basic(probe, identities, project_root)
        imported = _sec_imported(probe, identities, project_root)
        merge = _sec_merge(probe, identities, project_root)
        argcheck = _sec_argcheck(probe, identities, project_root)
        names = _sec_names(probe, identities, project_root)
        missing = _sec_missing(probe, identities, project_root)
        duplicate = _sec_duplicate(probe, identities, project_root)
        missing_member = _sec_missing_member(probe, identities, project_root)
        parse_failure = _sec_parse_failure(probe, identities, project_root)
        nominal = _sec_nominal(probe, identities, project_root)
        enum = _sec_enum(probe, identities, project_root)
        scalar = _sec_scalar(probe, identities, project_root)
        projection = _sec_projection(probe, identities, project_root)
        nested = _sec_nested(probe, identities, project_root)
        # Compiler operations reach proof, typed TOp, CFG, kind-9
        # SSA, and SSA verification; see check_operations.
        operation_case = check_operations(project_root, probe, identities)
        transitive = _sec_transitive(probe, identities, project_root)
        return {
            **_mode_common(run),
            "snapshot_source_count": basic["snapshot_source_count"],
            "snapshot_bytes": basic["snapshot_bytes"],
            "former_unit_boundary_crossed": basic["former_unit_boundary_crossed"],
            "current_profile_source_nat_ceiling": 1024,
            "native_modules": basic["native_modules"],
            "native_imports": basic["native_imports"],
            "stage0_module_resolutions": basic["stage0_module_resolutions"],
            "stage0_linked_functions": basic["stage0_linked_functions"],
            "stage0_ssa_functions": basic["stage0_ssa_functions"],
            "native_signatures_matched_stage0": basic["native_signatures_matched_stage0"],
            "transitive_import_links": transitive["transitive_import_links"],
            "stage0_transitive_linked_functions": transitive["stage0_transitive_linked_functions"],
            "resolved_imported_call": imported["resolved_imported_call"],
            "multi_module_value_ssa": merge["multi_module_value_ssa"],
            "imported_argument_check": argcheck["imported_argument_check"],
            "resolution_edge_cases": {
                "same_short_name_owners": names["same_short_name_owners"],
                "missing_import": missing["missing_import"],
                "duplicate_module_definitions": duplicate["duplicate_module_definitions"],
                "missing_imported_member": missing_member["missing_imported_member"],
                "parse_failure_explains_itself": parse_failure["parse_failure_explains_itself"],
                "imported_record_finite_and_nested_nominal_types": nominal["imported_record_finite_and_nested_nominal_types"],
                "imported_generic_sequence_signature": nominal["imported_generic_sequence_signature"],
            },
            "enum_construction_value_ssa": enum["enum_construction_value_ssa"],
            "scalar_match_value_ssa": scalar["scalar_match_value_ssa"],
            "projection_value_ssa": projection["projection_value_ssa"],
            "nested_match_value_ssa": nested["nested_match_value_ssa"],
            "compiler_operation_value_ssa": operation_case,
            "deterministic_repetitions": 2,
        }


MODES = {
    "resolution": (run_resolution, "ordered snapshots, module/import/member resolution, edge cases"),
    "order-regression": (run_order_regression, "source order and earliest parse failure after reverse traversal"),
    "imported-identity": (run_imported_identity, "imported callable identity, argument proof, nominal types"),
    "imported-sequence": (run_imported_sequence, "generic imported sequence signature transport and proof"),
    "match-ssa": (run_match_ssa, "merge/join, enum, scalar-match, projection, nested-match SSA"),
    "operations": (run_operations, "compiler-operation call SSA: slots, proofs, kind-9 verification"),
}


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help", "--list"):
        print("usage: python3 tools/test_project.py [mode]")
        print("       python3 tools/test_project.py route [--all] [changed-path ...]")
        print("modes (default: full canonical closure):")
        for name, (_, blurb) in MODES.items():
            print(f"  {name}: {blurb}")
        print("  operations: compiler-operation proof/SSA (focused)")
        print("  route: run affected modes on one resident probe (inventory-selected)")
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "route":
        route_args = sys.argv[2:]
        try:
            route_case = run_route(
                [item for item in route_args if not item.startswith("-")],
                select_all="--all" in route_args)
        except ValueError as error:
            print(json.dumps({"route_error": str(error)}, indent=2))
            sys.exit(2)
        route_case["verification_provenance"] = verification_provenance()
        print(json.dumps(route_case, indent=2))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] in MODES:
        started = time.monotonic()
        mode_case = MODES[sys.argv[1]][0]()
        mode_case["mode"] = sys.argv[1]
        mode_case["schema_version"] = 1
        mode_case["stage0_revision"] = json.loads(Path("mncs-language.lock.json").read_text())["revision"]
        mode_case["stage0_reference_mode"] = os.environ.get("MNCS_PROBE_REFERENCE_MODE", "locked")
        mode_case["source_profile"] = "0.18"
        mode_case["elapsed_seconds"] = round(time.monotonic() - started, 3)
        mode_case["verification_provenance"] = verification_provenance()
        print(json.dumps(mode_case, indent=2))
        sys.exit(0)
    started = time.monotonic()
    result = run()
    report = {
        "schema_version": 1,
        "verification_provenance": verification_provenance(),
        "stage0_revision": json.loads(Path("mncs-language.lock.json").read_text())["revision"],
        "stage0_reference_mode": os.environ.get("MNCS_PROBE_REFERENCE_MODE", "locked"),
        "source_profile": "0.18",
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "scope": "ordered current-profile project snapshot, native module/import/member resolution, canonical callable identity, scalar and generic-sequence imported-signature proof, and verified value SSA; a multi-module imported call crosses a control-flow merge and is compared with locked Rust Stage-0 body/SSA facts",
        "imported_signature_scope": {
            "supported": "scalar and generic-sequence effect-free imported callable signatures with argument/result proof and compiler-emitted canonical Stage-0 callable identity; nominal imported type ownership and nested nominal resolution reach verified SSA per campaign-20261001-imported-nominal-ssa.json",
            "remaining": ["imported effect/capability identity and coverage"],
        },
        "project_fingerprint": {
            "authenticated": False,
            "authority": "host-supplied advisory metadata; native validity does not depend on an unchecked digest",
        },
        **result,
    }
    artifact_root = Path(os.environ.get("MNCS_ENV_SESSION_ARTIFACT_DIR", ROOT / "evidence"))
    artifact_root.mkdir(parents=True, exist_ok=True)
    out = artifact_root / f"campaign-{CAMPAIGN_ID}-project-results.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
