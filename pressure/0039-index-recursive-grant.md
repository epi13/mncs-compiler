# 0039 — Recursive snapshots, reader leases and parallel reads

Index 55f112a qualifies the compiler 0607bca Linux input grant. The direct
Gen-10 provider still offers indexed, flat entry effects. A separate private
directory view supplies bounded tree reads without changing normal flat name
semantics or admitting a guest shell. See tools/fs_runtime/README.md for the
operator contract. Test both repositories with the compiler check_tree.sh and
Index scripts/check-native-tree.sh.

Two writers using the same expected generation raced under the directory
flock. Exactly one advanced HEAD from 1 to 2. The other exited 3, no third
generation appeared and the winner passed native check. A shared reader
blocked an independent exclusive open. Generation-wide persistent pins
survived reclaim until unpin. Failure to follow the locking convention
invalidates these guarantees.

One and three reader threads produced identical generation files. At
generation 1 a rebuild and an incremental update (one each reused, added,
modified, removed) agreed on fingerprint 242087fc8e8eb2fd. Fabric job
mncs-control:61f431fa37b1ebefc470 executed a Windows frame verification
on collamore02-windows. The Linux native partition kernel admitted the
returned generation and row count after digest comparison. The worker
ran a test oracle, not the Index engine.

Retirement requires native recursive directory authority, structured
parallel workers and bounded channels, plus writer and reader leases that
survive the entire application call without an external flock convention.
The current grant parallelizes reads only. No general thread syntax or
parallel VM, remote scheduling, event subscription or lock-free MVCC claim.
