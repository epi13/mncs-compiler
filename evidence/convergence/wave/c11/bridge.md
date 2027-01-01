# Native compiler envelope to C11

The [native package](../package/README.md) was lowered independently in a fresh directory using the [same isolated backend](README.md) without _emit_driver or _translation_unit. The input was the 81,251,012-byte native driver output y, SHA-256 `4a1e486108a5da728481d3548f8606f1fbc544650dbfd6ab1f3779f12cb7b101`, admitted under artifact ID `sha256:b71612aaf266f0fee47e9eb9a6a9a029574fdb5db6ee9bcd6f831aa3370ff13d`.

The existing decoder, registration and render helpers regenerated all 3,169 prototypes and bodies and the entry codecs. All eleven files passed both direct byte comparison with the independently produced reference groups and the first eleven [input hashes](inputs.sha256). The interactive oracle session took 73.40 seconds with peak RSS 965,004 KiB. The handoff still requires Python and manual API calls.

As a negative control, granting y directly instead of the reviewed third/compiler.json while retaining the original construction proof returned exit 3, diagnostic I, no stdout and no C or ELF. A fresh packaging attribution does not confer checkout authority.

Only after comparing the eleven groups did we replay the unchanged [assembly controller](../../../../tools/construction/unit/README.md) with those groups and the original compiler.json, proof and GCC measurements. No existing C or ELF was present. This tests equality across the packaging boundary under the existing grant set. It does not establish automatic admission of a new compiler lineage.

The run returned zero in 127.75 seconds with 668,200 KiB maximum runner RSS. The 32,149,296-byte C file and 3,832,544-byte executable matched the third stage byte for byte. The entire 202-byte [receipt](result.row) matched the prior assembly run. RSS measurements are per invocation and exclude separately accounted provider children.
