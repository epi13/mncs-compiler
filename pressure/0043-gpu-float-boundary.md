# CP-0043 — Portable float input and driver boundary

Open, Gen 10 compiler and runtime. Compiling a 0.19 two-argument f32 add
function with tools/gen9.py and the Gen 10 stage3 ELF rejects the f32
parameter at phase 1. The analogous f64 function emits successfully.
A standalone return of 128.0 / 16.0 also exited 42 on the tested seed.
The GPU fold module uses exact casts from unsigned integers for constants.
Its reference uses f64 and a restricted fractional domain so binary32
device outputs can be compared bitwise. This cannot specify full IEEE
binary32 input, rounding, NaN, infinity, subnormal or signed-zero semantics.

Reproduce with the Platform build-map.sh fold command and a copy of
example_fold.mncs with f64 replaced by f32. Keep arbitrary f64-to-f32
narrowing excluded. The compiler needs typed binary32 admission and
backend agreement. Platform still needs a capability-bound driver interface
before it can retire the host Vulkan and EGL transports.
