# Native installer and recovery checks

The starting point was 8eac826. The [Unix installer](../../../bootstrap/gen10/README.md) now checks static proofs without Python. The archived generation tooling and registered rollback use MNCS applications. No installed provider, compiler selection, pin or deployment changed.

| Change | Verification |
|---|---|
| [Roadmap](roadmap/README.md) at 58d1513 | Historical and current projections matched the previous tool. Repaired two stale Gen 8 subject bindings. |
| [Integrity](integrity/README.md) at b16108a | All 59 measurements, eight generation records, 15 sources, two live VM admissions and eleven refusals passed. |
| [Installer](bootstrap/README.md) at 3fd93f6 | The cold Linux package installed in a private prefix without Python. Fifteen proof records matched and nine invalid reports failed. |
| [Rollback](successor/README.md) at d407f2a | Registered Gen 8 to 7, Gen 7 to 6 and latest to 6 comparisons returned to the original cached selection. The historical candidate callers also passed. |
| [Payload parity](parity/README.md) | The MNCS comparator reproduced the archived Gen 8 report from the two actual artifacts. |

Inventory revision 77 registers the five control applications. The tracked host inventory across C, headers, PowerShell, Python, Rust and shell fell from 425 files and 146,837 lines to 422 and 146,673. Three Python files were removed. The former standalone rollback CLI became a smaller candidate-only adapter and counts as one retained file. The Unix shell gained two lines across the installer and packaging changes.

The Unix result covers Linux installation with an existing Rust runner. Windows and Fabric static-proof consumers still depend on Python. Registered rollback still runs the application provider and the two historical candidate slices need their Python resolver. The [earlier construction limits](../sprint/README.md) still apply, including multi-source SSA export, helper bootstrap and independent VM admission.
