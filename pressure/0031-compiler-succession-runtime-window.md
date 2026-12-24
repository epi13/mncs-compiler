# CP-0031: Compiler succession exceeds the Control terminal window

## Current status

The ordinary tracked Control terminal still admits at most 1,800 seconds per
job. Prior full compiler VM passes needed 4,879–6,559 seconds. The earlier
1,041-second Gen8 terminal attempt was stopped before producing reusable
output; its checkpoint and source changes were preserved.

Gen8 subsequently completed through the bound, authenticated Environment
verifier. The deterministic Stage2 build took 4,791.33 seconds, and the
Stage1-to-Stage2 fixed-point rebuild took 4,959.81 seconds. The exact
fixed-point receipt records matching wire results, return digest, sealed
bytes, artifact identity, and inventory, and both outputs passed canonical VM
admission. See the [fixed-point receipt](../evidence/stage2-gen8-839a18e71119-fixed-point-20261224.json).

The Environment client lost its response transport during the long invocation
and rejected a later retry as potentially already delivered. Authenticated
session readback found the original invocation.completed event with status
ok and return code 0. The retained receipt and artifact were then checked
locally; no compiler pass was repeated. This was response ambiguity, not a
rights restriction or a compiler failure.

The declared documentation projection is still outstanding. Current direct
Environment continuation and resume calls return Transport closed, while
authenticated CLI continuation and checkpoint work. Its standalone projection
apply request says a selected project session is required; that is a session
coordination context, not a rights denial. The desktop has no Environment app
or browser tab to reopen. The manual Generation 8 report and README summary are
published, but the declared overview, project-view, and roadmap projections
have not been applied. Keep the session and claims active until the selected
Environment surface is available.

## Fabric assessment

Fabric worker-03 is currently available with 8 logical CPUs and about 30.1 GiB
free RAM. It has Python 3.14 but no Cargo, Rust compiler, or MNCS VM executable;
the existing VM is a 27.4 MB Linux x86-64 ELF and would need bundling. Fabric
bundles allow 8 MiB per file and 64 MiB total. Streaming gzip checks measured a
79.5 MB Gen7 compiler artifact at 9.67 MB compressed and a representative
865.3 MB compiler batch output at 32.0 MB compressed. These can be chunked below
the per-file cap, so data transfer is technically feasible. However, Control
clamps Fabric `timeout_seconds` to its 1,800-second maximum (`adapters.py`
1,378–1,380; `config.py` 47–49). That is too short for the 5,625-second Gen7
build and 4,879-second fixed-point rebuild. No compiler or verification work
was dispatched to Fabric.

## Recovery path

The project Environment can invoke an already-bound verification executor with
a declared timeout up to 86,400 seconds. The Gen8 build and fixed-point
executors use the existing deterministic tools/compiler_succession.py workflow,
a 10,800-second bound per pass, and explicit `.build` ephemeral roots. A
Control `terminal_start` probe rejected a requested 10,800-second timeout with
`INVALID_TIMEOUT`; its configured ceiling is 1,800 seconds. The Environment tool
call returned `timed out awaiting tools/call after 300s` before returning the
build result. The Control Environment RPC implementation serializes commands
with a per-session lock around dispatch (`mncs-control-mcp/src/mncs_control_mcp/
environment_rpc.py`, lines 5245–5296) and waits on matching in-flight request
identities. Later `campaign_state`, `resume`, and `health` calls for this same
session also timed out. That is consistent with the long verifier still holding
the session lock; the later timeouts do not prove that the compiler run stopped.
A non-session `mncs-env status --summary` request returned immediately with
`operation-unavailable`, showing the Control RPC endpoint responds while that
global status form is not exposed by its operation contract. This is an
unavailable observation, not a rights denial or evidence that the build failed.
The Gen8 custody directory was empty at 04:37 UTC. Preserve the single attempt,
observe its output, and do not start a competing compilation.

## Resource observations

Before the stopped job, available memory remained about 18–19 GiB, free swap
about 5 GiB, free disk about 79 GiB, and the system file table had no pressure.
The interruption was the terminal duration limit, not memory, swap, disk, or
file-descriptor exhaustion. Continue with one compiler VM workload at a time.

## Additional execution observations

The Control terminal’s detached-child behavior does not provide a long-run
workaround: an eight-second background marker launched under `nohup` was absent
20 seconds after the tracked parent job completed. Resource samples near 04:06
UTC showed about 17 GiB available RAM, 5.1 GiB free swap, 79 GiB free disk, and
23.5k open file handles; no resource limit was close. The authenticated `mncs-env health --live` CLI request through Control RPC also
produced no output and was terminated by its 360-second Control job bound. Its
client code sets a 300-second socket timeout and retries an ambiguously delivered
request once. Control still reports the Environment persistence provider as
ready, but this session did not receive a health response. The caller-side response limit makes a long operation temporarily
unobservable. Same-session serialization explains later read requests waiting;
the server-side verifier may continue after its client times out. The precise
build outcome remains unknown until a sealed artifact or verification receipt
appears. No compiler or machine resource
failure has been observed. Detailed request, lock, Fabric, and resource observations
are retained in `evidence/gen8-runtime-observability-20261224.json`; minute-by-minute
resource samples are in the ignored campaign artifact log under `.build`.

## Recovery and current observation

The earlier statement that no compiler failure was observed describes the
initial interrupted attempt. The retained Gen8 batch subsequently exposed
a separate decoder expansion limit (CP-0032), which was corrected and tested.
The sealed Gen8 artifact was admitted without repeating the batch. The
fixed-point executor was then invoked through the same authenticated session.
