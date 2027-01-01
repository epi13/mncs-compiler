# Native expanded-module argument

The [framing application](../../../../tools/construction/expanded/README.md) consumed the freshly serialized expanded SSA retained by the [full-graph qualification](../../scale/graph/README.md). The 182,443,394-byte source had SHA-256 3932a48006e47daa762c65ef579948e0454e9710f3beca1448d83a25ee9acb7e. The independently measured binary request had 182,799,826 bytes and SHA-256 f8429fd69e66ef858ba8490899e8518ec6bea64802ce33f2a0e8bc8e8693db68.

Eleven uncached invocations selected groups a through k with separate workspaces. All returned OK and zero. The ordered concatenation matched every reference byte by cmp. The first group had 16,810,000 bytes, the nine middle groups had 16,809,992 each and the last had 14,699,898. Individual wall times ranged from 30.95 to 35.48 seconds with overlapping work. The largest per-process RSS was 308,992 KiB. These numbers exclude any transfer or join time.

A separate uncached invocation without a group selector read the entire source and wrote the complete argument in one directory. It returned zero and OK in 193.03 seconds, with 3,035,520 KiB maximum RSS. The complete output matched both the bootstrap reference and the assembled parallel output by cmp. This mode required no join.

## Boundary checks

The uncached controls application returned OK. Separate single-file runs used the first 4,096 bytes of the source, its first 4,097 bytes and the [dag_check expanded module](../../advance/dag/README.md) of 854,082 bytes. The first two cases exercise the transport dimension independently of JSON validity. Their outputs of 4,120, 4,129 and 855,770 bytes all matched the existing bootstrap argument codec byte for byte. No transport test confers SSA admission.

The 4,096-byte file with the 4,097-byte digest returned 1 and I. Asking for group b on a one-page input or passing aa returned 4 and R. Empty input with its correct digest returned 3 and F. Reusing the completed one-page directory returned 2 and A and left z unchanged. All five refusals had empty stdout.

The [measurements](outputs.sha256) bind input, complete output, independent groups and boundary cases. The runner and digest provider remain dependencies. This work removes Python from the input framing step. It does not replace the upstream SSA projection, the helper bootstrap or downstream typed-return transport.
