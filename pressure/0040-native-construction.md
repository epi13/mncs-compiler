# 0040 — Native source construction cost

The grant-free binary application in tools/native_image constructs Linux
AMD64 executables from admitted MNCSVM01 images without a host-language
driver. Both binary and typed APIs passed 288 execution comparisons each,
including checked-operation refusal, pin mismatch, altered payload, truncation
and short input cases. A warmed mix invocation took 2.33 seconds and 177792
KiB peak RSS with the Gen-10 application runner. The input images still
came from the qualified files compiler.

The larger experiment composes source_image.compile_sources, VM decoding,
admission and native emission in one MNCS call. It uses the current Stdlib
library (the historic Language library lacks is_whitespace_scalar). A
single source unit is bounded at 1024 bytes. Keep the reviewed callable
signature and expected image digest independent of the candidate producer.
Use an isolated memory budget and run one case at a time. Concurrent mix
and reuse trials exhausted available swap on a 31 GiB Fedora host. The
second trial was stopped after 11 minutes to free memory. The first reached
10066 MiB resident at 13 minutes 41 seconds. No claim of standalone
compiler reconstruction follows from successful filter execution.

The mix trial returned after 850 seconds (606930 guest steps). Its 366-byte
ELF matched the two-stage reference byte for byte and passed 144 full-width
input comparisons. This is elapsed time under contention, not a standalone
benchmark. The RSS sample above is a lower bound on peak usage. The source
closure used the pure emit module from 029cc28 before addition of its
application entry. The same emitter code and the later application produced
identical bytes. The second direct target remains unqualified.
